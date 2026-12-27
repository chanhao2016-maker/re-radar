"""Weekly digest: data/ -> site/data/*.json

Per ISO week (Monday–Sunday, UTC):
  topics     heat of each topic, compared with the 4 weeks before
  new_terms  words in titles that are new this week
  lists      top papers, top HN stories, lab / people / newsletter posts
  summary    a few Chinese sentences built from the numbers (no AI model)
Jobs: the latest snapshot of Research Engineer postings, skill shares,
and the change since the previous weekly snapshot.
"""
import datetime as dt
import glob
import json
import math
import os
import re
from collections import Counter, defaultdict

from common import DATA, ROOT, config, iso_week, load_items, load_status, today, week_bounds

OUT = os.path.join(ROOT, "site", "data")
TOPICS = config("topics.json")["topics"]
TOPIC_RX = [(t["id"], re.compile(t["re"], re.I)) for t in TOPICS]
TLABEL = {t["id"]: t["label"] for t in TOPICS}
SOURCES = config("sources.json")
SRC = {s["id"]: s for s in SOURCES["sources"]}
SKILLS = config("skills.json")["skills"]
KIND_W = {"lab": 4.0, "person": 3.0, "newsletter": 2.0, "forum": 1.5}
KIND_ZH = {"lab": "实验室", "person": "个人博客", "newsletter": "通讯 / 播客", "forum": "论坛",
           "paper": "论文", "discussion": "HN 讨论"}
PREV_WEEKS = 4
RISE, FALL, MIN_HEAT = 1.8, 0.5, 6.0


def weight(it):
    k = it["kind"]
    if k == "paper":
        return 1 + math.log2(1 + (it.get("score") or 0)) / 2
    if k == "discussion":
        return 1 + math.log2(1 + (it.get("score") or 0) / 5) / 2
    return KIND_W.get(k, 1.0)


def topics_of(it):
    text = f"{it['title']} {it.get('summary', '')}"
    return [tid for tid, rx in TOPIC_RX if rx.search(text)]


def week_shift(week, n):
    s, _ = week_bounds(week)
    return iso_week((s + dt.timedelta(weeks=n)).isoformat())


# ---------- words that are new this week ----------
STOP = set("""a an the of to in on for and or with by from at as is are be we our your you it its this that
how why what when new using use via into vs not can do does more than all one two first about over
show hn ask hn llm llms ai model models language large based towards toward learning via through
paper data agents agent open source just your my i me us without""".split())
TOKEN = re.compile(r"[A-Za-z][A-Za-z0-9.+\-]*[A-Za-z0-9+]|[A-Za-z]")


def terms(title):
    toks = [t.strip(".-") for t in TOKEN.findall(title)]
    out = set()
    for t in toks:
        tl = t.lower()
        if len(t) < 3 or tl in STOP:
            continue
        # names, versions, acronyms: GPT-5, Qwen3, MoE, DeepSeek
        if re.search(r"\d", t) or (t[0].isupper() and t.lower() != t) and not t.istitle() or t.isupper():
            out.add(t)
        elif t.istitle() and len(t) >= 4:
            out.add(t)
    for a, b in zip(toks, toks[1:]):  # two-word phrases in lower case
        if a.lower() not in STOP and b.lower() not in STOP and len(a) > 2 and len(b) > 2:
            out.add(f"{a.lower()} {b.lower()}")
    return out


def new_terms(by_week, week):
    def count(w):
        c, srcs = Counter(), defaultdict(set)
        for it in by_week.get(w, []):
            for t in terms(it["title"]):
                c[t.lower()] += 1
                srcs[t.lower()].add(it["source"])
        return c, srcs
    now, srcs = count(week)
    before = Counter()
    for i in range(1, PREV_WEEKS + 1):
        before.update(count(week_shift(week, -i))[0])
    shown = {}
    for t, n in now.most_common():
        if n < 3 or len(srcs[t]) < 2:
            continue
        avg = before[t] / PREV_WEEKS
        if n >= 3 * (avg + 0.5):
            shown[t] = {"term": t, "n": n, "before": round(avg, 1), "sources": len(srcs[t])}
    # drop a word that only shows up inside a shown phrase
    rows = sorted(shown.values(), key=lambda r: (-r["n"], r["term"]))
    keep = []
    for r in rows:
        if " " not in r["term"] and any(r["term"] in k["term"].split() and k["n"] >= r["n"] - 1 for k in rows if " " in k["term"]):
            continue
        if " " in r["term"] and any(w in shown and shown[w]["n"] >= 2 * r["n"] for w in r["term"].split()):
            continue
        keep.append(r)
    return keep[:12]


# ---------- per week ----------
def slim(it):
    out = {k: it.get(k) for k in ("title", "url", "date", "source", "kind", "src_name", "score", "comments")}
    for k in ("discuss", "arxiv", "org"):
        if it.get(k):
            out[k] = it[k]
    if it.get("summary"):
        out["summary"] = it["summary"][:240]
    out["topics"] = it["_t"]
    return out


