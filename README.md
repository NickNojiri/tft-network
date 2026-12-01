# TFT Meta Herding: Information Cascades in a Strategy Community (CECS 427, Set 18)

**Problem:** Pros and streamers find a comp, tier-list sites amplify it, and the ladder copies it. Lobbies get
contested and players who follow blindly lose. We measure how strategies spread through the TFT community,
and when following the crowd stops paying off.

Data comes from two sources:

- **Track A, Riot API (wide):** thousands of timestamped Master+ NA matches, final boards and placements.
  Tests C and H1-H3.
- **Track B, pro VODs via Gemini (deep):** 25-40 games, round-by-round gold, HP, level, streaks. Tests H4-H5.

| | Hypothesis | Command |
|---|---|---|
| C | **Cascades:** a comp's ladder pick rate jumps after a pro VOD or tier-list update, by more than it moves on an ordinary day, with no patch in the window | `cascades` |
| H1 | **Strength vs popularity:** PageRank on a who-beat-whom comp graph measures strength and pick rate measures popularity. PageRank predicts held-out placement better, and the gap between the two is the herding | `h1` |
| H2 | **Cost of herding, shared pool:** more players on the same comp in a lobby = worse placement | `h2` |
| H3 | **Cost of herding, best response:** popular comps drift toward 4.5 avg placement as players pile in; players best-respond across patches | `h3` |
| H4 | Win streaks snowball, or loss-streak gold balances the lobby | `coven`, `vod`, `h4`, `sim` |
| H5 | Economy (interest, roll-down timing) predicts placement | `h4`, `sim` |

Each patch is analyzed separately, because balance changes reorder which comps are strong. H1 fits and
scores its rankings within one patch at a time. H2 compares each board to the same comp's average in the
same patch (comp x patch fixed effects). H3 works on one row per comp per patch. `h1` and `h2` print a
per-patch table next to the headline number.

## Status (November 18, 2026)

Pilot on 106 ranked games, analyzed patch by patch:
[docs/reports/TFT_pilot_report_2026-11-18.pdf](docs/reports/TFT_pilot_report_2026-11-18.pdf).

- **H2:** in Master+, each extra player on your comp costs about 0.76 places (95% CI +0.12 to +1.42,
  p = 0.003), in both patches with Master+ data. Lower ranks are mixed.
- **H1:** within a patch, pick rate predicts held-out placement about as well as PageRank. Only 1-8 test
  games per patch, so undecided.
- **H3 and C:** not testable on the pilot yet.

These games shaped the hypotheses, so the final tests run only on games downloaded after November 18.
The full download is in progress.

## Course concepts

| Concept | Where it shows up | Easley & Kleinberg |
|---|---|---|
| Information cascades | C: the ladder copying pros and tier lists | ch. 16 |
| Centrality and hubs | Which creators and sites start trends: `cascades --leaders` lead times | ch. 14 (hubs and authorities) |
| PageRank | H1: comp strength from a who-beat-whom graph | ch. 14 |
| Game theory | H2-H3: a contested comp as a congestion game, the meta as players best-responding | ch. 6-8 |
| Markets | H2: the shared champion pool as a limited supply that players compete for | Part III |
| Rich-get-richer | Tier lists feature popular comps, which makes them more popular (C, daily pick-rate curves) | ch. 18 |

## Proposed solution

**Contest-aware tier lists.** Next to each comp's strength (H1), show how crowded it is right now (current
pick rate) and what crowding costs (H2: placement lost per extra player on the same comp in your lobby).
A player can then see when a strong comp is too popular to be worth forcing.

Cascades form when people copy what others visibly do and set aside their own information (Banerjee 1992;
Bikhchandani, Hirshleifer & Welch 1992), and showing people what is popular makes outcomes more unequal
and less predictable (Salganik, Dodds & Watts 2006). A tier list that shows crowding next to strength
gives players a reason to deviate instead of copying. We publish only per-comp aggregates: player ids
stay in `data/raw/`, which is not committed.

