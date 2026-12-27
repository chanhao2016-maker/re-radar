# RE Radar

A weekly digest of what is happening in the Research Engineer field. It is built automatically from
lab blogs, researchers' blogs, newsletters, Hugging Face Daily Papers, Hacker News and Research
Engineer job postings at Anthropic, OpenAI and Google DeepMind.

Site: https://chanhao2016-maker.github.io/re-radar/

## What it shows

- **Weekly summary**: a few sentences built from the week's numbers with fixed templates (no AI
  model, so nothing is made up, but nothing is explained either).
- **Topic heat**: 22 topics (RL / post-training, reasoning, agents, evals, interpretability, GPU
  systems, …). Each topic's heat this week is compared with the 4 weeks before it, and each topic
  links to that week's top items.
- **New terms**: words in titles that suddenly appear (often a new model or method name).
- **Worth reading**: lab posts, researchers' posts, newsletters, forum posts, the most upvoted papers
  and the hottest AI threads on HN.
- **Job skills**: the share of Research Engineer postings that mention each skill, per company,
  and the change since the previous weekly snapshot.

## Sources

| Kind | Sources | How |
|---|---|---|
| Labs | Anthropic (News / Research / Engineering), Transformer Circuits, OpenAI News, Google DeepMind Blog | sitemap, page links, RSS |
| People | Karpathy, Lilian Weng, Chip Huyen, Eugene Yan, Hamel Husain, Sebastian Raschka | RSS |
| Newsletters | Import AI, Interconnects, Latent Space, Simon Willison, 80,000 Hours (AI posts only) | RSS |
| Forums | Alignment Forum, r/MachineLearning (top of the week) | RSS |
| Papers | Hugging Face Daily Papers (with upvotes) | HF API |
| Discussions | Hacker News stories with AI words in the title and ≥ 40 points | Algolia HN API |
| Jobs | Anthropic (Greenhouse), OpenAI (Ashby), Google DeepMind (Google Careers) | public job boards |

Not collected (read these yourself): X/Twitter (paid API), the EleutherAI Discord (scraping breaks
Discord's terms), Stanford CS336 and career guides (not weekly). The site's "来源和方法" section
shows whether each source worked on the last run.

## How it is computed

- A week runs Monday to Sunday (UTC).
- Topics: keyword regexes on title + summary (`config/topics.json`); one item can be in several.
- Weights: lab post 4, researcher post 3, newsletter 2, forum 1.5; paper 1 + log2(1+upvotes)/2;
  HN 1 + log2(1+points/5)/2.
- Rising: (heat + 2) / (average of the 4 weeks before + 2) ≥ 1.8 and heat ≥ 6.
  Falling: ratio ≤ 0.5 and the earlier average ≥ 6.
- Job skills: keyword regexes (`config/skills.json`) on the description of each posting whose title
  contains "Research Engineer". Only the matched skills are stored, not the descriptions.

## Running

GitHub Actions runs `.github/workflows/update.yml` every day (06:17 Malaysia time):
`fetch_feeds.py` → `fetch_papers_hn.py` → `fetch_jobs.py` → `build.py`, commits `data/`, and
deploys `site/` to GitHub Pages. The first run backfills about 120 days of papers and HN stories.

Locally: `pip install -r requirements.txt`, run the four scripts in that order, then serve `site/`.

## Files

- `config/` sources, topics, skills
- `pipeline/` fetchers and the weekly build
- `data/items.json.gz` all collected items; `data/jobs/<week>.json` job snapshots;
  `data/status.json` last result per source
- `site/` the static page (`site/data/` is generated)
