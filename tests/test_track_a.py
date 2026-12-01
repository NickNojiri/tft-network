import pandas as pd
import pytest

from tftnet.analysis import congestion, equilibrium, pagerank
from tftnet.demo.synthetic import make_matches
from tftnet.label import label_players
from tftnet.parse import build_players, split_train_test
from tftnet.stats import fe_slope


def test_pipeline_recovers_planted_effects(settings):
    make_matches(settings.matches_dir, n_matches=450, seed=3)
    df = build_players(settings)
    assert df["match_id"].nunique() == 450
    lab = label_players(df)
    assert (lab["comp"] != "other").mean() > 0.9

    h2 = congestion.analyze(lab, n_boot=20, n_perm=20)
    assert h2["slope_per_extra_player"]["ci_low"] > 0  # congestion was planted

    train, test = split_train_test(lab)
    h1 = pagerank.evaluate(train, test, n_boot=20)
    assert h1["spearman_vs_test"]["pagerank"]["estimate"] > 0.5

    assert set(h1["by_patch"]["patch"]) == set(lab["patch"])  # one ranking per patch
    assert set(h2["by_patch"]["patch"]) == set(lab["patch"])

    h3 = equilibrium.analyze(lab, min_games=40)
    assert h3["dynamics"]["n_pairs"] > 0
    assert set(h3["static"]["by_patch"]) == set(h3["table"]["patch"])


def _lobbies(spec):
    """spec: list of (match_id, patch, [(comp, placement), ...]) -> labeled player rows."""
    rows = [{"match_id": m, "patch": p, "comp": c, "placement": pl} for m, p, players in spec for c, pl in players]
    df = pd.DataFrame(rows)
    df["n_same_comp_in_lobby"] = df.groupby(["match_id", "comp"])["comp"].transform("size")
    return df


def test_h2_compares_each_comp_to_its_own_patch():
    # Comp X is strong and never contested in patch 1, weak in patch 2 whether contested or not.
    # Contest has no effect within either patch, so the slope must be ~0. Pooling X across patches
    # (comp + patch effects) would credit the contested games with X's patch-2 weakness.
    others = list("ABCDEFG")
    spec = []
    for i in range(20):
        rest = [p for p in range(1, 9) if p != 2]
        spec.append((f"p1-{i}", "18.1", [("X", 2)] + [(others[(i + j) % 7], pl) for j, pl in enumerate(rest)]))
    for i in range(20):
        xs = [6, 7] if i % 2 == 0 else [6 + (i // 2) % 2]
        rest = [p for p in range(1, 9) if p not in xs]
        spec.append((f"p2-{i}", "18.2", [("X", p) for p in xs] + [(others[(i + j) % 7], pl) for j, pl in enumerate(rest)]))
    df = _lobbies(spec)

    d = df.assign(k=df["n_same_comp_in_lobby"].clip(upper=3))
    assert fe_slope(d, "placement", "k", ["comp", "patch"]) > 0.5  # the old, pooled version is fooled

    res = congestion.analyze(df, n_boot=20, n_perm=20)
    assert abs(res["slope_per_extra_player"]["estimate"]) < 1e-6
    bp = res["by_patch"].set_index("patch")
    assert bp.loc["18.1", "contested_n"] == 0 and bp.loc["18.2", "contested_n"] == 20
    assert bp.loc["18.2", "contested_avg"] == 6.5 and bp.loc["18.2", "slope"] == pytest.approx(0, abs=1e-9)


def test_h1_fits_rankings_within_each_patch():
    # Strength order flips between patches: A > B > C > D in 18.1, D > C > B > A in 18.2.
    # Pooled over both patches every comp averages 4.5; within each patch the ranking is perfect.
    def lobby(m, patch):
        order = "ABCD" if patch == "18.1" else "DCBA"
        return (m, patch, [(c, 2 * i + 1) for i, c in enumerate(order)] + [(c, 2 * i + 2) for i, c in enumerate(order)])

    train = _lobbies([lobby(f"{p}-{i}", p) for p in ("18.1", "18.2") for i in range(30)])
    test = _lobbies([lobby(f"{p}-t{i}", p) for p in ("18.1", "18.2") for i in range(10)])
    res = pagerank.evaluate(train, test, n_boot=20)
    assert res["spearman_vs_test"]["pagerank"]["estimate"] > 0.99
    assert res["spearman_vs_test"]["train_avg_placement_neg"]["estimate"] > 0.99
    bp = res["by_patch"].set_index("patch")
    assert list(bp.index) == ["18.1", "18.2"] and (bp["pagerank"] > 0.99).all() and (bp["comps_compared"] == 4).all()
    top = res["rankings"].groupby("patch")["pagerank"].idxmax()
    assert top["18.1"] == "A" and top["18.2"] == "D"


def test_contention_runs(settings):
    make_matches(settings.matches_dir, n_matches=30, seed=4)
    lab = congestion.add_contention(label_players(build_players(settings)))
    assert lab["contention"].notna().all()
