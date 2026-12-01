"""Build a catalog of Set 18 TFT stream VODs on YouTube: one row per video with date, patch, length,
game chapter marks and whether it is usable for the VOD pipeline (the streamer's own games, Set 18, ranked).

    python scripts/vod_catalog.py            -> data/vods/catalog.csv

Reads public YouTube pages only (no API key). Channels are listed below; add more as found."""
from __future__ import annotations

import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

CHANNELS = {  # handle -> (streamer, riot game name if known, region)
    "keanetftvods564": ("Keane", "enaek", "KR"),
    "dpeitft": ("dpei", "dpei", "NA"),
    "k3sojuvodstwitch": ("k3soju", "", "NA"),
    "WasianiversonVODs": ("Wasianiverson", "", "NA"),
    "BoxBoxVoD": ("BoxBox", "", "NA"),
    "schnekec": ("schnekec", "", "EUW/NA"),
    "setsybetsy-db9th": ("Setsuko", "", "NA"),
    "robinsongz": ("robinsongz", "", "NA"),
    "CammyTFT": ("Cammy", "", "EUW/NA"),
    "dishsoap-vods-fan-account": ("Dishsoap", "", "NA"),
    "FrodanVODs": ("Frodan", "", "NA"),
}
SET18_START, SET18_END = "2026-08-26", "2026-11-17"   # 18.7 went live Nov 17; PBE 19 starts Nov 18
NOT_OWN_POV = r"watch ?party|co-?stream|casting|reviewing|viewer games|react"
EVENT = r"tactician'?s crown|worlds|regional|tpc|cup|invitational|tournament|trials|bash|superbrawl|scrims|finals|major"
OTHER_GAME = r"deadlock|fire emblem|valo|smp|where winds meet|arkheron|nexus night"
H = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"}
client = requests.Session()
client.headers.update(H)
client.cookies.update({"CONSENT": "YES+1", "SOCS": "CAI"})


def _json(html: str, var: str):
    m = re.search(rf"var {var} = (\{{.*?\}});(?:var|</script>)", html, re.S)
    return json.loads(m.group(1)) if m else None


def _walk(o, key, out):
    if isinstance(o, dict):
        if key in o:
            out.append(o[key])
        for v in o.values():
            _walk(v, key, out)
    elif isinstance(o, list):
        for v in o:
            _walk(v, key, out)
    return out


def _secs(t: str) -> int:
    s = 0
    for p in t.split(":"):
        s = s * 60 + int(p)
    return s


