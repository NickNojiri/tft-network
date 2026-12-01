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
| G1 | Which API path worked (`interactions` or `generate_content`)? See `api` in `data/vods/raw/*.json` | |
| G2 | Did structured output work with a video in the same call? | |
| G3 | Are returned timestamps relative to the clip or the full video? (code auto-detects) | |
| G4 | Gold / HP / level correct on 15 rounds checked by eye | __ / 15, __ / 15, __ / 15 |
| G5 | Where does a bought Wisp show on the HUD? | |
| G6 | Is x-7 a monster round and x-4 a carousel in Set 18? (`vod/rounds.py`) | |
| G7 | HUD layout matches `vod/prompts.HUD_LAYOUT`? | |
| G8 | Tokens/cost per game at fps 0.25 high resolution | |

Go / no-go for Track B: G4 at 14/15 or better on gold and HP. If not, use Gemini only for timestamps and
have people read the numbers (about 5 minutes per game).
