import pandas as pd

from tftnet.parse import patch_of
from tftnet.riot.client import RateLimiter
from tftnet.static import cost_lookup, is_lux, norm, unit_cost, allowed_names


def test_norm_handles_riot_ids_and_names():
    assert norm("TFT18_Ahri") == norm("Ahri") == "ahri"
    assert norm("TFT18_KhaZix") == norm("Kha'Zix")
    assert norm("DA_InfinityEdge") == norm("Infinity Edge")
    assert norm("TFT18_Eldritch") == "blackthorn"


def test_norm_handles_real_set18_ids():
    # Formats seen in real Set 18 matches on 2026-11-18 (docs/findings.md Q3, Q7)
    assert norm("DA_Sentinel18") == norm("DA_18_Sentinel") == "sentinel"
    assert norm("DA_Nidalee18_AP") == "nidalee" and norm("DA_18_Akali_AD") == "akali"
    assert norm("DA_18_MasterYi_AD") == "masteryi" and norm("DA_KogMaw18_AD") == "kogmaw"
    assert norm("DA_18_GnarSmall") == "gnar" and norm("DA_CrimsonRaptor18") == "mamabeak"
    assert norm("DA_Lux18_Base") == "lux" and is_lux("DA_Lux18_Base")
    assert norm("DA_Juggernaut18") == "juggernaut" and norm("DA_Emerald18") == "emeraldaspect"
    assert norm("DA_18_Sentry") == "pebbles" and norm("DA_18_ElderDragon") == "theelderdragon"
    assert norm("Version18b") == "version18b"  # '18' only stripped before '_' or the end
    known = cost_lookup()
    for raw in ("DA_Sentinel18", "DA_Fiddlesticks18", "DA_Vi18", "DA_Krug18", "DA_Gromp18_AP", "DA_Cinderling18"):
        assert norm(raw) in known, raw


def test_patch_from_date_when_version_is_unreadable():
    v = "TFT Unreal Version ?.?.?.?"  # what every real Set 18 match says (docs/findings.md Q5)

    def ms(s):
        return int(pd.Timestamp(s).value // 1_000_000)

    assert patch_of(v, ms("2026-10-27T20:32:12Z")) == "18.5"
    assert patch_of(v, ms("2026-11-04T07:59:00Z")) == "18.5"  # 18.6 starts 00:00 PST Nov 4
    assert patch_of(v, ms("2026-11-05T20:43:39Z")) == "18.6"
    assert patch_of(v, ms("2026-11-18T12:00:00Z")) == "18.7"
    assert patch_of(v, ms("2026-08-01T00:00:00Z")) == "unknown"  # before Set 18
    assert patch_of(v) == "unknown"
    assert patch_of("Linux Version 16.20.123.4567 [PUBLIC]", ms("2026-11-05T00:00:00Z")) == "16.20"


def test_seed_players_reads_lower_tiers(tmp_path):
    import json

    from tftnet.config import Settings
    from tftnet.riot import collect

    class Fake:
        def league(self, tier):
            return {"entries": [{"puuid": f"{tier}-1", "leaguePoints": 10}]}

        def league_entries(self, tier, div, page):
            return [{"puuid": f"{tier}-{div}-{page}"}] if page == 1 else []

    s = Settings(data_dir=tmp_path)
    s.ensure_dirs()
    rows = json.loads(collect.seed_players(Fake(), s, tiers=("master", "gold"), divisions=("I", "II"), pages=2).read_text())
    assert [r["tier"] for r in rows] == ["MASTER", "GOLD I", "GOLD II"]


def test_match_tiers_votes_by_seed_rank(tmp_path):
    import json

    from tftnet.config import Settings
    from tftnet.parse import match_tiers

    s = Settings(data_dir=tmp_path)
    s.ensure_dirs()
    seed = [{"puuid": "a" * 50, "tier": "GOLD II"}, {"puuid": "b" * 50, "tier": "GOLD II"},
            {"puuid": "c" * 50, "tier": "SILVER II"}]
    (s.raw_dir / "seed_latest.json").write_text(json.dumps(seed))
    ids = s.raw_dir / "match_ids"
    ids.mkdir()
    for who, ms in (("a", ["m1", "m2"]), ("b", ["m1"]), ("c", ["m1", "m3"])):
        (ids / f"{who * 40}.json").write_text(json.dumps(ms))
    assert match_tiers(s) == {"m1": "GOLD II", "m2": "GOLD II", "m3": "SILVER II"}


def test_costs_and_lux():
    assert unit_cost("TFT18_Ahri") == 4
    assert unit_cost("TFT18_Lux_Blossom") == 5 and is_lux("TFT18_Lux_Blossom")
    assert unit_cost("TFT18_Unknown", rarity=2) == 3


def test_allowed_names_nonempty():
    n = allowed_names()
    assert len(n["champions"]) == 65 and len(n["augments"]) == 245


def test_rate_limiter_respects_windows():
    t = [0.0]
    sleeps = []
    lim = RateLimiter([(3, 1.0), (5, 10.0)], clock=lambda: t[0], sleep=lambda d: (sleeps.append(d), t.__setitem__(0, t[0] + d)))
    for _ in range(6):
        lim.wait()
    # 3 calls at t=0, then the 1 s window forces a wait; the 6th call must wait for the 10 s window.
    assert len(sleeps) == 2
    assert 1.0 <= sum(sleeps[:1]) < 1.1 and t[0] >= 10.0
