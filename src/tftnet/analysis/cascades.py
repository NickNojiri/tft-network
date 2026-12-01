"""Cascades: does a comp's ladder pick rate jump after a pro VOD or a tier-list update?

This is the hypothesis that makes the project about a social network: strategies spreading from a few
visible players (pros, streamers, tier-list sites) to the ladder, as in an information cascade
(Easley & Kleinberg ch. 16).

Inputs
- Labeled player rows (players_labeled.parquet): match_id, game_datetime (ms, UTC), patch, comp,
  placement, puuid.
- Trigger events, filled in by hand (data/cascade_events.csv), one row per event:
  date     ISO date or datetime, UTC. A date with no time starts at 00:00 UTC.
  comp     the comp label as `label` writes it, "<primary trait>_<carry>", e.g. "coven_ashe".
  kind     pro_vod | tier_list | other
  source   who published it (channel, site)
  url      link, so a teammate can check the date
  note     optional

Event study
- Pick rate of the comp in the `window_days` before the event vs the same span after it (pooled
  player-games), and its average placement in both spans.
- Placebo test: the same comp's lift at every other midnight in the data whose windows don't overlap
  any of its events' windows. p = share of placebo lifts >= the observed lift, so an
  event only counts if the jump is bigger than how much that comp moves on an ordinary day.
- Patch confound: a patch change within `window_days` of the event is flagged. A balance patch moves
  pick rates by itself, so flagged events are reported apart and left out of the sign test.
- Cost of herding: a comp that gets crowded should place worse afterwards (see H2), so the change in
  average placement is reported next to the lift.

Leaders (optional): for a set of leader puuids, the first time any leader played each comp, against the
first day the rest of the ladder reached half its peak pick rate for it. lead_days > 0 means the
leaders were earlier. Leaders' own games are left out of the ladder curve.
"""
from __future__ import annotations

import logging
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

EVENT_COLUMNS = ["date", "comp", "kind", "source", "url", "note"]
EVENT_KINDS = {"pro_vod", "tier_list", "other"}


def load_events(path: str | Path) -> pd.DataFrame:
    ev = pd.read_csv(path, dtype=str).fillna("")
    missing = {"date", "comp"} - set(ev.columns)
    if missing:
        raise ValueError(f"{path}: missing column(s) {sorted(missing)}; expected {EVENT_COLUMNS}")
    for c in EVENT_COLUMNS:
        if c not in ev.columns:
            ev[c] = ""
    ev = ev[ev["date"].str.strip() != ""].copy()
    ev["t0"] = pd.to_datetime(ev["date"], utc=True)
    bad = set(ev["kind"]) - EVENT_KINDS - {""}
    if bad:
        log.warning("unknown event kind(s) %s; expected %s", sorted(bad), sorted(EVENT_KINDS))
    return ev.reset_index(drop=True)


def _times(df: pd.DataFrame) -> pd.Series:
    return pd.to_datetime(df["game_datetime"], unit="ms", utc=True)


def daily_rates(df: pd.DataFrame) -> pd.DataFrame:
    """Per UTC day and comp: player-games, pick rate (share of all player-games that day), avg placement."""
    d = df.assign(day=_times(df).dt.floor("D"))
    total = d.groupby("day").size().rename("total")
    g = (d[d["comp"] != "other"].groupby(["day", "comp"])
         .agg(n=("placement", "size"), avg_placement=("placement", "mean")).reset_index())
    g = g.merge(total, on="day")
    g["pick_rate"] = g["n"] / g["total"]
    return g


def patch_starts(df: pd.DataFrame) -> pd.Series:
    """First game time seen for each patch, in time order (the first patch's start is not a change)."""
    t = _times(df)
    return t.groupby(df["patch"]).min().sort_values()


class _Series:
    """Sorted game times with per-row comp and placement, for fast window counts."""

    def __init__(self, df: pd.DataFrame):
        order = np.argsort(df["game_datetime"].to_numpy())
        self.t = df["game_datetime"].to_numpy()[order].astype("int64")  # ms
        self.comp = df["comp"].to_numpy()[order]
        self.place = df["placement"].to_numpy()[order].astype(float)

    def window(self, comp: str, t0_ms: int, w_ms: int) -> dict | None:
        a, b, c = np.searchsorted(self.t, [t0_ms - w_ms, t0_ms, t0_ms + w_ms])
        n_pre, n_post = b - a, c - b
        if n_pre == 0 or n_post == 0:
            return None
        pre, post = self.comp[a:b] == comp, self.comp[b:c] == comp
        return {"n_pre": int(n_pre), "n_post": int(n_post),
                "comp_pre": int(pre.sum()), "comp_post": int(post.sum()),
                "rate_pre": pre.mean(), "rate_post": post.mean(),
                "place_pre": self.place[a:b][pre].mean() if pre.any() else np.nan,
                "place_post": self.place[b:c][post].mean() if post.any() else np.nan}


