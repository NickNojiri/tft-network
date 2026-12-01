# VOD data: team setup and rules

Each teammate owns one or two streamers and extracts round-by-round data (gold, HP, level per round) from
their YouTube VODs with Gemini. Everyone's data must come out in **the same format**, so we can merge it,
check it and split it by patch. Following this file gets you there.

> **Using ChatGPT or Claude to help you set this up?** Paste this whole file into it first, and tell it:
> *"Follow docs/VOD_TEAM_README.md exactly. Do not change file formats, column names, or game_id rules.
> Do not edit files outside data/vods/manifests/<my streamer>.csv and data/vods/rounds/<my streamer>.csv.
> Run `python scripts/vod_data.py check <streamer>` and show me the output before I commit."*

## 1. One-time setup (10 min)

```powershell
git fetch; git checkout framing/meta-herding; git pull
python -m venv .venv
.venv\Scripts\activate                      # Mac/Linux: source .venv/bin/activate
pip install -e ".[gemini,dev]"
copy .env.example .env                      # Mac/Linux: cp .env.example .env
python -m pytest -q                         # should print "26 passed"
```

Put your own Gemini key in `.env` (`GEMINI_API_KEY=...`, free at aistudio.google.com). **Never commit `.env`,
never paste the key into chat, Discord, or an AI assistant.** Then set the model for this terminal:

```powershell
$env:GEMINI_MODEL="gemini-3.5-flash-lite"   # Mac/Linux: export GEMINI_MODEL=gemini-3.5-flash-lite
```

## 2. Pick your streamer

Open `data/vods/catalog.csv` (every known Set 18 VOD, built by `scripts/vod_catalog.py`). Filter
`usable = yes`. Claim a streamer in Discord so two people don't do the same one.

| Streamer | Riot ID | Usable VODs | Game chapters in description? |
|---|---|---|---|
| Keane | enaek#1234 | 21 | yes (done: 27 games, 11/04–11/05) |
| k3soju | ? | 29 | yes |
| BoxBox | ? | 18 | some |
| dpei | dpei#NA1 | 19 | no |
| Wasianiverson | ? | 23 | no |
| robinsongz | robinsongz#888 (likely: 57 games in our Riot data) | 20 | no |
| Cammy | ? | 27 | no |
| Dishsoap | dishsoap#NA21? (3 games in our Riot data, confirm) | 19 | no |
| Setsuko | ? | 19 | no |
| schnekec | ? | 18 | no |

Find the Riot ID (NAME#TAG) on lolchess.gg or in the streamer's description. It lets us check placements
against the Riot API.

Rules for choosing videos:
- **Set 18 ranked only.** Skip Set 19 / PBE, watch parties, co-streams, casting, viewer games.
- Tournament games (cups, regionals) are fine if it is the streamer's own screen; keep them, `kind=event` in the catalog marks them.
- **Take every game in a video, wins and losses, in order.** Never pick only good games.
- Aim for 15–30 games per streamer, spread over at least 2 patches if you can.

## 3. Add games to your manifest

```powershell
python scripts/vod_data.py new <streamer> <video_id> --riot NAME#TAG
```

This writes `data/vods/manifests/<streamer>.csv`, one row per game.
- Video has chapters (k3soju, Keane, some BoxBox): rows are filled automatically. Spot-check 2 of them.
- No chapters: you get one placeholder row. Scrub the video and fill one row per game:
  `start_s` = second the game starts (stage 1-1), `end_s` = second the placement screen shows. Copy the row
  for each game and bump `g1`, `g2`, ...

**Format (do not change):**

| column | rule | example |
|---|---|---|
| game_id | `<streamer>_<YYYY-MM-DD>_g<N>`, lowercase, prefix = file name | `dpei_2026-11-04_g3` |
| video_url | `https://www.youtube.com/watch?v=<11-char id>` | |
| start_s, end_s | whole seconds into the video | `7669`, `9563` |
| channel | YouTube handle | `dpeitft` |
| streamer_name | in-game name shown in the HP list | `dpei` |
| streamer_riot_id | NAME#TAG | `dpei#NA1` |
| patch | from `data/static/patches.csv` by stream date (the `new` command fills it) | `18.6` |
| final_placement | 1–8, read from the end screen; blank if unsure | `4` |
| notes | anything | |

Check it before running Gemini:

```powershell
python scripts/vod_data.py check <streamer>
```

Fix every `ERROR`. `WARN` is fine to commit, but read it.

## 4. Extract with Gemini

```powershell
python scripts/vod_data.py use <streamer>     # pipeline manifest = only your games
python -m tftnet vod extract --windows --fps 0.5
python -m tftnet vod check
python -m tftnet vod review
python scripts/vod_data.py export <streamer>   # -> data/vods/rounds/<streamer>.csv
python scripts/vod_data.py check <streamer>
```

- About 40 Gemini calls per game. The free tier's daily cap stops it partway (HTTP 429). That's fine: results
  are cached in `data/vods/raw/`, so just rerun the same command the next day. On Windows,
  `powershell -ExecutionPolicy Bypass -File scripts\vod_extract_loop.ps1` reruns it every 30 min for you.
- `vod check` flags impossible readings (HP going up, gold jumps). `vod review` has Gemini reread those rounds.

## 5. Spot-check accuracy (required, 15 min)

Pick 5 random rounds from your `rounds/<streamer>.csv`, open the video at `timestamp`, and compare gold,
HP, level with the screen (read the last frame before combat starts). Post in Discord:
`<streamer>: 5 rounds checked, gold x/5, HP x/5, level x/5`. If fewer than 3/5 are right on any field, stop
and tell the group before extracting more.

## 6. Commit only your two files

```powershell
git add data/vods/manifests/<streamer>.csv data/vods/rounds/<streamer>.csv
git commit -m "VOD data: <streamer>, N games"
git pull --rebase; git push
```

Don't commit `data/vods/manifest.csv`, `data/vods/raw/`, `.env`, or anything in `out/`.

## 7. Merge, check and split everyone's data (anyone can run this)

```powershell
python scripts/vod_data.py check          # all streamers; exits with an error if any file is broken
python scripts/vod_data.py split          # -> out/vod_by_patch/<patch>/manifest.csv, rounds.csv
```

`split` prints a streamer × patch table of games extracted. **Analyze each patch separately; never pool
patches** (comp strength changes every patch). To run H4 on everything:

```powershell
python scripts/vod_data.py use all
python -m tftnet vod build
python -m tftnet h4
```

## Rounds file format (`data/vods/rounds/<streamer>.csv`, written by `export`, don't edit by hand)

`game_id, stage, video_s, timestamp, gold, hp, level, augment_picked, n_reads, flags, review, gold_pass1,
hp_pass1, level_pass1, final_placement_gemini`. One row per round, read from the last planning frame before
combat. `*_pass1` keep the first reading when `vod review` changed it.

## Help

- `check` errors explain the fix. Most are a wrong `game_id`, a missing `start_s`/`end_s`, or overlapping games.
- 429 errors = daily cap. Wait and rerun.
- Anything else: post the exact error in Discord (not your key).