## Setup (10 minutes)

```bash
git clone <this repo> && cd tft-network
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[gemini,dev]"
cp .env.example .env                                      # then paste your keys into .env
python -m pytest -q                                       # 26 tests, ~15 s
python -m tftnet demo                                     # full pipeline on synthetic data, ~35 s
python -m tftnet smoke                                    # needs RIOT_API_KEY: ~60 real matches, 2 min
```

The demo writes to `demo_run/`. Open `demo_run/out/claude_bundle.md` and `demo_run/out/figures/` to see
what the real outputs will look like. The synthetic data has known effects planted (congestion, comp
strength, best-response), and the tests check the analyses recover them.

Keys:
- **Riot**: developer.riotgames.com, sign in, copy the Development API Key. It expires every 24 hours.
  Everything is cached, so when it expires: new key into `.env`, rerun the same command.
- **Gemini**: aistudio.google.com, Get API key. Free tier allows about 8 hours of YouTube video per day.

Presenting it? See `DEMO.md`.

## Run it for real

### Track A: Riot data (do the seed step before Dec 1, when Set 19 resets the ladder)

```bash
python -m tftnet collect seed                 # Master+ NA puuids -> data/raw/seed_latest.json
python -m tftnet collect ids                  # match ids since Set 18 launch
python -m tftnet collect matches --limit 50   # first 50 matches, then STOP and check docs/findings.md Q1-Q6
python -m tftnet parse --any-queue            # prints queue ids and patches seen. Set TFT_QUEUE_IDS in .env
python -m tftnet collect matches              # the rest (~3,000 requests/hour on a dev key)
python -m tftnet parse
python -m tftnet label --export-validation --contention
python -m tftnet h1 && python -m tftnet h2 && python -m tftnet h3 && python -m tftnet coven
```

Lower ranks (Silver to Diamond, division II) go in their own folders so they never mix with Master+.
Matches have no rank in Riot's data, so each one gets `lobby_tier`: the rank of the seeded players it came from.

```bash
export TFTNET_DATA=data/lower TFTNET_OUT=out/lower    # PowerShell: $env:TFTNET_DATA="data/lower"; $env:TFTNET_OUT="out/lower"
python -m tftnet collect seed --tiers silver,gold,platinum,emerald,diamond --divisions II   # ~1,000 players
python -m tftnet collect ids
python -m tftnet collect matches --limit 8000
python -m tftnet parse && python -m tftnet label --contention
```

A dev key allows ~3,000 requests/hour and expires after 24 hours. Matches are fetched in a fixed shuffled
order, so a pull cut short still covers the whole set. Run seed and ids before Dec 1: after the Set 19 reset
the ladders are new and players' recent games are Set 19. Matches can be fetched any time. On Windows,
`scripts/full_pull.ps1` runs both pools in order and can simply be rerun after a new key.

Hand-label check: two teammates fill `label_a` / `label_b` in `out/label_validation_sample.csv`, then
`python -m tftnet label --score-validation out/label_validation_sample.csv`.

Cascades (C): copy `data/cascade_events.example.csv` to `data/cascade_events.csv` and add one row per pro
VOD or tier-list update: `date` (UTC; the upload or update time if you have it), `comp` (the label as
`label` writes it, e.g. `coven_ashe`), `kind` (`pro_vod` or `tier_list`), `source`, `url`. Then:

```bash
python -m tftnet cascades                       # lift vs placebo days, patch confounds, placement change
python -m tftnet cascades --leaders pros.csv    # + did pros play each comp before the ladder? (puuid column)
```

### Track B: VODs with Gemini

**Team members: follow `docs/VOD_TEAM_README.md`** (one file per streamer, `scripts/vod_data.py` to add, check and split by patch). `data/vods/catalog.csv` lists ~210 usable Set 18 VODs.