def build_week(week, by_week, heat):
    items = by_week.get(week, [])
    s, e = week_bounds(week)
    topics = []
    for t in TOPICS:
        h = heat[week].get(t["id"], 0.0)
        prev = [heat[week_shift(week, -i)].get(t["id"], 0.0) for i in range(1, PREV_WEEKS + 1)]
        avg = sum(prev) / PREV_WEEKS
        ratio = (h + 2) / (avg + 2)
        status = "rising" if ratio >= RISE and h >= MIN_HEAT else ("falling" if ratio <= FALL and avg >= MIN_HEAT else "")
        mine = sorted((it for it in items if t["id"] in it["_t"]), key=lambda x: -x["_w"])
        topics.append({"id": t["id"], "label": t["label"], "heat": round(h, 1), "n": len(mine),
                       "prev_avg": round(avg, 1), "ratio": round(ratio, 2), "status": status,
                       "series": [round(x, 1) for x in reversed(prev)] + [round(h, 1)],
                       "top": [slim(x) for x in mine[:6]]})
    topics.sort(key=lambda x: -x["heat"])

    def top(kind, n):
        return [slim(x) for x in sorted((i for i in items if i["kind"] == kind),
                                        key=lambda x: -(x.get("score") or 0))[:n]]

    posts = defaultdict(list)
    for it in sorted(items, key=lambda x: x["date"], reverse=True):
        if it["kind"] in KIND_W:
            posts[it["kind"]].append(slim(it))
    kinds = Counter(i["kind"] for i in items)
    return {
        "week": week, "start": s.isoformat(), "end": e.isoformat(),
        "partial": e.isoformat() >= today(),
        "counts": dict(kinds), "total": len(items),
        "topics": topics, "new_terms": new_terms(by_week, week),
        "papers": top("paper", 12), "hn": top("discussion", 12),
        "posts": {k: v for k, v in posts.items()},
    }


def md(d):
    return f"{int(d[5:7])}/{int(d[8:10])}"


def summary(w, jobs):
    s = []
    c = w["counts"]
    blogs = sum(c.get(k, 0) for k in KIND_W)
    when = f"{md(w['start'])}–{md(w['end'])}"
    s.append(f"{'这周到目前为止' if w['partial'] else '这周'}（{when}）收集到 {w['total']} 条："
             f"论文 {c.get('paper', 0)}、HN 讨论 {c.get('discussion', 0)}、博客和通讯 {blogs}。")
    hot = [t for t in w["topics"] if t["heat"] > 0][:3]
    if hot:
        s.append("最热的方向：" + "、".join(f"{t['label']}（{t['n']} 条）" for t in hot) + "。")
    up = [t for t in w["topics"] if t["status"] == "rising"]
    if up:
        s.append("比前 4 周明显升温：" + "、".join(f"{t['label']}（×{t['ratio']:.1f}）" for t in up[:4]) + "。")
    down = [t for t in w["topics"] if t["status"] == "falling"]
    if down:
        s.append("降温：" + "、".join(t["label"] for t in down[:3]) + "。")
    if w["new_terms"]:
        s.append("这周突然常出现的词：" + "、".join(t["term"] for t in w["new_terms"][:6]) + "。")
    labs = w["posts"].get("lab", [])
    if labs:
        s.append("实验室发了：" + "；".join(f"{SRC.get(p['source'], {}).get('name', p['src_name']).split(' (')[0]}《{p['title']}》"
                                         for p in labs[:4]) + ("等。" if len(labs) > 4 else "。"))
    if w["papers"]:
        p = w["papers"][0]
        s.append(f"最多人点赞的论文：《{p['title']}》（{p['score']} 赞）。")
    if w["hn"]:
        h = w["hn"][0]
        s.append(f"HN 上最热的讨论：《{h['title']}》（{h['score']} 分，{h['comments']} 条评论）。")
    if jobs and jobs.get("week") == w["week"]:
        parts = [f"{co} {v['n']} 个" + (f"（新 {v['new']}）" if v["new"] else "") for co, v in jobs["companies"].items()]
        s.append("Research Engineer 职位：" + "、".join(parts) + "。")
        top3 = [k for k in jobs["skills"] if k["group"] not in ("学历", "语言")][:3]
        if top3:
            s.append("职位里最常写的技能：" + "、".join(f"{k['label']}（{k['share']}%）" for k in top3) + "。")
        moved = [k for k in jobs["skills"] if k.get("change") is not None and abs(k["change"]) >= 5]
        if moved:
            s.append("和上次比变化较大：" + "、".join(f"{k['label']} {k['change']:+d} 个百分点" for k in moved[:3]) + "。")
    return s


