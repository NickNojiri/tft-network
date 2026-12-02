# Findings log

Fill these in as you go. Code comments marked UNVERIFIED point here.

## Riot data (after the first 50 matches)

| # | Question | Expected | Answer | Where to change code |
|---|---|---|---|---|
| Q1 | Does a Set 18 participant have an `augments` field? | No (removed since Set 13) | **No.** Confirmed on 60 matches | `parse.py` |
| Q2 | Ranked `queue_id` (`parse --any-queue` prints counts) | 1100 | **1100** (44 of 60). The other 16 were 1090 (normal). `TFT_QUEUE_IDS=1100` is right | `.env` `TFT_QUEUE_IDS` |
| Q3 | Format of `character_id`, trait `name`, `itemNames` | `TFT18_Ahri`, `TFT18_Blossom`, `DA_...` | **Two formats, both `DA_`:** `DA_18_Ahri` and `DA_Sentinel18`; traits `DA_18_Blossom` and `DA_Juggernaut18`. Variants carry a suffix: `DA_Nidalee18_AP`, `DA_18_Akali_AD`, `DA_18_GnarSmall`. Items normalize fine (`spearofshojin`, `guinsoosrageblade`) | `static.norm`, `static.ALIASES` |
| Q4 | How do Lux variants and summons (trees, Tinybeaks, plants) appear in `units`? | | Lux is one id, `DA_Lux18_Base`, whatever the variant. Riftbeast monsters show as units: `DA_Krug18`, `DA_Brambleback18`, `DA_Scuttlecrab18`, `DA_Murkwolf18`, `DA_CrimsonRaptor18`, `DA_Gromp18_AP`, `DA_Cinderling18`, `DA_18_ElderDragon`. No trees, Tinybeaks or plants seen | `static.is_lux`, `label.py` |
| Q5 | `game_version` string and which value maps to 18.1 ... 18.6B | | **Unusable:** every match says `TFT Unreal Version ?.?.?.?`, so `patch` is `unknown` everywhere. Patch has to come from `game_datetime` and a table of Set 18 patch dates | `parse.patch_of` |
| Q6 | Max `count` accepted by match-ids endpoint | 200? | Not tested (the smoke test asks for 20) | `collect --per-player` |
| Q7 | Units in matches that do not join to `data/static/champions.csv` | none | **1,370 of 3,938 (35%)**, all from the `...18` suffix and the `_AP`/`_AD`/`Small` variants; every base name exists in `champions.csv`. Traits: `Juggernaut18`, `Riftbeast18`, `FloraFatalis18`, `Primal18`, `Emerald18` (static: `emeraldaspect`) miss the same way; `Slayer`, `Battlemage` and the six `...UniqueTrait` names are not in `traits.csv` at all | `static.norm`, `static.ALIASES` |

Smoke test 2026-11-18: 60 matches (2026-10-27 to 11-05), 7,269 Master+ NA players seeded, 18 s. Full report:
`out/smoke_report.md`.

Fixed the same day, rechecked on the same 60 matches without new API calls:
- **Q3/Q7:** `norm()` strips the `18` set suffix and the `_AP`/`_AD`/`_Base` endings, with aliases `gnarsmall` →
  `gnar` and `emerald` → `emeraldaspect`. Units not in static data: 1,370 of 3,938 → **0**. Still not in
  `traits.csv`: `Slayer`, `Battlemage` and the `...UniqueTrait` names (10% of trait rows). Labeling doesn't need
  them, because it reads trait levels from the match itself.