The manifest in the repo has 27 Keane games (two streams, 11/04 and 11/05). Use `gemini-3.5-flash-lite`:
it reads single frames well and is fast; bigger models time out on full games. Extraction uses ~1-minute
windows (`--windows`), about 40 calls per game. The free tier's daily cap stops it partway; everything is
cached in `data/vods/raw/`, so rerunning only fetches what is missing. On Windows,
`scripts/vod_extract_loop.ps1` reruns it every 30 min until every window is done.

```bash
export GEMINI_MODEL=gemini-3.5-flash-lite   # PowerShell: $env:GEMINI_MODEL="gemini-3.5-flash-lite"
python -m tftnet vod test-one        # ONE game. Compare 15 rounds to the video by eye before going further
python -m tftnet vod extract --windows --fps 0.5   # every game in the manifest, cached per 1-min window
python -m tftnet vod check           # consistency checks: HP never rises, stages in order, gold jumps...
python -m tftnet vod review          # Gemini re-reads each flagged round from a short high-fps clip
python -m tftnet vod build           # derived streaks/interest + accuracy vs your hand labels
python -m tftnet vod boards          # optional: board state at 2-1, 3-2, 4-1, 4-5 and last round
python -m tftnet h4
```

### Wrap up

```bash
python -m tftnet sim                 # economy simulation, calibrated to the VOD gold curves if present
python -m tftnet figures             # out/figures/*.png
python -m tftnet bundle --gemini     # out/claude_bundle.md + .zip, with Gemini's independent read
```

`python -m tftnet all` reruns parse through bundle from cached data.

### Handing results to Claude

Upload `out/claude_bundle.zip` (or paste `claude_bundle.md`) into a Claude chat and say "analyze this
bundle". The file opens with instructions: verdict per hypothesis with the numbers, artifacts to worry
about, the best findings for the talk, and where Claude agrees or disagrees with Gemini's read.

## How Gemini is used (three places)

1. **Extraction**: reads gold, HP, level, augment picks per round from YouTube links (no downloads).
2. **Self-review**: every round that fails a consistency check is re-sent as a 35-second clip at
   1 frame/sec, and Gemini reads it again. Pass-1 values are kept (`*_pass1` columns) so changes are auditable.
3. **Second opinion**: `bundle --gemini` has Gemini interpret the same result numbers independently.
   Two models disagreeing on a conclusion is a signal to look closer.

## Repo map

```
src/tftnet/
  riot/client.py, collect.py   rate-limited Riot API client, resumable collector
  parse.py                     match JSON -> players.parquet, train/test split
  label.py                     comp labeler + hand-validation sheet
  analysis/cascades.py         C: event study around pro VODs and tier-list updates, leader lead times
  analysis/pagerank.py         H1: PageRank, Bradley-Terry, baselines
  analysis/congestion.py       H2: fixed-effects slope, permutation test, unit contention
  analysis/equilibrium.py      H3: pick rate vs placement, cross-patch dynamics
  analysis/streaks.py          H4/H5 on VOD data, Coven spread on API data
  analysis/econ_sim.py         economy simulation, streak gold on vs off
  vod/                         Gemini schemas, prompts, client, checks, pipeline
  figures.py, bundle.py, cli.py
data/static/                   Set 18 champions, abilities, traits, items, augments (Mobalytics)
docs/                          plan, research, findings (fill in), VOD protocol, team plan, report outline
```

## Known gaps

- `data/static/wisps_partial.csv` has 29 of ~200 Wisps. Run `python -m tftnet static cdragon` on a normal
  internet connection to pull the full list from Community Dragon.
- Riot API checked live on 2026-11-18 (60 matches): queue 1100, unit ids and patches now map correctly.
  `game_version` is unreadable, so patches come from match dates in `data/static/patches.csv`; add a row
  when a new patch goes live. Gemini accuracy on TFT footage is still unchecked. `docs/findings.md` lists
  each check.
- Comp labels: the trait + carry rule in `label.py` leaves about 72% of real boards as `other`. Matching
  boards to TFT Academy's comp guides cut that to 8% in the pilot report, but that matcher is not in the
  code yet.
