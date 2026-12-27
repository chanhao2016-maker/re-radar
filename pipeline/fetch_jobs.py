"""Research Engineer job postings -> data/jobs/<ISO week>.json

Anthropic: Greenhouse board API.  OpenAI: Ashby job board API.
Google DeepMind: Google Careers search pages (company=DeepMind).
Only the skill matches are stored, not the full descriptions.
data/jobs_seen.json keeps the first day each posting was seen.
"""
import json
import os
import re
import time
from urllib.parse import quote

from common import DATA, clean, config, get, iso_week, set_status, today

RE_TITLE = re.compile(r"research engineer|research scientist\s*/\s*engineer|engineer\s*/\s*scientist|research scientist / research engineer", re.I)
SKILLS = [(s["id"], re.compile(s["re"])) for s in config("skills.json")["skills"]]
JOBS = os.path.join(DATA, "jobs")
SEEN = os.path.join(DATA, "jobs_seen.json")


def skills_of(text):
    return [sid for sid, rx in SKILLS if rx.search(text)]


def anthropic():
    r = get("https://boards-api.greenhouse.io/v1/boards/anthropic/jobs?content=true")
    r.raise_for_status()
    out = []
    for j in r.json()["jobs"]:
        if not RE_TITLE.search(j["title"]):
            continue
        text = clean(j.get("content", ""), 100000)
        out.append({
            "company": "Anthropic", "id": f"anthropic:{j['id']}", "title": j["title"].strip(),
            "team": ", ".join(d["name"] for d in j.get("departments", [])),
            "location": (j.get("location") or {}).get("name", ""),
            "url": j.get("absolute_url"), "updated": (j.get("updated_at") or "")[:10],
            "skills": skills_of(text), "chars": len(text),
        })
    return out


def openai():
    r = get("https://api.ashbyhq.com/posting-api/job-board/openai", timeout=90)
    r.raise_for_status()
    out = []
    for j in r.json()["jobs"]:
        if not j.get("isListed", True) or not RE_TITLE.search(j["title"]):
            continue
        text = j.get("descriptionPlain") or clean(j.get("descriptionHtml", ""), 100000)
        out.append({
            "company": "OpenAI", "id": f"openai:{j['id']}", "title": j["title"].strip(),
            "team": j.get("team") or j.get("department") or "", "location": j.get("location", ""),
            "url": j.get("jobUrl"), "updated": (j.get("publishedAt") or "")[:10],
            "skills": skills_of(text), "chars": len(text),
        })
    return out


GC = "https://www.google.com/about/careers/applications/"
Q = quote('"research engineer"')


def deepmind(max_pages=8):
    links = {}
    for page in range(1, max_pages + 1):
        url = f"{GC}jobs/results?company=DeepMind&q={Q}&page={page}"
        r = get(url)
        if r.status_code != 200:
            break
        found = re.findall(r'href="(jobs/results/(\d+)-[^"?]+)[^"]*"', r.text)
        fresh = [(h, i) for h, i in found if i not in links]
        if not fresh:
            break
        for h, i in fresh:
            links[i] = h
        time.sleep(1)
    out = []
    for jid, href in links.items():
        r = get(GC + href)
        if r.status_code != 200:
            continue
        t = r.text
        end = t.find("About the job")
        title_m = re.search(r'<h2[^>]*class="[^"]*p1N2lc[^"]*"[^>]*>(.*?)</h2>', t) or re.search(r"<title>(.*?)</title>", t)
        title = clean(title_m.group(1), 200) if title_m else href
        title = re.sub(r"\s*—\s*Google Careers$", "", title)
        if not RE_TITLE.search(title):
            continue
        start = t.rfind("Minimum qualifications", 0, end) if end > 0 else -1
        seg = t[start:end + 9000] if start >= 0 else ""
        text = clean(seg, 100000)
        loc = re.search(r'place</i>\s*<span[^>]*>(.*?)</span>', t)
        out.append({
            "company": "Google DeepMind", "id": f"deepmind:{jid}", "title": title,
            "team": "", "location": clean(loc.group(1), 120) if loc else "",
            "url": GC + href.split("?")[0], "updated": "",
            "skills": skills_of(text), "chars": len(text),
        })
        time.sleep(0.7)
    return out


def main():
    os.makedirs(JOBS, exist_ok=True)
    seen = json.load(open(SEEN)) if os.path.exists(SEEN) else {}
    all_jobs = []
    for name, fn in (("jobs_anthropic", anthropic), ("jobs_openai", openai), ("jobs_deepmind", deepmind)):
        try:
            rows = fn()
            if not rows:
                raise RuntimeError("0 Research Engineer postings found (page layout changed?)")
            all_jobs += rows
            set_status(name, True, sum(r["id"] not in seen for r in rows), len(rows))
            print(f"ok   {name} {len(rows)}")
        except Exception as ex:
            set_status(name, False, note=str(ex))
            print(f"FAIL {name} {ex}")
    if not all_jobs:
        return
    for j in all_jobs:
        seen.setdefault(j["id"], today())
        j["first_seen"] = seen[j["id"]]
    week = iso_week(today())
    path = os.path.join(JOBS, f"{week}.json")
    # keep companies whose fetch failed today from the earlier snapshot this week
    if os.path.exists(path):
        old = json.load(open(path, encoding="utf-8"))["jobs"]
        got = {j["company"] for j in all_jobs}
        all_jobs += [j for j in old if j["company"] not in got]
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"week": week, "date": today(), "jobs": sorted(all_jobs, key=lambda j: j["id"])},
                  f, ensure_ascii=False, indent=0)
    with open(SEEN, "w") as f:
        json.dump(seen, f, indent=0, sort_keys=True)


if __name__ == "__main__":
    main()