- **Q5:** `patch_of()` takes the patch from `game_datetime` and `data/static/patches.csv` (starts at 00:00 Pacific
  on each live date; 18.6 and 18.7 checked against Riot's patch schedule on 2026-11-18, 18.7 = Nov 17). The 60
  matches now split 18.5: 34, 18.6: 26. Mid-patches (18.xb) count as their main patch.
- **'other' share** is still 78% on the 44 ranked matches at `min_share` 0.02 (58% at the default 0.01). That's
  sample size, not names: 352 boards hold 169 distinct `{trait}_{carry}` labels. Recheck after the full pull,
  and use the hand-label check before trusting the labels.

Lower-rank sample, 2026-11-18 (`collect seed --tiers silver,gold,platinum,diamond --divisions II` with
`TFTNET_DATA=data/lower`, 112 calls, 2 min): 20 recent matches per tier, 62 of them ranked.
- `total_damage_to_players` and `players_eliminated` are **0 on all 1,120 boards** (Master+ and lower). Nothing
  in the analyses uses them, but don't build on them.
- Other queues seen: 1090 (normal), 1160, 1230, 6080. Only 1100 is kept.
- Lower-rank players' "3 most recent" matches reach back to 18.2, because many Gold/Silver accounts stopped
  playing weeks ago. Filter by patch or date when comparing ranks.

Quick check for Q3 and Q7:

```python
import pandas as pd, json
df = pd.read_parquet("data/processed/players.parquet")
units = pd.Series([u["raw_id"] for x in df["units"] for u in json.loads(x)])
print(units.value_counts().head(40))
print(df["units"].map(lambda x: [u["raw_id"] for u in json.loads(x) if u["cost"] is None]).explode().value_counts())
```

## Gemini (after `vod test-one`)

| # | Question | Answer |
|---|---|---|
| G1 | Which API path worked (`interactions` or `generate_content`)? See `api` in `data/vods/raw/*.json` | `interactions` (`200 OK` on `vod test-one`; confirm exact `"api"` string in `data/vods/raw/*.json`) |
| G2 | Did structured output work with a video in the same call? | Yes — returned structured round fields (`stage`, `timestamp`, `gold`, `hp`, `level`, `augment_picked`, `chunk`, `video_s`, `final_placement_gemini`) |
| G3 | Are returned timestamps relative to the clip or the full video? (code auto-detects) | Full video (`00:06` to `17:15` / `video_s` `6.0` to `1035.0` aligned with the YouTube VOD timeline) |
| G4 | Gold / HP / level correct on 15 rounds checked by eye | **7 / 15** gold exact (`9/15` within 3g; stuck at `6` on `2-7`–`3-5`), **13 / 15** HP (`13/14` visible matched; `2-3` read `87` vs `90`, `3-7` HP icon covered), **15 / 15** level |
| G5 | Where does a bought Wisp show on the HUD? | Not confirmed on the 15 checked frames; check VOD/HUD when a Wisp is bought |
| G6 | Is x-7 a monster round and x-4 a carousel in Set 18? (`vod/rounds.py`) | `2-7` (`09:00`) and `3-7` (`17:15`) appear as x-7 rounds; verify `x-4` and Set 18 rules against `vod/rounds.py` |
| G7 | HUD layout matches `vod/prompts.HUD_LAYOUT`? | Stage top-center, gold above shop (and top-center in combat), HP top-right, level on tactician bar/shop; stat panel (`3-7`) and chat/tracker overlays can occlude parts of the screen |
| G8 | Tokens/cost per game at fps 0.25 high resolution | Used `gemini-3.5-flash-lite` on `test-one`; check raw JSON/logs for exact token and cost numbers |

Go / no-go for Track B: G4 at 14/15 or better on gold and HP. If not, use Gemini only for timestamps and
have people read the numbers (about 5 minutes per game).

**Decision note (2026-12-01):** Gold scored **7 / 15** exact (below the `14/15` bar, with repeated `6` reads across `2-7`–`3-5`), while HP was **13 / 15** and Level was **15 / 15**. Flag for the team whether gold/HP should be manually verified/labeled or Gemini timestamps used with human number entry.

### `vod test-one` 15-round check (`k3soju_2026-09-25_g1`, `https://www.youtube.com/watch?v=LFEknv_Byfo`)

- **1-2 (`00:06`):** Stage `1-2`, Gold `0` (vid `0`), HP `100` (vid `100`), Level `1` — Match
- **1-3 (`00:41`):** Stage `1-3`, Gold `6` (vid `6`), HP `100` (vid `100`), Level `2` — Match
- **1-4 (`01:21`):** Stage `1-4`, Gold `0` (vid `6`), HP `100` (vid `100`), Level `3` — Gold mismatch (`0` vs `6`)
- **2-1 (`02:45`):** Stage `2-1`, Gold `10` (vid `10`), HP `100` (vid `100`), Level `3`, Augment `Lucky Gloves` — Match
- **2-2 (`04:02`):** Stage `2-2`, Gold `12` (vid `12`), HP `96` (vid `96`), Level `3` — Match
- **2-3 (`05:20`):** Stage `2-3`, Gold `20` (vid `20`), HP `87` (vid `90`), Level `4` — HP mismatch (`87` vs `90`)
- **2-5 (`07:15`):** Stage `2-5`, Gold `31` (vid `30`), HP `85` (vid `85`), Level `4` — Gold off by 1 (`31` vs `30`)
- **2-6 (`07:50`):** Stage `2-6`, Gold `30` (vid `30`), HP `85` (vid `85`), Level `4` — Match
- **2-7 (`09:00`):** Stage `2-7`, Gold `6` (vid `30`), HP `85` (vid `85`), Level `5` — Gold mismatch (`6` vs `30`)
- **3-1 (`10:02`):** Stage `3-1`, Gold `6` (vid `41`), HP `85` (vid `85`), Level `5` — Gold mismatch (`6` vs `41`)
- **3-2 (`11:15`):** Stage `3-2`, Gold `6` (vid `51`), HP `85` (vid `85`), Level `5`, Augment `Focused Fire` — Gold mismatch (`6` vs `51`)
- **3-3 (`13:39`):** Stage `3-3`, Gold `6` (vid `50`), HP `74` (vid `74`), Level `6` — Gold mismatch (`6` vs `50`)
- **3-5 (`15:23`):** Stage `3-5`, Gold `6` (vid `58`), HP `67` (vid `67`), Level `6` — Gold mismatch (`6` vs `58`)
- **3-6 (`15:52`):** Stage `3-6`, Gold `53` (vid `53`), HP `67` (vid `67`), Level `6` — Match
- **3-7 (`17:15`):** Stage `3-7`, Gold `55` (vid `52`), HP `67` (vid HP icon covered by stat panel), Level `7` — Gold off by 3 (`55` vs `52`)
```[cite: 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