# ---------- jobs ----------
def build_jobs():
    snaps = sorted(glob.glob(os.path.join(DATA, "jobs", "*.json")))
    if not snaps:
        return None
    cur = json.load(open(snaps[-1], encoding="utf-8"))
    prev = json.load(open(snaps[-2], encoding="utf-8")) if len(snaps) > 1 else None
    jobs = cur["jobs"]
    week = cur["week"]
    s, e = week_bounds(week)

    def shares(rows):
        n = len(rows) or 1
        c = Counter(sk for j in rows for sk in set(j["skills"]))
        return {k: round(100 * v / n) for k, v in c.items()}

    now = shares(jobs)
    before = shares(prev["jobs"]) if prev else None
    by_co = defaultdict(list)
    for j in jobs:
        by_co[j["company"]].append(j)
    co_share = {co: shares(rows) for co, rows in by_co.items()}
    skills = []
    for sk in SKILLS:
        row = {"id": sk["id"], "label": sk["label"], "group": sk["group"], "share": now.get(sk["id"], 0),
               "by_company": {co: v.get(sk["id"], 0) for co, v in co_share.items()},
               "change": (now.get(sk["id"], 0) - before.get(sk["id"], 0)) if before else None}
        skills.append(row)
    skills.sort(key=lambda r: -r["share"])
    is_new = lambda j: s.isoformat() <= j.get("first_seen", "") <= e.isoformat()
    history = []
    for p in snaps[-26:]:
        d = json.load(open(p, encoding="utf-8"))
        history.append({"week": d["week"], **Counter(j["company"] for j in d["jobs"])})
    first_snapshot = len(snaps) == 1
    return {
        "week": week, "date": cur["date"], "total": len(jobs), "previous": prev["week"] if prev else None,
        "companies": {co: {"n": len(rows), "new": 0 if first_snapshot else sum(map(is_new, rows))}
                      for co, rows in sorted(by_co.items())},
        "skills": skills, "history": history,
        "postings": sorted(({k: j[k] for k in ("company", "title", "team", "location", "url", "first_seen", "skills")}
                            for j in jobs), key=lambda j: (j["first_seen"], j["company"]), reverse=True),
        "new_postings": [] if first_snapshot else [j["id"] for j in jobs if is_new(j)],
    }


def main():
    items = list(load_items().values())
    for it in items:
        it["_t"] = topics_of(it)
        it["_w"] = weight(it)
    by_week = defaultdict(list)
    for it in items:
        by_week[iso_week(it["date"])].append(it)
    heat = defaultdict(lambda: defaultdict(float))
    for w, rows in by_week.items():
        for it in rows:
            for t in it["_t"]:
                heat[w][t] += it["_w"]

    # weeks with enough history: from the first week that has HF papers
    hf_days = sorted(it["date"] for it in items if it["source"] == "hf")
    first = iso_week(hf_days[0]) if hf_days else iso_week(today())
    weeks, w = [], first
    last = iso_week(today())
    while w <= last:
        weeks.append(w)
        w = week_shift(w, 1)

    jobs = build_jobs()
    os.makedirs(os.path.join(OUT, "week"), exist_ok=True)
    index = []
    for w in weeks:
        wk = build_week(w, by_week, heat)
        wk["summary"] = summary(wk, jobs)
        with open(os.path.join(OUT, "week", f"{w}.json"), "w", encoding="utf-8") as f:
            json.dump(wk, f, ensure_ascii=False, separators=(",", ":"))
        index.append({"week": w, "start": wk["start"], "end": wk["end"], "partial": wk["partial"],
                      "total": wk["total"], "full_history": weeks.index(w) >= PREV_WEEKS})
    status = load_status()
    srcs = []
    for sid, meta in [(s["id"], s) for s in SOURCES["sources"]] + [
            ("hf", {"name": "Hugging Face Daily Papers", "kind": "paper", "home": "https://huggingface.co/papers"}),
            ("hn", {"name": "Hacker News（AI 相关，≥40 分）", "kind": "discussion", "home": "https://news.ycombinator.com/"}),
            ("jobs_anthropic", {"name": "Anthropic 职位", "kind": "jobs", "home": "https://www.anthropic.com/jobs"}),
            ("jobs_openai", {"name": "OpenAI 职位", "kind": "jobs", "home": "https://openai.com/careers/"}),
            ("jobs_deepmind", {"name": "Google DeepMind 职位", "kind": "jobs", "home": "https://deepmind.google/careers/"})]:
        st = status.get(sid, {})
        srcs.append({"id": sid, "name": meta["name"], "kind": meta["kind"], "home": meta.get("home"),
                     "ok": st.get("ok"), "last_ok": st.get("last_ok"), "note": st.get("note", ""),
                     "items": sum(1 for it in items if it["source"] == sid)})
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"built": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "weeks": index,
                   "topics": [{"id": t["id"], "label": t["label"], "re": t["re"]} for t in TOPICS],
                   "sources": srcs, "manual": SOURCES["manual"], "kinds": KIND_ZH,
                   "skills_groups": sorted({s["group"] for s in SKILLS})}, f, ensure_ascii=False)
    with open(os.path.join(OUT, "jobs.json"), "w", encoding="utf-8") as f:
        json.dump(jobs or {}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"built {len(weeks)} weeks, {len(items)} items, jobs={'yes' if jobs else 'no'}")


if __name__ == "__main__":
    import traceback
    err = os.path.join(DATA, "build_error.txt")
    try:
        main()
        if os.path.exists(err):
            os.remove(err)
    except Exception:
        with open(err, "w") as f:
            f.write(traceback.format_exc())
        raise
