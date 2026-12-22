"""How often a parlay of the day's best picks lands, by payout (reports/parlay_target_check.md).

Each day's parlay takes the top n best-5 picks of the locked v3 engine (P >= 53% at the consensus opener) and moves
each leg's line until the combined price just reaches a target: 2x, 2.5x, 3x or 5x. Lines are taken around the
consensus opener ("opener") or the consensus close ("close", the worst number a later bettor could get). Prices are
the market's own probability at that line less a 4.5% margin (as in backtest/odds_cards.py); results are real finals.
"no edge" is the chance the market gave the same parlay. Legs are ranked by P at the opener; the last block ranks
them by P at the closing number instead.

usage: python scripts/parlay_target_check.py
"""
from __future__ import annotations

import sys
import warnings
from functools import reduce
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd
from scipy.stats import norm

from backtest.analysis import df_to_md
from backtest.wf2 import Z95, main_line_probs
from config_loader import ROOT
from diagnose_bets import load
from volume_study import DEV, TEST, top_n

STEPS = np.arange(-5, 15, 1.0)     # points moved in our favour from the reference number
MARGIN = 0.045
EDGE = 1.5 / 16.5                  # assumed edge per leg (points / sd), only used to split the points between legs
SPAN = 1.12                        # a parlay may pay at most 12% more than its target


def ladder(B: pd.DataFrame, cals: dict, calm: dict, where: str):
    """Market probability and result of every line, and the engine's probability at the reference number."""
    side = B.best_side.values.astype(float)
    ref = (B.line if where == "opener" else B.line_close).values.astype(float)
    base = np.where(side == 1, np.ceil(ref + 0.5) - 0.5, np.floor(ref - 0.5) + 0.5)
    thr = base[:, None] - side[:, None] * STEPS[None]
    pm, p_ref = np.full(thr.shape, np.nan), np.full(len(B), np.nan)
    eff = np.where(ref == np.floor(ref), ref + 0.5 * side, ref)
    for season, idx in B.groupby("season").groups.items():
        i = np.asarray(idx)
        sm = np.repeat((side[i] * B.mu_mkt.values[i] / B.sd_mkt.values[i])[:, None], len(STEPS), 1)
        sb = side[i][:, None] * (ref[i][:, None] - thr[i]) / B.sd_mkt.values[i][:, None]
        pm[i] = np.asarray(calm[season].prob(sm.ravel(), sb.ravel())).reshape(sm.shape)
        p_ref[i] = cals[season].prob(side[i] * B.mu.values[i] / B.sd.values[i],
                                     side[i] * (B.line.values[i] - eff[i]) / B.sd.values[i], z=Z95, side=side[i])[0]
    out = B.outcome.values[:, None]
    return pm, np.where(side[:, None] == 1, out > thr, out < thr), p_ref


def parlays(B: pd.DataFrame, pm, win, rank, n: int, target: float) -> pd.DataFrame:
    odds, q = (1 - MARGIN) / pm, norm.cdf(norm.ppf(pm) + EDGE)
    rows = []
    for (era, day), idx in B.groupby(["era", "day"]).groups.items():
        i = np.asarray(idx)
        if len(i) < n:
            continue
        i = i[np.argsort(-rank[i], kind="stable")][:n]
        od, joint, mkt = (reduce(np.multiply.outer, [a[j] for j in i]) for a in (odds, q, pm))
        ok = (od >= target) & (od <= target * SPAN)
        if not ok.any():
            continue
        k = np.unravel_index(np.argmax(np.where(ok, joint, -1)), od.shape)
        won = all(win[j, x] for j, x in zip(i, k))
        rows.append({"era": era, "odds": od[k], "won": won, "mkt": mkt[k], "ret": od[k] * won - 1})
    return pd.DataFrame(rows)


def main():
    P, cals, calm = load()
    M = main_line_probs(P, cals)
    M = M[M.eligible & M.season.isin(DEV + TEST)].copy()
    M["day"] = M.date.dt.strftime("%Y-%m-%d")
    B = top_n(M, 5, 0.53)
    B = B[B.line_close.notna() & ((B.line_close - B.line).abs() <= 15)].reset_index(drop=True)
    B["era"] = np.where(B.season.isin(TEST), "2021-26", "2011-21")
    rows = []
    for where, ranked in (("close", "opener"), ("opener", "opener"), ("close", "close")):
        pm, win, p_ref = ladder(B, cals, calm, where)
        rank = B.p_best.values if ranked == "opener" else p_ref
        for target, n in ((2.0, 2), (2.5, 2), (3.0, 3), (5.0, 2), (5.0, 3), (5.0, 4)):
            if ranked == "close" and target != 5.0:
                continue
            D = parlays(B, pm, win, rank, n, target)
            for era, X in D.groupby("era", sort=False):
                rows.append({"bet at": where, "legs ranked at": ranked, "pays": target, "legs": n, "era": era,
                             "days": len(X), "landed": round(X.won.mean(), 3), "no edge": round(X.mkt.mean(), 3),
                             "break-even": round((1 / X.odds).mean(), 3), "ROI": round(X.ret.mean(), 3),
                             "std error of landed": round(float(np.sqrt(X.won.mean() * (1 - X.won.mean()) / len(X))), 3)})
    T = pd.DataFrame(rows).sort_values(["legs ranked at", "bet at", "pays", "legs", "era"],
                                       ascending=[False, True, True, True, False])
    T["pays"] = T.pays.map("{:.1f}x".format)
    lines = [ln.strip() for ln in __doc__.split("usage:")[0].strip().splitlines()]
    (ROOT / "reports" / "parlay_target_check.md").write_text(
        "# Parlays of the day's best picks: payout against hit rate\n\n" + " ".join(lines[2:]) + "\n\n" + df_to_md(T) + "\n")
    print(T.to_string(index=False))


if __name__ == "__main__":
    main()
