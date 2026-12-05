"""Line moves and the best-5 picks (reports/line_move_check.md).

Every best-5-a-day pick of the locked v3 engine (P >= 53% at the consensus opener), 2011-26, split by
how the consensus line moved from open to close: toward our side (an Over's total went up, an Under's
went down), against it, or not at all. Each pick is graded at the opener and at the close, both at
-110, so the close is the worst number a later bettor could get after a move toward us. "P at close" is
the engine's own probability at the closing number (its distribution around the opener; the move is not
treated as information). The rows "under 53% at the close" are the picks a re-check at the moved
number would drop, which the daily picks now keep on the list (CLAUDE.md, scripts/recent_picks.py).

usage: python scripts/line_move_check.py
"""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

from backtest.analysis import df_to_md
from backtest.wf2 import Z95, main_line_probs
from config_loader import ROOT
from diagnose_bets import load
from volume_study import DEV, TEST, top_n


def summ(X: pd.DataFrame, where: str):
    dec = ~X[f"push_{where}"]
    n, k = int(dec.sum()), int((X[f"won_{where}"] & dec).sum())
    return (k / n, (k * (100 / 110) - (n - k)) / n) if n else (np.nan, np.nan)


def main():
    P, cals, _ = load()
    M = main_line_probs(P, cals)
    M = M[M.eligible & M.season.isin(DEV + TEST)].copy()
    M["day"] = M.date.dt.strftime("%Y-%m-%d")
    B = top_n(M, 5, 0.53)
    B = B[B.line_close.notna()].copy()
    side = B.best_side.values
    B["toward"] = side * (B.line_close.values - B.line.values)
    thr = np.where(side == 1, np.ceil(B.line_close + 0.5) - 0.5, np.floor(B.line_close - 0.5) + 0.5)
    pc = np.full(len(B), np.nan)
    for s, idx in B.groupby("season").groups.items():
        ii = B.index.get_indexer(idx)
        pc[ii] = cals[s].prob(side[ii] * B.mu.values[ii] / B.sd.values[ii],
                              side[ii] * (B.line.values[ii] - thr[ii]) / B.sd.values[ii], z=Z95, side=side[ii])[0]
    B["p_close"] = pc
    o, c = B.outcome.values, B.line_close.values
    B["won_open"], B["push_open"] = np.where(side == 1, o > B.line, o < B.line), o == B.line
    B["won_close"], B["push_close"] = np.where(side == 1, o > c, o < c), o == c
    B["era"] = np.where(B.season.isin(TEST), "2021-26", "2011-21")
    B["group"] = np.select([B.toward > 0, B.toward < 0], ["moved toward us", "moved against us"], "no move")
    sub = np.where(B.p_close < 0.53, "  of which under 53% at the close", "  of which still 53%+ at the close")
    B["sub"] = np.where(B.toward > 0, sub, "")

    rows = []
    for era in ("2021-26", "2011-21"):
        E = B[B.era == era]
        parts = [("all best-5 picks", E), ("moved toward us", E[E.group == "moved toward us"]),
                 ("  of which under 53% at the close", E[E["sub"] == "  of which under 53% at the close"]),
                 ("  of which still 53%+ at the close", E[E["sub"] == "  of which still 53%+ at the close"]),
                 ("no move", E[E.group == "no move"]), ("moved against us", E[E.group == "moved against us"])]
        for name, X in parts:
            wo, ro = summ(X, "open")
            wc, rc = summ(X, "close")
            rows.append({"era": era, "picks": name, "bets": len(X), "share": round(len(X) / len(E), 3),
                         "pts toward us": round(X.toward.mean(), 2), "P at open": round(X.p_best.mean(), 3),
                         "P at close": round(X.p_close.mean(), 3), "won at open": round(wo, 3),
                         "ROI at open": round(ro, 3), "won at close": round(wc, 3), "ROI at close": round(rc, 3)})
    T = pd.DataFrame(rows)
    v = lambda era, picks, col: T[(T.era == era) & (T.picks == picks)][col].iloc[0]
    pct = lambda x: f"{x:.1%}"
    tw, low, ag, al = ("moved toward us", "  of which under 53% at the close", "moved against us", "all best-5 picks")
    md = ["# Line moves and the best-5 picks\n",
          "Every best-5-a-day pick (locked v3 engine, P >= 53% at the consensus opener), split by how the "
          "consensus line moved from open to close. Graded at the opener and at the close, both at -110 "
          "(break-even 52.4%). The close is the worst number a later bettor could get after a move toward "
          "us. *P at close* is the engine's probability at the closing number, the move not treated as "
          "information.\n", df_to_md(T), "",
          f"* A move toward us is the usual case ({pct(v('2021-26', tw, 'share'))} of picks in 2021-26). Those "
          f"picks won {pct(v('2021-26', tw, 'won at open'))} at the opener; at the closing number "
          f"{pct(v('2021-26', tw, 'won at close'))} (2021-26) and {pct(v('2011-21', tw, 'won at close'))} (2011-21), "
          f"ROI {v('2021-26', tw, 'ROI at close'):+.1%} and {v('2011-21', tw, 'ROI at close'):+.1%} at -110, above "
          f"the engine's own {pct(v('2021-26', tw, 'P at close'))} at that number.",
          f"* The picks a re-check at the moved number would drop (under 53% there) won "
          f"{pct(v('2021-26', low, 'won at close'))} (2021-26) and {pct(v('2011-21', low, 'won at close'))} (2011-21) "
          "at the close. They stay on the daily list, flagged.",
          f"* A move against us gives a better number: those picks won {pct(v('2021-26', ag, 'won at open'))} at the "
          f"opener but {pct(v('2021-26', ag, 'won at close'))} at the close (2021-26, ROI "
          f"{v('2021-26', ag, 'ROI at close'):+.1%}).",
          f"* Bet as close to the opener as possible: all picks returned {v('2021-26', al, 'ROI at open'):+.1%} "
          f"(2021-26) and {v('2011-21', al, 'ROI at open'):+.1%} (2011-21) at the opener; at the close "
          f"{v('2021-26', al, 'ROI at close'):+.1%} and {v('2011-21', al, 'ROI at close'):+.1%}.\n"]
    (ROOT / "reports" / "line_move_check.md").write_text("\n".join(md))
    print(T.to_string(index=False))


if __name__ == "__main__":
    main()
