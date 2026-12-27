"""Hugging Face Daily Papers and Hacker News -> data/items.json.gz.

HF Daily Papers: papers people put on the HF daily list, with upvotes.
Hacker News (Algolia API): AI-related stories with >= MIN_POINTS points.
First run backfills BACKFILL_DAYS; later runs refresh the last REFRESH_DAYS
(upvotes and points keep growing for a few days).
"""
import datetime as dt
import json
import os
import re
import time

from common import DATA, clean, config, get, load_items, save_items, set_status, upsert

BACKFILL_DAYS = 120
REFRESH_DAYS = 10
MIN_POINTS = 40
DONE = os.path.join(DATA, "fetched_days.json")
AI = re.compile(config("topics.json")["ai_filter"], re.I)


def load_done():
    if os.path.exists(DONE):
        with open(DONE) as f:
            return json.load(f)
    return {"hf": [], "hn": []}


def days_to_fetch(done):
    t = dt.date.today()
    out = []
    for i in range(BACKFILL_DAYS, -1, -1):
        d = (t - dt.timedelta(days=i)).isoformat()
        if i <= REFRESH_DAYS or d not in done:
            out.append(d)
    return out


def hf(items, done):
    new = seen = 0
    for d in days_to_fetch(set(done["hf"])):
        r = get(f"https://huggingface.co/api/daily_papers?date={d}&limit=100")
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} on {d}")
        rows = r.json()
        for p in rows:
            paper = p.get("paper") or {}
            pid = paper.get("id")
            if not pid:
                continue
            seen += 1
            new += upsert(items, {
                "id": f"hf:{pid}", "source": "hf", "kind": "paper", "src_name": "HF Daily Papers",
                "title": clean(paper.get("title") or p.get("title"), 220),
                "url": f"https://huggingface.co/papers/{pid}",
                "arxiv": f"https://arxiv.org/abs/{pid}",
                "date": d, "summary": clean(paper.get("summary") or p.get("summary"), 300),
                "score": paper.get("upvotes", 0), "comments": p.get("numComments", 0),
                "org": (p.get("organization") or {}).get("fullname") or (p.get("organization") or {}).get("name"),
            })
        if d not in done["hf"]:
            done["hf"].append(d)
        time.sleep(0.3)
    return new, seen


def hn(items, done):
    new = seen = 0
    for d in days_to_fetch(set(done["hn"])):
        a = int(dt.datetime.fromisoformat(d).replace(tzinfo=dt.timezone.utc).timestamp())
        url = ("https://hn.algolia.com/api/v1/search_by_date?tags=story&hitsPerPage=1000"
               f"&numericFilters=created_at_i>={a},created_at_i<{a + 86400},points>={MIN_POINTS}")
        r = get(url)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} on {d}")
        for h in r.json().get("hits", []):
            title = h.get("title") or ""
            if not AI.search(title):
                continue
            seen += 1
            hn_url = f"https://news.ycombinator.com/item?id={h['objectID']}"
            new += upsert(items, {
                "id": f"hn:{h['objectID']}", "source": "hn", "kind": "discussion", "src_name": "Hacker News",
                "title": clean(title, 220), "url": h.get("url") or hn_url, "discuss": hn_url,
                "date": d, "summary": "", "score": h.get("points", 0), "comments": h.get("num_comments", 0),
            })
        if d not in done["hn"]:
            done["hn"].append(d)
        time.sleep(0.3)
    return new, seen


def main():
    items = load_items()
    done = load_done()
    for name, fn in (("hf", hf), ("hn", hn)):
        try:
            new, seen = fn(items, done)
            set_status(name, True, new, seen)
            print(f"ok   {name} new={new} seen={seen}")
        except Exception as ex:
            set_status(name, False, note=str(ex))
            print(f"FAIL {name} {ex}")
        save_items(items)
        with open(DONE, "w") as f:
            json.dump({k: sorted(v) for k, v in done.items()}, f)


if __name__ == "__main__":
    main()
