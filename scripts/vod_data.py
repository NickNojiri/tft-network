"""Team tool for VOD data: one file per streamer, same format for everyone, checked before it is committed.

    python scripts/vod_data.py new <streamer> <video_id> [--riot NAME#TAG]  add a video's games to manifests/<streamer>.csv
    python scripts/vod_data.py use <streamer|all>                          write data/vods/manifest.csv for the pipeline
    python scripts/vod_data.py export <streamer>                           pipeline output -> rounds/<streamer>.csv
    python scripts/vod_data.py check [<streamer>]                          check manifests and rounds (exit 1 on errors)
    python scripts/vod_data.py split                                       everything, split by patch -> out/vod_by_patch/

Files (all committed):
    data/vods/catalog.csv               every known Set 18 VOD (scripts/vod_catalog.py)
    data/vods/manifests/<streamer>.csv  one row per game, MANIFEST_COLS
    data/vods/rounds/<streamer>.csv     one row per round, ROUND_COLS
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

VOD = Path("data/vods")
MAN_DIR, ROUND_DIR = VOD / "manifests", VOD / "rounds"
MANIFEST_COLS = ["game_id", "video_url", "start_s", "end_s", "channel", "streamer_name", "streamer_riot_id",
                 "patch", "final_placement", "notes"]
ROUND_COLS = ["game_id", "stage", "video_s", "timestamp", "gold", "hp", "level", "augment_picked", "n_reads",
              "flags", "review", "gold_pass1", "hp_pass1", "level_pass1", "final_placement_gemini"]
GAME_ID = re.compile(r"^(?P<s>[a-z0-9]+)_(?P<d>2026-\d\d-\d\d)_g(?P<n>\d+)$")
STAGE = re.compile(r"^[1-7]-[1-7]$")


def _patches() -> pd.DataFrame:
    p = pd.read_csv("data/static/patches.csv", dtype={"patch": str})
    p["start"] = pd.to_datetime(p["start_utc"]).dt.strftime("%Y-%m-%d")
    return p


def patch_on(date: str) -> str:
    p = _patches()
    ok = p[p["start"] <= date]
    return ok["patch"].iloc[-1] if len(ok) else ""


def stage_key(s: str) -> int:
    a, b = s.split("-")
    return int(a) * 10 + int(b)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


# ------------------------------------------------------------------ new
def cmd_new(streamer: str, video_id: str, riot: str = ""):
    """Add every game of one video. Uses the chapter marks in data/vods/catalog.csv when the video has them;
    otherwise writes one placeholder row you must fill (start_s/end_s from the video)."""
    s = _key(streamer)
    cat = pd.read_csv(VOD / "catalog.csv", dtype=str).set_index("video_id")
    if video_id not in cat.index:
        sys.exit(f"{video_id} is not in data/vods/catalog.csv. Add the channel to scripts/vod_catalog.py and rerun it.")
    v = cat.loc[video_id]
    if v["usable"] != "yes":
        print(f"WARNING: catalog marks this video usable=no (set18={v.get('stream_date')}, title={v['title'][:60]!r})")
    marks = [int(x) for x in str(v["game_marks_s"]).split(";") if x and x != "nan"]
    ends = marks[1:] + [int(v["length_s"])]
    date = v["stream_date"]
    f = MAN_DIR / f"{s}.csv"
    old = pd.read_csv(f, dtype=str) if f.exists() else pd.DataFrame(columns=MANIFEST_COLS)
    taken = old["game_id"][old["game_id"].str.contains(f"_{date}_g", na=False)]
    n0 = max([int(GAME_ID.match(g)["n"]) for g in taken], default=0)
    riot = riot or (old["streamer_riot_id"].dropna().iloc[0] if len(old) else "")
    name = riot.split("#")[0] if riot else (v.get("riot_name") or "")
    base = dict(video_url=v["url"], channel=v["handle"], streamer_name=name, streamer_riot_id=riot,
                patch=patch_on(date), final_placement="")
    rows = ([dict(base, game_id=f"{s}_{date}_g{n0 + i + 1}", start_s=a, end_s=b, notes="chapter mark")
             for i, (a, b) in enumerate(zip(marks, ends)) if b - a >= 900]
            or [dict(base, game_id=f"{s}_{date}_g{n0 + 1}", start_s="", end_s="", notes="FILL start_s/end_s; one row per game")])
    new = pd.concat([old, pd.DataFrame(rows)], ignore_index=True)[MANIFEST_COLS]
    MAN_DIR.mkdir(parents=True, exist_ok=True)
    new.to_csv(f, index=False)
    print(f"{f}: +{len(rows)} rows ({'from chapters' if marks else 'placeholder, fill times by hand'})")


# ------------------------------------------------------------------ use / export
def cmd_use(which: str):
    files = sorted(MAN_DIR.glob("*.csv")) if which == "all" else [MAN_DIR / f"{_key(which)}.csv"]
    m = pd.concat([pd.read_csv(f, dtype=str) for f in files], ignore_index=True)[MANIFEST_COLS]
    m = m[m["start_s"].notna() & m["end_s"].notna()]
    m.to_csv(VOD / "manifest.csv", index=False)
    print(f"data/vods/manifest.csv: {len(m)} games from {', '.join(f.stem for f in files)}")


def cmd_export(streamer: str, src: str = ""):
    s = _key(streamer)
    ids = set(pd.read_csv(MAN_DIR / f"{s}.csv", dtype=str)["game_id"])
    src = Path(src) if src else next((VOD / n for n in ["gemini_rounds_checked.csv", "gemini_rounds_raw.csv"]
                                      if (VOD / n).exists()), None)
    if src is None:
        sys.exit("No pipeline output yet. Run: python -m tftnet vod extract --windows --fps 0.5, then vod check, vod review")
    r = pd.read_csv(src)
    r = r[r["game_id"].isin(ids)].copy()
    for c in ROUND_COLS:
        if c not in r:
            r[c] = pd.NA
    r = r[ROUND_COLS]
    r = r[r["stage"].astype(str).str.fullmatch(r"[1-7]-[1-7]")]   # drop misread stages like 3-20
    # Impossible reads (e.g. HP 101) are blanked and flagged instead of failing `check`.
    for col, lo, hi in [("gold", 0, 300), ("hp", 0, 100), ("level", 1, 10)]:
        v = pd.to_numeric(r[col], errors="coerce")
        bad = v.notna() & ((v < lo) | (v > hi))
        if bad.any():
            r.loc[bad, "flags"] = r.loc[bad, "flags"].fillna("").astype(str) + f";{col}_out_of_range_blanked"
            r.loc[bad, col] = pd.NA
    if r["timestamp"].isna().all():
        r["timestamp"] = pd.to_numeric(r["video_s"]).map(lambda v: f"{int(v // 3600)}:{int(v % 3600 // 60):02d}:{int(v % 60):02d}")
    r["_k"] = r["stage"].map(stage_key)
    r = r.sort_values(["game_id", "_k"]).drop(columns="_k")
    ROUND_DIR.mkdir(parents=True, exist_ok=True)
    out = ROUND_DIR / f"{s}.csv"
    r.to_csv(out, index=False)
    print(f"{out}: {len(r)} rounds, {r['game_id'].nunique()} of {len(ids)} games (from {src.name})")


# ------------------------------------------------------------------ check
def check_manifest(f: Path, errs: list, warns: list):
    m = pd.read_csv(f, dtype=str)
    E = lambda msg: errs.append(f"{f.name}: {msg}")
    W = lambda msg: warns.append(f"{f.name}: {msg}")
    if list(m.columns) != MANIFEST_COLS:
        E(f"columns must be exactly {MANIFEST_COLS}, got {list(m.columns)}")
        return m
    if m["game_id"].duplicated().any():
        E(f"duplicate game_id {m.loc[m['game_id'].duplicated(), 'game_id'].tolist()}")
    p = _patches()
    for _, r in m.iterrows():
        g = r["game_id"]
        mm = GAME_ID.match(str(g))
        if not mm:
            E(f"{g}: game_id must look like <streamer>_<YYYY-MM-DD>_g<N>, all lowercase")
            continue
        if mm["s"] != f.stem:
            E(f"{g}: game_id prefix must equal the file name '{f.stem}'")
        if not re.match(r"^https://www\.youtube\.com/watch\?v=[\w-]{11}$", str(r["video_url"])):
            E(f"{g}: video_url must be https://www.youtube.com/watch?v=<11-char id>")
        try:
            a, b = int(r["start_s"]), int(r["end_s"])
            if not 15 * 60 <= b - a <= 75 * 60:
                W(f"{g}: game length {(b - a) / 60:.0f} min (normal is 20-50)")
        except (TypeError, ValueError):
            E(f"{g}: start_s/end_s must be whole seconds")
        if not re.match(r"^[^#]+#\w+$", str(r["streamer_riot_id"])):
            W(f"{g}: streamer_riot_id missing or not NAME#TAG (needed to match Riot data)")
        if str(r["patch"]) not in set(p["patch"]):
            E(f"{g}: patch '{r['patch']}' not in data/static/patches.csv")
        elif str(r["patch"]) != patch_on(mm["d"]):
            W(f"{g}: patch {r['patch']} but the date says {patch_on(mm['d'])}")
        if pd.notna(r["final_placement"]) and str(r["final_placement"]) not in list("12345678"):
            E(f"{g}: final_placement must be 1-8 or blank")
    for url, grp in m.dropna(subset=["start_s", "end_s"]).groupby("video_url"):
        t = grp.assign(a=grp["start_s"].astype(int), b=grp["end_s"].astype(int)).sort_values("a")
        if (t["a"].iloc[1:].values < t["b"].iloc[:-1].values).any():
            E(f"{url}: games overlap in time")
    return m


def check_rounds(f: Path, ids: set, errs: list, warns: list):
    r = pd.read_csv(f)
    E = lambda msg: errs.append(f"rounds/{f.name}: {msg}")
    W = lambda msg: warns.append(f"rounds/{f.name}: {msg}")
    if list(r.columns) != ROUND_COLS:
        E(f"columns must be exactly ROUND_COLS (use `vod_data.py export`), got {list(r.columns)}")
        return
    if (bad := sorted(set(r["game_id"]) - ids)):
        E(f"game_ids not in any manifest: {bad[:5]}")
    if (bad := r.loc[~r["stage"].astype(str).str.match(STAGE), "stage"].tolist()):
        E(f"bad stage values {bad[:5]} (must be like 3-2)")
    if r.duplicated(["game_id", "stage"]).any():
        E("duplicate (game_id, stage) rows")
    for col, lo, hi in [("gold", 0, 300), ("hp", 0, 100), ("level", 1, 10)]:
        v = pd.to_numeric(r[col], errors="coerce")
        if ((v < lo) | (v > hi)).any():
            E(f"{col} outside {lo}-{hi} in {int(((v < lo) | (v > hi)).sum())} rows")
    for g, grp in r.groupby("game_id"):
        grp = grp[grp["stage"].astype(str).str.match(STAGE)]
        grp = grp.iloc[grp["stage"].map(stage_key).argsort()]
        if len(grp) < 15:
            W(f"{g}: only {len(grp)} rounds (expect 20-35)")
        up = int((pd.to_numeric(grp["hp"], errors="coerce").dropna().diff() > 0).sum())
        if up:
            W(f"{g}: HP goes up {up}x (misreads; run `python -m tftnet vod review`)")
        if pd.to_numeric(grp["video_s"], errors="coerce").diff().lt(0).any():
            W(f"{g}: video time goes backwards between rounds")


def cmd_check(streamer: str | None = None):
    errs, warns, ids = [], [], set()
    files = [MAN_DIR / f"{_key(streamer)}.csv"] if streamer else sorted(MAN_DIR.glob("*.csv"))
    for f in sorted(MAN_DIR.glob("*.csv")):
        m = check_manifest(f, errs if f in files else [], warns if f in files else [])
        ids |= set(m.get("game_id", []))
    for f in files:
        rf = ROUND_DIR / f.name
        if rf.exists():
            check_rounds(rf, ids, errs, warns)
    for w in warns:
        print("WARN ", w)
    for e in errs:
        print("ERROR", e)
    print(f"{len(errs)} errors, {len(warns)} warnings in {len(files)} streamer file(s)")
    sys.exit(1 if errs else 0)


# ------------------------------------------------------------------ split
def cmd_split(out="out/vod_by_patch"):
    m = pd.concat([pd.read_csv(f, dtype=str) for f in sorted(MAN_DIR.glob("*.csv"))], ignore_index=True)
    rfiles = sorted(ROUND_DIR.glob("*.csv"))
    r = pd.concat([pd.read_csv(f) for f in rfiles], ignore_index=True) if rfiles else pd.DataFrame(columns=ROUND_COLS)
    m["streamer"] = m["game_id"].str.split("_").str[0]
    r = r.merge(m[["game_id", "patch", "streamer"]], on="game_id", how="left")
    for p, mp in m.groupby("patch"):
        d = Path(out) / str(p)
        d.mkdir(parents=True, exist_ok=True)
        mp.drop(columns="streamer").to_csv(d / "manifest.csv", index=False)
        r[r["patch"] == p].drop(columns=["patch"]).to_csv(d / "rounds.csv", index=False)
    have = set(r["game_id"])
    t = m.assign(extracted=m["game_id"].isin(have)).pivot_table(index="streamer", columns="patch", values="extracted",
                                                                aggfunc=lambda x: f"{int(x.sum())}/{len(x)}", fill_value="")
    print("games extracted / in manifest, by streamer x patch:")
    print(t.to_string())
    print(f"-> {out}/<patch>/manifest.csv, rounds.csv. Analyze each patch separately; never pool patches.")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in {"new", "use", "export", "check", "split"}:
        sys.exit(__doc__)
    if a[0] == "new":
        riot = a[a.index("--riot") + 1] if "--riot" in a else ""
        cmd_new(a[1], a[2], riot)
    elif a[0] == "use":
        cmd_use(a[1])
    elif a[0] == "export":
        cmd_export(a[1], a[a.index("--from") + 1] if "--from" in a else "")
    elif a[0] == "check":
        cmd_check(a[1] if len(a) > 1 else None)
    else:
        cmd_split()