def _ms(ts: pd.Timestamp) -> int:
    return int(ts.value // 1_000_000)


def _sign_test_p(k: int, n: int) -> float:
    """One-sided binomial p for k or more positive lifts out of n, if positive and negative were equally likely."""
    return float(sum(comb(n, i) for i in range(k, n + 1)) / 2 ** n) if n else float("nan")


def event_study(df: pd.DataFrame, events: pd.DataFrame, window_days: float = 3.0,
                min_games: int = 200, min_placebos: int = 5) -> pd.DataFrame:
    s = _Series(df)
    w = int(window_days * 86_400_000)
    t_min, t_max = int(s.t[0]), int(s.t[-1])
    changes = [_ms(t) for t in patch_starts(df).iloc[1:]]
    midnights = pd.date_range(pd.Timestamp(t_min, unit="ms", tz="UTC").ceil("D"),
                              pd.Timestamp(t_max, unit="ms", tz="UTC").floor("D"), freq="D")
    known = set(df["comp"].unique())
    rows = []
    for _, e in events.iterrows():
        t0 = _ms(e["t0"])
        row = {"date": e["date"], "comp": e["comp"], "kind": e["kind"], "source": e["source"], "url": e["url"]}
        if e["comp"] not in known:
            rows.append({**row, "status": "comp not in data (check the label spelling)"}); continue
        if t0 - w < t_min or t0 + w > t_max:
            rows.append({**row, "status": "window runs past the data"}); continue
        st = s.window(e["comp"], t0, w)
        if st is None or min(st["n_pre"], st["n_post"]) < min_games:
            rows.append({**row, "status": f"fewer than {min_games} player-games in a window"}); continue
        lift = st["rate_post"] - st["rate_pre"]
        own = [_ms(x) for x in events.loc[events["comp"] == e["comp"], "t0"]]
        placebo = []
        for m in midnights:
            tm = _ms(m)
            # placebo windows must not overlap any of this comp's event windows
            if tm - w < t_min or tm + w > t_max or any(abs(tm - o) < 2 * w for o in own):
                continue
            p = s.window(e["comp"], tm, w)
            if p is not None and min(p["n_pre"], p["n_post"]) >= min_games:
                placebo.append(p["rate_post"] - p["rate_pre"])
        placebo = np.array(placebo)
        rows.append({**row, "status": "ok", **st, "lift": lift,
                     "lift_ratio": st["rate_post"] / st["rate_pre"] if st["rate_pre"] > 0 else np.inf,
                     "d_avg_placement": st["place_post"] - st["place_pre"],
                     "n_placebo": len(placebo),
                     "placebo_p": float((placebo >= lift).mean()) if len(placebo) >= min_placebos else np.nan,
                     "patch_change_in_window": any(abs(c - t0) < w for c in changes)})
    return pd.DataFrame(rows)


def first_adoption(df: pd.DataFrame, leaders: set[str], share_of_peak: float = 0.5,
                   smooth_days: int = 3) -> pd.DataFrame:
    """Per comp: first game by any leader vs the day the rest of the ladder reached `share_of_peak` of its peak."""
    lead = df[df["puuid"].isin(leaders) & (df["comp"] != "other")]
    if lead.empty:
        return pd.DataFrame(columns=["comp", "leader_first", "ladder_day", "lead_days"])
    first = _times(lead).groupby(lead["comp"]).min()
    rates = daily_rates(df[~df["puuid"].isin(leaders)])
    rows = []
    for comp, rc in rates.groupby("comp"):
        if comp not in first.index:
            continue
        r = rc.set_index("day")["pick_rate"].sort_index().rolling(smooth_days, min_periods=1).mean()
        ladder_day = r.index[(r >= share_of_peak * r.max()).to_numpy().argmax()]
        rows.append({"comp": comp, "leader_first": first[comp], "ladder_day": ladder_day,
                     "lead_days": (ladder_day - first[comp].floor("D")).days})
    return pd.DataFrame(rows).sort_values("lead_days", ascending=False).reset_index(drop=True)


def analyze(df: pd.DataFrame, events: pd.DataFrame, window_days: float = 3.0, min_games: int = 200,
            leaders: set[str] | None = None) -> dict:
    es = event_study(df, events, window_days=window_days, min_games=min_games)
    ok = es[es.get("status", pd.Series(dtype=str)) == "ok"] if not es.empty else es
    clean = ok[~ok["patch_change_in_window"].astype(bool)] if not ok.empty else ok
    k, n = int((clean["lift"] > 0).sum()) if not clean.empty else 0, len(clean)
    summary = {
        "events": len(events), "usable": len(ok), "patch_confounded": len(ok) - n,
        "clean_events": n, "clean_with_positive_lift": k, "sign_test_p": _sign_test_p(k, n),
        "median_lift_clean": float(clean["lift"].median()) if n else float("nan"),
        "share_clean_placebo_p_below_0_05": float((clean["placebo_p"] < 0.05).mean()) if n else float("nan"),
        "median_d_avg_placement_clean": float(clean["d_avg_placement"].median()) if n else float("nan"),
        "window_days": window_days,
    }
    out = {"summary": summary, "events": es, "daily": daily_rates(df)}
    if leaders:
        out["adoption"] = first_adoption(df, leaders)
    return out
