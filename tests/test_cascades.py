import numpy as np
import pandas as pd
import pytest

from tftnet.analysis import cascades

DAY = 86_400_000
T0 = 1_760_000_000_000  # an arbitrary UTC midnight-ish start, ms


def _ladder(days=40, matches_per_day=50, jump_day=20, patch_day=30, leader_day=15, seed=0):
    """Comp 'a' jumps from 10% to 25% pick rate on jump_day and places worse after; 'b' stays at 15%.
    A new patch starts on patch_day. Leader 'lead1' plays 'a' from leader_day on."""
    rng = np.random.default_rng(seed)
    rows = []
    start = pd.Timestamp(T0, unit="ms", tz="UTC").floor("D").value // 1_000_000
    for d in range(days):
        pa = 0.25 if d >= jump_day else 0.10
        for j in range(matches_per_day):
            t = start + d * DAY + int((j + 0.5) * DAY / matches_per_day)
            for k in range(8):
                comp = rng.choice(["a", "b", "c", "other"], p=[pa, 0.15, 0.3, 0.55 - pa])
                if comp == "a":
                    place = rng.integers(2, 9) if d >= jump_day else rng.integers(1, 8)
                else:
                    place = rng.integers(1, 9)
                puuid = f"p{rng.integers(0, 2000)}"
                if k == 0 and d >= leader_day and j == 0:
                    comp, puuid = "a", "lead1"
                rows.append({"match_id": f"m{d}_{j}", "game_datetime": t, "patch": "18.2" if d >= patch_day else "18.1",
                             "comp": comp, "placement": int(place), "puuid": puuid})
    return pd.DataFrame(rows), start


def _events(start, rows):
    df = pd.DataFrame([{"date": pd.Timestamp(start + d * DAY, unit="ms", tz="UTC").isoformat(), "comp": c,
                        "kind": k, "source": "test", "url": "", "note": ""} for d, c, k in rows])
    df["t0"] = pd.to_datetime(df["date"], utc=True)
    return df


def test_event_study_finds_planted_jump_and_flags_confounds():
    df, start = _ladder()
    ev = _events(start, [(20, "a", "tier_list"), (10, "b", "pro_vod"), (30, "b", "tier_list"),
                         (12, "nope", "pro_vod"), (1, "a", "pro_vod")])
    res = cascades.analyze(df, ev, window_days=3, min_games=200)
    es = res["events"].set_index(["comp", "date"])
    a = res["events"].iloc[0]
    assert a["status"] == "ok"
    assert a["lift"] == pytest.approx(0.15, abs=0.03)
    assert a["placebo_p"] < 0.05  # bigger than any ordinary day's move
    assert a["d_avg_placement"] > 0.5  # crowded comp places worse
    assert not a["patch_change_in_window"]

    b = res["events"].iloc[1]
    assert b["status"] == "ok" and abs(b["lift"]) < 0.03 and b["placebo_p"] > 0.05
    assert bool(res["events"].iloc[2]["patch_change_in_window"])
    assert "not in data" in res["events"].iloc[3]["status"]
    assert "past the data" in res["events"].iloc[4]["status"]

    s = res["summary"]
    assert (s["usable"], s["patch_confounded"], s["clean_events"]) == (3, 1, 2)
    assert len(es) == 5


def test_daily_rates_are_shares_of_all_player_games():
    df, _ = _ladder(days=5, matches_per_day=10)
    d = cascades.daily_rates(df)
    per_day = d.groupby("day")["pick_rate"].sum()
    other = df.assign(day=pd.to_datetime(df.game_datetime, unit="ms", utc=True).dt.floor("D")) \
        .groupby("day")["comp"].apply(lambda c: (c == "other").mean())
    assert np.allclose(per_day + other.loc[per_day.index], 1.0)


def test_leaders_adopt_before_the_ladder():
    df, _ = _ladder()
    ad = cascades.first_adoption(df, {"lead1"})
    row = ad.set_index("comp").loc["a"]
    assert row["lead_days"] >= 4  # leader from day 15, ladder half-peak around day 20


def test_load_events_reads_template_and_rows(tmp_path):
    p = tmp_path / "ev.csv"
    p.write_text("date,comp,kind,source,url,note\n2026-10-21,coven_ashe,tier_list,site,https://x,\n\n")
    ev = cascades.load_events(p)
    assert len(ev) == 1 and str(ev["t0"].iloc[0]) == "2026-10-21 00:00:00+00:00"
    (tmp_path / "empty.csv").write_text("date,comp,kind,source,url,note\n")
    assert cascades.load_events(tmp_path / "empty.csv").empty
    (tmp_path / "bad.csv").write_text("when,comp\n2026-10-21,x\n")
    with pytest.raises(ValueError):
        cascades.load_events(tmp_path / "bad.csv")


def test_empty_events_give_an_empty_summary():
    df, _ = _ladder(days=10, matches_per_day=10)
    empty = pd.DataFrame(columns=["date", "comp", "kind", "source", "url", "note", "t0"])
    res = cascades.analyze(df, empty)
    assert res["summary"]["usable"] == 0 and res["summary"]["clean_events"] == 0
