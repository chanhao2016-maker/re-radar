"""Shared helpers: HTTP, the item store, text cleanup, dates."""
import datetime as dt
import gzip
import html
import json
import os
import re
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
CONFIG = os.path.join(ROOT, "config")
ITEMS = os.path.join(DATA, "items.json.gz")
STATUS = os.path.join(DATA, "status.json")

UA = "re-radar/1.0 (weekly research-engineering digest; github.com/chanhao2016-maker/re-radar)"
S = requests.Session()
S.headers["User-Agent"] = UA


def get(url, tries=3, **kw):
    kw.setdefault("timeout", 30)
    last = None
    for i in range(tries):
        try:
            r = S.get(url, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                last = f"HTTP {r.status_code}"
                time.sleep(2 * (i + 1))
                continue
            return r
        except requests.RequestException as e:  # network error
            last = str(e)[:200]
            time.sleep(2 * (i + 1))
    raise RuntimeError(last or "request failed")


def config(name):
    with open(os.path.join(CONFIG, name), encoding="utf-8") as f:
        return json.load(f)


def load_items():
    if not os.path.exists(ITEMS):
        return {}
    with gzip.open(ITEMS, "rt", encoding="utf-8") as f:
        return {it["id"]: it for it in json.load(f)}


def save_items(items):
    os.makedirs(DATA, exist_ok=True)
    rows = sorted(items.values(), key=lambda x: (x["date"], x["id"]))
    raw = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    # mtime=0 so an unchanged store gives identical bytes (no noisy commits)
    with open(ITEMS, "wb") as f:
        with gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as g:
            g.write(raw)


def upsert(items, item):
    """Insert a new item, or refresh the live numbers of a known one.
    first_seen and date never move once set."""
    old = items.get(item["id"])
    if old is None:
        item.setdefault("first_seen", today())
        items[item["id"]] = item
        return True
    for k in ("score", "comments", "title", "summary"):
        if item.get(k) not in (None, ""):
            old[k] = item[k]
    return False


def load_status():
    if os.path.exists(STATUS):
        with open(STATUS, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_status(st):
    os.makedirs(DATA, exist_ok=True)
    with open(STATUS, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1, sort_keys=True)


def set_status(source_id, ok, n_new=0, n_seen=0, note=""):
    st = load_status()
    prev = st.get(source_id, {})
    st[source_id] = {
        "ok": ok,
        "checked": today(),
        "last_ok": today() if ok else prev.get("last_ok"),
        "new": n_new,
        "seen": n_seen,
        "note": note[:200],
    }
    save_status(st)


TAG = re.compile(r"<[^>]+>")
WS = re.compile(r"\s+")


def clean(text, limit=400):
    if not text:
        return ""
    t = html.unescape(TAG.sub(" ", text))
    t = WS.sub(" ", t).strip()
    if len(t) > limit:
        t = t[: limit - 1].rsplit(" ", 1)[0] + "…"
    return t


def today():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


def iso_week(date_str):
    y, w, _ = dt.date.fromisoformat(date_str[:10]).isocalendar()
    return f"{y}-W{w:02d}"


def week_bounds(week):
    y, w = week.split("-W")
    start = dt.date.fromisocalendar(int(y), int(w), 1)
    return start, start + dt.timedelta(days=6)
