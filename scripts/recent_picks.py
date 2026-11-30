"""Today's picks plus a replay of the last N days, NCAAB, current production rule:
best 5 straight bets a day (locked v3 engine, P >= 53%, best opening line and price across books)
plus the day's 2.5+ parlay (TARGET card, park-factor engine) when the engine finds one.

Each past day is rebuilt exactly as it would have been that morning: run_card() uses only games
before the date as history; the day's games enter as an unplayed slate (their final scores are
read afterwards only to grade). Stakes: $100 a straight bet, $100 a parlay, no doubling.

usage: python scripts/recent_picks.py --today 2026-11-30 --days 14 [--update]
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
warnings.filterwarnings("ignore")

import numpy as np
import pandas as pd

import models.live_ncaab as L
from backtest.odds_cards import best_main
from data import sbr_live

ROOT = Path(__file__).resolve().parents[1]
TOP, FLOOR, UNIT = 5, 0.53, 100.0


def slate_all(date: str) -> tuple[pd.DataFrame, dict]:
    """Every game with an opening total on `date` (finished or not) and the final totals by matchup."""
    rows, finals = [], {}
    tot = sbr_live.RAW / "totals" / f"{date}.json"
    spr = sbr_live.RAW / "spread" / f"{date}.json"
    sp = {}
    for r in sbr_live._rows(spr) if spr.exists() else []:
        vals = [(o.get("openingLine") or {}).get("homeSpread") for o in r["oddsViews"] if o]
        vals = [v for v in vals if v is not None]
        sp[r["gameView"]["gameId"]] = -float(np.median(vals)) if vals else np.nan
    for r in sbr_live._rows(tot) if tot.exists() else []:
        gv = r["gameView"]
        key = (gv["awayTeam"]["fullName"], gv["homeTeam"]["fullName"])
        if str(gv.get("gameStatusText", "")).startswith("Final"):
            hs, as_ = gv.get("homeTeamScore"), gv.get("awayTeamScore")
            if hs is not None and as_ is not None:
                finals[key] = float(hs) + float(as_)
        books = {}
        for o in r["oddsViews"]:
            if o and (o.get("openingLine") or {}).get("total") is not None:
                books[o["sportsbook"]] = {"open": o["openingLine"]["total"],
                                          "open_over": o["openingLine"].get("overOdds"),
                                          "open_under": o["openingLine"].get("underOdds")}
        if not books:
            continue
        rows.append({"home_name": key[1], "away_name": key[0],
                     "line_open": float(np.median([b["open"] for b in books.values()])),
                     "home_spread_open": sp.get(gv["gameId"], np.nan), "books_json": json.dumps(books),
                     "start": gv.get("startDate"), "neutral": None})
    return pd.DataFrame(rows), finals


def side_txt(s):
    return "OVER" if s == 1 else "UNDER"


def grade(final, side, line):
    if final is None or np.isnan(final):
        return "pending"
    if final == line:
        return "push"
    return "won" if (final > line) == (side == 1) else "lost"


def day_picks(date: str, live: bool):
    slate, finals = slate_all(date)
    if slate.empty:
        return [], None
    if live:
        slate = slate[[(a, h) not in finals for a, h in zip(slate.away_name, slate.home_name)]]
    orig = L.pending_from_sbr
    L.pending_from_sbr = lambda d: slate
    try:
        # parlay from the park-factor engine; R["main"] (straights) is always the locked engine's
        R = L.run_card(date, None, engine="v3", card_engine="venue")
    finally:
        L.pending_from_sbr = orig
    if "error" in R:
        return [], None
    fin = lambda a, h: finals.get((a, h), np.nan)
    M = R["main"]
    S = M[M.eligible & (M.p_best >= FLOOR)].sort_values("p_best", ascending=False).head(TOP)
    straights = []
    for _, r in S.iterrows():
        side = int(r.best_side)
        line, price, book = best_main(r.get("books_json"), side)
        if np.isnan(line):
            line, price, book = r.line, 1 + 100 / 110, None
        a, h = r.get("away_name", r.away), r.get("home_name", r.home)
        res = grade(fin(a, h), side, line)
        straights.append({"date": date, "kind": "straight", "game": f"{a} @ {h}", "bet": f"{side_txt(side)} {line:.1f}",
                          "opener": r.line, "price": round(price, 3), "book": book or "-110 assumed",
                          "p": round(float(r.p_best), 3), "final": fin(a, h), "result": res,
                          "pnl": {"won": UNIT * (price - 1), "lost": -UNIT}.get(res, 0.0)})
    parlay = None
    C = R["target_card"]
    if not C.empty:
        c = C.iloc[0]
        F = R["legs"].frame.set_index("game_key")
        legs, results = [], []
        for leg in ("a", "b"):
            g = F.loc[c[f"game_{leg}"]]
            side, line = int(c[f"side_{leg}"]), float(c[f"thr_{leg}"])
            a, h = g.get("away_name", g.away), g.get("home_name", g.home)
            res = grade(fin(a, h), side, line)
            results.append(res)
            legs.append({"game": f"{a} @ {h}", "bet": f"{side_txt(side)} {line:.1f}", "opener": float(g.line),
                         "odds": round(float(c[f"odds_{leg}"]), 2), "main_line": bool(c[f"main_{leg}"]),
                         "p": round(float(c[f"p_{leg}"]), 3), "final": fin(a, h), "result": res})
        odds = float(c.combined_odds)
        live_legs = [(l["odds"], r) for l, r in zip(legs, results) if r != "push"]
        if "pending" in results:
            res, pnl = "pending", 0.0
        elif "lost" in results:
            res, pnl = "lost", -UNIT
        elif not live_legs:
            res, pnl = "push", 0.0
        else:
            res, pnl = "won", UNIT * (np.prod([o for o, _ in live_legs]) - 1)
        parlay = {"date": date, "kind": "parlay", "odds": round(odds, 2), "p_joint": round(float(c.joint_model), 3),
                  "legs": legs, "result": res, "pnl": pnl}
    return straights, parlay


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", required=True)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--out", default=str(ROOT / "reports" / "recent_picks.json"))
    ap.add_argument("--shard", default="0/1", help="k/n: run only every n-th day starting at k (parallel runs)")
    a = ap.parse_args()
    k0, n = (int(x) for x in a.shard.split("/"))
    T = pd.Timestamp(a.today)
    out = {"today": a.today, "days": []}
    for k in range(a.days, -1, -1):
        if (a.days - k) % n != k0:
            continue
        d = (T - pd.Timedelta(days=k)).strftime("%Y-%m-%d")
        s, p = day_picks(d, live=(k == 0))
        out["days"].append({"date": d, "straights": s, "parlay": p})
        won = sum(x["result"] == "won" for x in s)
        lost = sum(x["result"] == "lost" for x in s)
        pr = f"parlay {p['result']} @ {p['odds']}" if p else "no parlay"
        print(f"{d}: {len(s)} straights ({won}-{lost}), {pr}, $ {sum(x['pnl'] for x in s) + (p['pnl'] if p else 0):+.0f}",
              flush=True)
    Path(a.out).write_text(json.dumps(out, indent=1, default=float))
    print(f"wrote {a.out}")


if __name__ == "__main__":
    main()
