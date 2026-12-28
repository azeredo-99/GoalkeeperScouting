# Goalkeeper Scouting 🧤⚽

> A goalkeeper scouting methodology, built on open data — real event data, real statistical benchmarking, and explainable scouting preferences instead of a black-box rating.

> **What this is, and what it isn't.** The data is historical: the large StatsBomb league samples are from 2015/16, and the most recent slice (FBref) is 2024/25, Shot Stopping only. Market value and club are *current* Transfermarkt figures, not values at the time of each season. So this is a demonstration of a scouting workflow and of transparent goalkeeper metrics, not a live recruitment database.

**🔗 Live demo: [goalkeeper-scouting.onrender.com](https://goalkeeper-scouting.onrender.com)** — try *Jan Oblak* or *Manuel Neuer* on the Discover page.

This is a personal portfolio project. It's built on free, open football data (StatsBomb Open Data) and is deliberately designed to be **transparent**: every number you see is traceable to a metric, a sample size, and a real comparison group. There is no single "goalkeeper score."

---

## What is this?

Goalkeeper analytics is often less comprehensively represented in general football analytics tools than outfield and attacking analysis. Goalkeeper Scouting tries to fix that, following a scout's actual workflow:

**Discover** candidates → **Profile** a goalkeeper in context → **Benchmark** them against real peers → find **Similar** goalkeepers → match against a **Scouting Profile** → **Shortlist** and add notes → generate a print-ready **Scouting Report**.

Most of the dataset is computed from raw StatsBomb match events — saves, sweeper actions, passes — not pre-aggregated stats from someone else's site. A smaller, clearly-labelled 2024/25 slice is the exception: see [Data](#data) below.

---

## See it in action

Here's a walkthrough of a real scouting session, screenshotted straight from the running app against the live dataset.

### 1. Start on Discover

Search for a specific goalkeeper by name, or switch to "Discover by profile" to filter by competition, season, age, market value, minutes and performance thresholds.

![Discover — search](docs/screenshots/discover-search.png)

### 2. Open a Player Profile

Everything about one goalkeeper, in one specific competition/season sample — market context, a performance snapshot, plain-language takeaways, and a peer-group benchmark with real percentiles (never a global "how good is this keeper" score).

![Player Profile](docs/screenshots/player-profile.png)

The same page handles an incomplete sample just as honestly. Jordan Pickford's 2024/25 Premier League season comes from FBref (see [Data](#data)) — a small "Source: FBref" label marks it, Shot Stopping and its benchmark percentile are real, and Sweeping/Distribution show `N/A — no recorded actions` rather than a fabricated `0`, because that source genuinely doesn't have those fields yet.

![Player Profile — FBref source, partial data](docs/screenshots/player-profile-fbref.png)

### 3. Find Similar Goalkeepers

Adjustable-weight style similarity across Shot Stopping, Distribution and Proactivity, with a short explanation of what's closest and what differs between two players. Clearly labelled as model output, not a scout's judgement.

![Similar Goalkeepers](docs/screenshots/similar-goalkeepers.png)

### 4. Or start from what you're looking for: Scouting Profiles

Instead of a reference player, define what you actually want — a **High-Line Sweeper**, a **Possession Goalkeeper**, a **Young Prospect** — as a set of weighted preferences with minimums/maximums. This is scout-defined criteria, never a rating.

![Scouting Profiles](docs/screenshots/scouting-profiles.png)

### 5. Discover, matched against that profile

Turn the profile filter on and every result gets a **Scouting Match** badge — matched / unmet / insufficient-data counts, plus an optional, secondary, explainable match percentage. Missing data is never treated as a poor match.

![Discover with Scouting Match](docs/screenshots/discover-scouting-match.png)

### 6. Shortlist and annotate

Save candidates, set priority and status, and add scout notes — kept visibly separate from the statistical evidence above them.

![Shortlist](docs/screenshots/shortlist.png)

### 7. Generate the Scouting Report

A single, print-ready page combining the snapshot, takeaways, full metric breakdown, benchmark, similar goalkeepers and scout notes for one player/context — ready to hand to someone else.

![Scouting Report](docs/screenshots/scouting-report.png)

### 8. And know exactly how much to trust it

The Data Coverage page shows, per competition/season, how many goalkeepers the system actually has and how many clear the benchmarking threshold — no invented numbers, no hiding a thin sample. It also names the source of every context (StatsBomb or FBref) and explains, in plain language, where the two sources differ.

![Data Coverage](docs/screenshots/data-coverage.png)

---

## Data

**[StatsBomb Open Data](https://github.com/statsbomb/open-data)** is the performance source — free, event-level football data (every pass, shot, and goalkeeper action, located on the pitch). Every metric in this project is derived directly from those raw events, not taken pre-calculated from anywhere.

**Transfermarkt** supplies market value, date of birth, and current club — kept deliberately separate from performance data, so a player's market status never leaks into their statistical sample. Age is calculated at the time of each season; market value and club are the *current* figures and are labelled "Current" everywhere in the app.

**FBref (2024/25, Shot Stopping only)** — a bounded exception to the rule above. StatsBomb Open Data has no current-season league coverage, so save %, shots faced, shots saved, and goals conceded for the Premier League, La Liga, Bundesliga, Serie A, and Ligue 1 2024/25 seasons come from a one-time manual export of FBref's own already-aggregated goalkeeping table (209 rows, `source="fbref"` in the database, structurally isolated from StatsBomb — own competition IDs, own coverage rows, never combined in the same peer group or similarity comparison). This is not a running or scheduled scraper: FBref/Sports Reference's Terms of Use prohibit automated collection, so this was a deliberate, one-off, manually-triggered export for a portfolio project rather than a pipeline this repository runs on its own. See [Methodology](#methodology) for what this source can and can't fill in, and [Limitations](#limitations) for why it stops at Shot Stopping.

**Not used:** SofaScore, FotMob, Flashscore, and WhoScored were investigated as potential current-season sources and are not scraped or integrated anywhere in this project — each has terms-of-service language against automated collection at least as explicit as FBref's, and none was judged worth the same one-off exception.

## Methodology

- **Shot Stopping** — save %, shots faced/saved, goals conceded (shots that never forced a save are excluded from the save-% denominator), and **goals prevented**
- **Goals prevented** — every StatsBomb save or goal event links to the exact shot it answers, so the app reads that shot's StatsBomb xG. StatsBomb xG is a pre-shot model fitted on *all* shots, and on-target shots score far more often than it predicts, so the on-target xG is calibrated once per competition/season (goals conceded ÷ on-target xG over all its goalkeepers). Goals prevented = calibrated expected goals − goals conceded: **goals saved compared with an average goalkeeper in the same league and season** (it sums to zero across the context). Penalties excluded. It accounts for chance quality, which save % does not, but it is not post-shot xG (PSxG): it doesn't know where in the goal the shot went. StatsBomb only — FBref rows stay `NULL`, because the 2024/25 export has no PSxG values. Example: at the 2022 World Cup, Diogo Costa saved only 66.7% of on-target shots but prevented about +3.2 goals, because the chances he faced were unusually good.
- **Sweeping / Proactivity** — sweeper actions /90, average and max distance from goal, sweeper actions **outside the box** /90 (the high-line signal), and the share where the keeper kept the ball (claim) rather than clearing it. There is **no sweeper success rate**: across all 3,501 StatsBomb `Keeper Sweeper` events in this dataset, the outcome is always `Claim` or `Clear` — a keeper who comes out and loses is not recorded as a sweeper action, so a success % would always read 100%.
- **Area dominance** — opponent crosses and high passes (set pieces included) that end in the keeper's penalty area while he is on the pitch, and how many he claimed or punched. Dropped catches and missed punches (outcome `Fail`) don't count as stops. Close to FBref's "crosses stopped %", but it also counts high balls not flagged as crosses, because keepers claim those too. Median across keepers with 1,800+ minutes: 6.7%.
- **Distribution** — pass success %, average pass length, long-ball %

**Units:** StatsBomb pitch coordinates are in yards (120 × 80), so distances are calculated and stored in yards and converted to metres once, when the app loads the data (`gk_scouting/units.py`). Every distance you see or set (sweeper distance, pass length, scouting-profile thresholds) is in metres; the long-ball threshold is 40 yards (about 37 m).

**Penalties:** StatsBomb goals conceded and save % exclude all penalties (shoot-out and in-game), so the app labels them *non-penalty*. FBref `GA` includes penalties, and the app labels it that way.

Minutes are computed from real lineup/substitution/red-card events, not estimated. A metric with no underlying events is shown as missing, never as `0`. Sample size is always visible next to every stat — the app tells you when a percentage is based on 3 shots vs. 30.

**FBref rows (2024/25) only ever populate Shot Stopping.** FBref's basic goalkeeping table has no equivalent to sweeper actions, defensive distance, or pass distribution, so those fields are `NULL` for FBref performances — never `0`, never estimated. A same-named metric isn't always the same definition either: StatsBomb's `shots_faced` counts every shot faced (on target or not); FBref's is `SoTA` (Shots on Target Against) only. The UI labels this explicitly on FBref performances rather than reusing the StatsBomb wording. FBref does publish an "Advanced Goalkeeping" table with sweeper/passing metrics, but the six columns this project would need from it (`#OPA`, `#OPA/90`, `AvgDist`, `Att (GK)`, `AvgLen`, `Launch%`) had zero non-null values across all 209 players in all five 2024/25 CSVs — FBref's source table returned those columns empty at the time of the 2024/25 export, confirmed by inspecting the raw scraped HTML cell-by-cell rather than assumed from the CSV alone. Rather than leave those fields unfilled with a guess, they stay `NULL`, exactly as this project's own rule requires: no invented approximation, ever.

**Performance Benchmark** compares a goalkeeper only against peers in the *same competition and season* (see the sample rules under [Dataset](#dataset)) on save %, goals prevented /90, sweeping (incl. outside-box actions /90), high balls stopped % and distribution, using percentile rank with tie handling. **Similarity** uses robust z-scores and a weighted exponential-decay function across six style metrics. **Scouting Match** evaluates one player, in one context, against one profile's preferences — always `matched` / `unmet` / `insufficient_data`, never a combined score presented as fact.

## Tech Stack

**Backend** — Python, FastAPI, PostgreSQL, SQLAlchemy, Alembic, pandas, [`statsbombpy`](https://pypi.org/project/statsbombpy/)
**Frontend** — React 19, TypeScript, Vite
**Data** — StatsBomb Open Data, FBref (2024/25 Shot Stopping only), Transfermarkt
**Testing** — pytest (334 tests), TypeScript build checks

## Dataset

| | |
|---|---|
| Goalkeeper-performance rows | **619** (410 StatsBomb + 209 FBref) |
| Unique players | **480** |
| Competition/season contexts | **18** (13 StatsBomb + 5 FBref) |
| Contexts with strong statistical coverage | **12** |

| Competition | Season | Source | Goalkeepers | Benchmarkable | Coverage |
|---|---|---|---:|---:|---|
| Premier League | 2015/2016 | StatsBomb | 48 | 27 (≥900 min) | Strong |
| Ligue 1 | 2015/2016 | StatsBomb | 46 | 27 (≥900 min) | Strong |
| Premier League | 2024/2025 | FBref | 44 | 26 (≥900 min) | Strong |
| La Liga | 2024/2025 | FBref | 45 | 25 (≥900 min) | Strong |
| Serie A | 2024/2025 | FBref | 47 | 25 (≥900 min) | Strong |
| La Liga | 2015/2016 | StatsBomb | 45 | 23 (≥900 min) | Strong |
| Serie A | 2015/2016 | StatsBomb | 48 | 22 (≥900 min) | Strong |
| Ligue 1 | 2024/2025 | FBref | 35 | 22 (≥900 min) | Strong |
| 1. Bundesliga | 2024/2025 | FBref | 38 | 21 (≥900 min) | Strong |
| UEFA Euro | 2024 | StatsBomb | 29 | 16 (≥345 min) | Strong |
| FIFA World Cup | 2018 | StatsBomb | 41 | 15 (≥345 min) | Strong |
| FIFA World Cup | 2022 | StatsBomb | 41 | 15 (≥345 min) | Strong |
| African Cup of Nations | 2023 | StatsBomb | 31 | 13 (≥345 min) | Partial |
| Ligue 1 | 2022/2023 | StatsBomb | 25 | 1 (≥900 min) | Limited |
| 1. Bundesliga | 2023/2024 | StatsBomb | 23 | 1 (≥900 min) | Limited |
| La Liga | 2020/2021 | StatsBomb | 23 | 1 (≥900 min) | Limited |
| Major League Soccer | 2023 | StatsBomb | 8 | 1 (≥225 min) | Limited |
| Champions League | 2018/2019 | StatsBomb | 2 | 0 (≥180 min) | Insufficient |

**Sample rules.** A goalkeeper is ranked only if both he and his peers reach the context's minutes threshold: **900 minutes** (10 full matches) in a league season; in a short competition, where no keeper can reach 900, **half the minutes of the most-used keeper** (345 at a World Cup); never below 180. A sample under the threshold is shown but never given a percentile. Percentiles need **at least 8** comparable goalkeepers (8–14 is flagged as a small sample). Save % carries a 90% range, so 15 saves out of 20 reads as "75% (57–87%)", not as a precise number. Coverage: Strong ≥15 benchmarkable, Partial 8–14, Limited 1–7.

Four of the StatsBomb "strong" contexts are full **2015/16 season** releases (380 matches for La Liga/Premier League/Serie A, 377 for Ligue 1). The five FBref contexts are full **2024/25 seasons** — a more recent historical slice with large peer groups, but Shot Stopping only (see [Data](#data)/[Methodology](#methodology)).

**Important limitation:** StatsBomb Open Data is a static, historical release — it has no current-season league coverage at all, which is why FBref fills that specific gap. Bundesliga and MLS are capped at what StatsBomb has actually published for those leagues (34 and 6 matches). Champions League Open Data is extremely sparse (one match per season).

## Local Setup

```bash
git clone https://github.com/azeredo-99/GoalkeeperScouting.git
cd GoalkeeperScouting

python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS/Linux

pip install -r requirements.txt

docker compose up -d
alembic upgrade head
# copy .env.example to .env and set DATABASE_URL first

python download_extended_data.py
python ingest_performances.py

# optional: rebuild the demo snapshot's event-derived columns (goals prevented, area, sweeper detail) from raw StatsBomb events
python scripts/compute_event_metrics.py

uvicorn gk_scouting.api.main:app --app-dir src --port 8000
```

The FBref 2024/25 slice (`source="fbref"`) is not part of this default flow — it was a one-off manual export (see [Data](#data)) using `fetch_fbref_gk_2024_25.py` and `ingest_fbref_2024_25.py`, and the raw CSVs it depends on live under `data/raw/fbref/2024-25/`. A fresh clone works fully without it; StatsBomb ingestion above is the repeatable, automatic path.

```bash
cd frontend
npm install
npm run dev
```

```bash
pytest
```

## Limitations

- **FBref's Advanced Goalkeeping table did not provide the Sweeping/Distribution fields we need for 2024/25 at the time of the export.** It was investigated as the way to fill those fields — the mapping was fully planned, down to the exact FBref column names — but the six target columns (`#OPA`, `#OPA/90`, `AvgDist`, `Att (GK)`, `AvgLen`, `Launch%`) had zero non-null values across all 209 players in all five 2024/25 CSVs, confirmed by inspecting the raw scraped HTML, not assumed from an empty CSV. Implementing the mapping as planned would add code for zero actual data. Left `NULL`, honestly, rather than filled with an approximation — same rule as everywhere else in this project.
- Player identity across sources is handled by an alias list, not a numeric ID. FBref uses common names ("Alisson"), StatsBomb full legal names ("Alisson Ramsés Becker"). `scripts/build_player_aliases.py` pairs them only when the names are compatible, the pair is unique in both directions, and nothing contradicts it (same Transfermarkt player when both are linked; FBref birth year equal to the Transfermarkt date of birth). The result, 22 pairs with the evidence for each, is committed in `data/demo/player_aliases.csv` and reviewed by hand. The app shows the FBref name and notes the StatsBomb spelling on the profile. A pair the rules cannot confirm stays as two players — a split player is a smaller error than two players merged into one.
- Transfermarkt matching is by name. A full name that contains two different Transfermarkt goalkeepers (e.g. "Sergio Rochet Álvarez" holds both "Sergio Rochet" and "Sergio Álvarez") is left without market data instead of guessing; 10 names are in that state.
- Market value and club are current Transfermarkt values, not historical ones. A 2015/16 sample shows today's value; this is labelled in the UI, but historical valuations are not used yet.
- Custom Scouting Profiles created in the UI live in browser storage only — server-side Discover matching still supports just the three built-in profiles.
- Portfolio project — no authentication, no multi-user support. The public demo runs as a single free Render service (Docker: FastAPI serving the React build, data snapshot in SQLite); custom Scouting Profiles and the Shortlist live in your browser only.

## Roadmap

**Done:** dataset expansion (5 StatsBomb competitions, 1,581 matches), FBref 2024/25 Shot Stopping integration (5 leagues, 209 rows, dual-source Data Coverage), Player Profile, Scouting Report, Performance Benchmark, Similar Goalkeepers, Scouting Profiles & Scouting Match, Data Coverage, Shortlist with scout notes.

**Investigated, blocked at the source:** FBref Advanced Goalkeeping (`keepersadv`) for Sweeping/Distribution on the 2024/25 slice — revisit once FBref actually publishes those columns for the season.

**Next:** wiring custom Scouting Profiles into server-side Discover matching, deeper historical StatsBomb coverage.

---

## Author

**Guilherme Azeredo** 

[GitHub](https://github.com/azeredo-99) · [LinkedIn](https://www.linkedin.com/in/azered0/) · [guiazeredo.pt](https://guiazeredo.pt)

## License / Data Attribution

For educational and portfolio purposes. StatsBomb Open Data is used under StatsBomb's public data terms — published analysis should credit StatsBomb ([media pack](https://statsbomb.com/media-pack/)). Transfermarkt data is subject to Transfermarkt's own terms. The FBref 2024/25 slice was obtained via a one-off manual export, not an automated pipeline this repository runs — see [Data](#data) for the full disclosure of what was done and why.