def list_channel(handle: str) -> list[dict]:
    out = []
    for tab in ("videos", "streams"):
        d = _json(client.get(f"https://www.youtube.com/@{handle}/{tab}").text, "ytInitialData")
        for v in _walk(d, "lockupViewModel", []):
            badge = (_walk(v, "thumbnailBadgeViewModel", []) or [{}])[0].get("text", "")
            if not re.fullmatch(r"\d+(:\d\d)+", badge or "") or _secs(badge) < 7200:
                continue
            out.append({"handle": handle, "video_id": v.get("contentId"), "length_s": _secs(badge),
                        "title": v.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title", {}).get("content", "")})
    return out


def details(row: dict) -> dict:
    p = _json(client.get(f"https://www.youtube.com/watch?v={row['video_id']}").text, "ytInitialPlayerResponse") or {}
    mf = p.get("microformat", {}).get("playerMicroformatRenderer", {})
    desc = p.get("videoDetails", {}).get("shortDescription", "")
    row["published"] = (mf.get("liveBroadcastDetails", {}).get("startTimestamp") or mf.get("publishDate") or "")[:10]
    marks = []
    for line in desc.splitlines():
        m = re.match(r"^\s*(\d{1,2}:\d\d(?::\d\d)?)\s*[-–]?\s*(.*)$", line)
        if m and re.fullmatch(r"g?\d+|.*\bgame\s*\d+.*", m.group(2).strip(), re.I):
            marks.append(_secs(m.group(1)))
    row["game_marks_s"] = ";".join(map(str, marks))
    row["n_game_marks"] = len(marks)
    row["_text"] = row["title"] + " " + desc[:600]
    return row


def stream_date(r) -> str:
    """Date the stream happened: from the title when it carries one (uploads lag by up to days)."""
    t = r["_text"]
    for pat, order in [(r"\[(\d\d)/(\d\d)/(2026)\]", "mdy"), (r"\b(\d{1,2})/(\d{1,2})/(2026)\b", "mdy"),
                       (r"VOD - (\d\d) (\d\d) (2026)", "dmy")]:
        m = re.search(pat, t)
        if m:
            a, b, y = m.groups()
            mo, d = (a, b) if order == "mdy" else (b, a)
            if not 8 <= int(mo) <= 12:   # EU streamers write dd/mm
                mo, d = d, mo
            if 8 <= int(mo) <= 12 and 1 <= int(d) <= 31:
                return f"{y}-{int(mo):02d}-{int(d):02d}"
    m = re.search(r"(\d{1,2})(?:st|nd|rd|th) (August|September|October|November) (2026)", t)
    if m:
        mo = ["August", "September", "October", "November"].index(m.group(2)) + 8
        return f"2026-{mo:02d}-{int(m.group(1)):02d}"
    m = re.search(r"(August|September|October|November) (\d{1,2})(?:st|nd|rd|th)?,? (2026)", t)
    if m:
        mo = ["August", "September", "October", "November"].index(m.group(1)) + 8
        return f"2026-{mo:02d}-{int(m.group(2)):02d}"
    return r["published"]


def main(out="data/vods/catalog.csv"):
    with ThreadPoolExecutor(6) as ex:
        rows = [r for rs in ex.map(list_channel, CHANNELS) for r in rs]
        rows = list({r["video_id"]: r for r in rows}.values())
        rows = list(ex.map(details, rows))
    df = pd.DataFrame(rows)
    df["streamer"], df["riot_name"], df["region"] = zip(*df["handle"].map(CHANNELS))
    df["stream_date"] = df.apply(stream_date, axis=1)
    patches = pd.read_csv("data/static/patches.csv", dtype={"patch": str})
    starts = pd.to_datetime(patches["start_utc"]).dt.strftime("%Y-%m-%d").tolist()
    df["patch"] = df["stream_date"].map(lambda d: next((p for p, s in zip(patches["patch"][::-1], starts[::-1]) if d >= s), ""))
    tl = df["_text"].str.lower()
    title = df["title"].str.lower()
    df["set18"] = (df["stream_date"].between(SET18_START, SET18_END)
                   & ~title.str.contains(r"set 19|pbe|19\.1|set 17")).map({True: "yes", False: "no"})
    df["own_pov"] = (~title.str.contains(NOT_OWN_POV)).map({True: "yes", False: "no"})
    df["kind"] = title.str.contains(EVENT).map({True: "event", False: "ranked"})
    df["other_games"] = title.str.contains(OTHER_GAME).map({True: "yes", False: ""})
    df["est_games"] = df.apply(lambda r: r["n_game_marks"] or round(r["length_s"] / 2400), axis=1)
    df["usable"] = ((df["set18"] == "yes") & (df["own_pov"] == "yes") & (df["handle"] != "FrodanVODs")).map({True: "yes", False: "no"})
    df["url"] = "https://www.youtube.com/watch?v=" + df["video_id"]
    cols = ["usable", "streamer", "riot_name", "region", "stream_date", "patch", "kind", "other_games", "length_s",
            "n_game_marks", "est_games", "title", "url", "video_id", "game_marks_s", "handle", "published"]
    df = df[cols].sort_values(["usable", "streamer", "stream_date"], ascending=[False, True, True])
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)
    u = df[df["usable"] == "yes"]
    print(f"{len(df)} videos, {len(u)} usable, ~{int(u['est_games'].sum())} games")
    print(u.groupby("streamer").agg(videos=("url", "size"), games=("est_games", "sum"), chapters=("n_game_marks", lambda x: int((x > 0).sum())),
                                    first=("stream_date", "min"), last=("stream_date", "max"),
                                    patches=("patch", lambda x: ",".join(sorted(set(x))))).to_string())


if __name__ == "__main__":
    main(*sys.argv[1:])
