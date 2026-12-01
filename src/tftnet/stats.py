"""Statistics helpers. Resampling is always by MATCH, because the 8 rows in a lobby are dependent."""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd
from scipy import stats as sps


def bootstrap_by_match(df: pd.DataFrame, fn: Callable[[pd.DataFrame], float], n_boot: int = 500,
                       seed: int = 0, match_col: str = "match_id") -> dict:
    rng = np.random.default_rng(seed)
    df = df.reset_index(drop=True)
    positions = list(df.groupby(match_col).indices.values())
    point = fn(df)
    vals = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(positions), size=len(positions))
        # Rename match ids per draw so a match drawn twice counts as two lobbies.
        idx = np.concatenate([positions[i] for i in pick])
        lobby = np.repeat(np.arange(len(pick)), [len(positions[i]) for i in pick])
        sample = df.iloc[idx].reset_index(drop=True)
        sample[match_col] = lobby
        try:
            vals.append(fn(sample))
        except Exception:  # degenerate resample
            continue
    vals = np.array([v for v in vals if np.isfinite(v)])
    lo, hi = (np.percentile(vals, [2.5, 97.5]) if len(vals) else (np.nan, np.nan))
    return {"estimate": float(point), "ci_low": float(lo), "ci_high": float(hi), "n_boot": int(len(vals))}


def mean_ci_by_match(df: pd.DataFrame, col: str, n_boot: int = 300, seed: int = 0) -> dict:
    return bootstrap_by_match(df, lambda d: d[col].mean(), n_boot=n_boot, seed=seed)


def spearman(x, y) -> float:
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3 or np.ptp(x[ok]) == 0 or np.ptp(y[ok]) == 0:  # undefined for a constant input
        return float("nan")
    return float(sps.spearmanr(x[ok], y[ok]).statistic)


def ols(y: np.ndarray, X: np.ndarray) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return beta


def fe_slope(df: pd.DataFrame, y: str, x: str, fe: list[str], tol: float = 1e-10, max_iter: int = 500) -> float:
    """Slope of y on x with fixed effects for each column in fe. Same answer as OLS with a dummy per
    group, computed by demeaning within groups (alternating between fe columns until it settles), so it
    stays fast with hundreds of thousands of rows and thousands of groups."""
    d = df[[y, x] + fe].dropna()
    if not len(d):
        return float("nan")
    yv, xv = d[y].to_numpy(float), d[x].to_numpy(float)
    codes = [pd.factorize(d[c])[0] for c in fe]
    counts = [np.bincount(c) for c in codes]

    def demean(v):
        v = v - v.mean()
        for _ in range(max_iter if len(codes) > 1 else 1):
            prev = v
            for c, n in zip(codes, counts):
                v = v - (np.bincount(c, weights=v, minlength=len(n)) / n)[c]
            if len(codes) == 1 or np.max(np.abs(v - prev)) < tol:
                break
        return v

    yd, xd = demean(yv), demean(xv)
    denom = float(xd @ xd)
    return float(xd @ yd / denom) if denom > 1e-12 else float("nan")
