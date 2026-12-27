"""Blogs, labs, newsletters, forums -> data/items.json.gz.

Three ways to find posts (config/sources.json "type"):
  rss      an RSS/Atom feed
  sitemap  a sitemap.xml; posts are URLs matching "match"
  links    a page; posts are links on it matching "match"
For sitemap/links the post date is the page's published date if it has one,
otherwise the sitemap lastmod, otherwise the day we first saw it.
"""
import datetime as dt
import re
import sys
import time
from urllib.parse import urljoin, urldefrag

import feedparser

from common import clean, config, get, load_items, save_items, set_status, today, upsert

BACKFILL_DAYS = 120
AI = re.compile(config("topics.json")["ai_filter"], re.I)

META = {
    "title": [r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', r"<title[^>]*>(.*?)</title>"],
    "desc": [r'<meta[^>]+(?:property=["\']og:description|name=["\']description)["\'][^>]+content=["\']([^"\']+)'],
    "date": [r'<meta[^>]+property=["\']article:published_time["\'][^>]+content=["\']([^"\']+)',
             r'"datePublished"\s*:\s*"([^"]+)"', r'<time[^>]+datetime=["\']([^"\']+)'],
}


def meta(page, key):
    for pat in META[key]:
        m = re.search(pat, page, re.I | re.S)
        if m:
            return clean(m.group(1), 400)
    return ""


def to_date(s):
    if not s:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    return m.group(1) if m else None


def entry_date(e):
    for k in ("published_parsed", "updated_parsed", "created_parsed"):
        t = e.get(k)
        if t:
            return time.strftime("%Y-%m-%d", t)
    return today()


def recent(date, days=BACKFILL_DAYS):
    try:
        return (dt.date.today() - dt.date.fromisoformat(date)).days <= days
    except ValueError:
        return False


def make(src, url, title, date, summary=""):
    return {
        "id": f"{src['id']}:{urldefrag(url)[0].rstrip('/')}",
        "source": src["id"], "kind": src["kind"], "src_name": src["name"],
        "title": clean(title, 200) or url, "url": url, "date": date,
        "summary": clean(summary), "score": None, "comments": None,
    }


def do_rss(src, items):
    last = None
    for url in [src["url"]] + src.get("alt", []):
        try:
            r = get(url)
            if r.status_code != 200:
                last = f"HTTP {r.status_code} {url}"
                continue
            feed = feedparser.parse(r.content)
            if not feed.entries:
                last = f"no entries {url}"
                continue
            new = 0
            for e in feed.entries:
                title = e.get("title", "")
                summary = e.get("summary", "") or (e.get("content") or [{}])[0].get("value", "")
                if src.get("filter_ai") and not AI.search(title + " " + summary):
                    continue
                link = e.get("link") or ""
                if not link:
                    continue
                new += upsert(items, make(src, link, title, entry_date(e), summary))
            return new, len(feed.entries), ""
        except Exception as ex:  # keep going with the other sources
            last = f"{type(ex).__name__}: {ex}"
    raise RuntimeError(last)


def page_item(src, url, fallback_date):
    try:
        r = get(url, tries=2)
        page = r.text if r.status_code == 200 else ""
    except Exception:
        page = ""
    title = meta(page, "title") if page else ""
    title = re.sub(r"\s*[\\|–—-]\s*(Anthropic|Transformer Circuits).*$", "", title)
    if not title:
        title = url.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").replace("_", " ").replace(".html", "")
    date = to_date(meta(page, "date")) if page else None
    return make(src, url, title, date or fallback_date, meta(page, "desc") if page else "")


def known_urls(items, sid):
    return {it["url"].rstrip("/") for it in items.values() if it["source"] == sid}


def do_sitemap(src, items):
    r = get(src["url"])
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    pat = re.compile(src["match"])
    entries = re.findall(r"<url>\s*<loc>([^<]+)</loc>(?:\s*<lastmod>([^<]+)</lastmod>)?", r.text)
    seen = known_urls(items, src["id"])
    first_run = not seen
    new = 0
    for loc, lastmod in entries:
        loc = loc.strip()
        if not pat.search(loc) or loc.rstrip("/") in seen:
            continue
        lm = to_date(lastmod) or today()
        if first_run and not recent(lm):
            continue  # old post: not worth a page fetch
        if not first_run and not recent(lm, 14):
            lm = today()  # an old page that just showed up: count it from today
        new += upsert(items, page_item(src, loc, lm))
        time.sleep(0.5)
    return new, len(entries), ""


def do_links(src, items):
    r = get(src["url"])
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    pat = re.compile(src["match"])
    hrefs = {urldefrag(urljoin(src["url"], h))[0] for h in re.findall(r'href=["\']([^"\']+)', r.text)}
    hrefs = sorted(h for h in hrefs if pat.search(h))
    seen = known_urls(items, src["id"])
    first_run = not seen
    new = 0
    for h in hrefs:
        if h.rstrip("/") in seen:
            continue
        fallback = today()
        if first_run:
            m = re.search(r"/(20\d\d)/", h)
            fallback = f"{m.group(1)}-01-01" if m else "2000-01-01"
        it = page_item(src, h, fallback)
        if first_run and it["date"] == today():
            it["date"] = fallback
        new += upsert(items, it)
        time.sleep(0.5)
    return new, len(hrefs), ""


def main(only=None):
    items = load_items()
    for src in config("sources.json")["sources"]:
        if only and src["id"] not in only:
            continue
        fn = {"rss": do_rss, "sitemap": do_sitemap, "links": do_links}[src["type"]]
        try:
            new, seen, note = fn(src, items)
            set_status(src["id"], True, new, seen, note)
            print(f"ok   {src['id']:22} new={new} seen={seen}")
        except Exception as ex:
            set_status(src["id"], False, note=str(ex))
            print(f"FAIL {src['id']:22} {ex}")
    save_items(items)


if __name__ == "__main__":
    main(set(sys.argv[1:]) or None)
