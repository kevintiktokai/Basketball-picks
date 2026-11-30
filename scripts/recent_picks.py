"""Today's picks plus a replay of the last N days, NCAAB, current production rule:
best 5 straight bets a day (locked v3 engine, P >= 53%, best opening line and price across books)
plus the day's 2.5+ parlay (TARGET card, park-factor engine) when the engine finds one.

Each past day is rebuilt exactly as it would have been that morning: run_card() uses only games
before the date as history; the day's games enter as an unplayed slate (their final scores are
read afterwards only to grade). Stakes: $100 a straight bet, $100 a parlay, no doubling.

usage: python scripts/recent_picks.py --today 2026-11-30 --days 14 [--shard k/n]
       python scripts/recent_picks.py --render saved.json        # report from merged shard output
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
        status = str(gv.get("gameStatusText", ""))
        if status.startswith("Final") or status == "End":       # a few finished games read "End"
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


def render(D: dict) -> str:
    """Markdown: today's picks, the replay's summary, each day, and every bet."""
    today = D["today"]
    past = [d for d in D["days"] if d["date"] < today]
    now = [d for d in D["days"] if d["date"] == today]
    st = pd.DataFrame([s for d in past for s in d["straights"]])
    pa = pd.DataFrame([d["parlay"] for d in past if d["parlay"]])
    fmt = lambda v: "pending" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.0f}"
    out = [f"# NCAAB picks: {today}, and the replay of the {len(past)} days before\n",
           f"Rule: best {TOP} straight bets a day (locked v3 engine, P >= {FLOOR:.0%}, best opening line and price "
           "across books) plus the day's 2.5+ parlay (park-factor engine). Each past day was rebuilt from data before "
           f"that date only, then graded on the final score. ${UNIT:.0f} a bet, no doubling. Parlay legs on alternate "
           "lines are priced by the engine's estimate of the book, so parlay payouts are approximate.\n"]
    if now:
        d = now[0]
        out.append(f"## Today ({today})\n")
        out.append("| kind | game | bet | opener | price | model P |\n|---|---|---|---|---|---|")
        for s in d["straights"]:
            out.append(f"| straight | {s['game']} | {s['bet']} | {s['opener']:.1f} | {s['price']:.3f} ({s['book']}) | "
                       f"{s['p']:.1%} |")
        if d["parlay"]:
            p = d["parlay"]
            for l in p["legs"]:
                out.append(f"| parlay leg | {l['game']} | {l['bet']} | {l['opener']:.1f} | "
                           f"~{l['odds']:.2f}{'' if l['main_line'] else ' (alt, est.)'} | {l['p']:.1%} |")
            out.append(f"\nParlay: combined ~{p['odds']:.2f}, model chance both win {p['p_joint']:.1%}.\n")
    if not past:
        return "\n".join(out) + "\n"
    tot = st.pnl.sum() + (pa.pnl.sum() if len(pa) else 0)
    out.append(f"## Replay {past[0]['date']} to {past[-1]['date']}\n")
    out.append("| | bets | won | lost | push/pending | profit | per $ staked |\n|---|---|---|---|---|---|---|")
    for name, X in (("straight bets", st), ("parlays", pa)):
        if not len(X):
            continue
        w, l = (X.result == "won").sum(), (X.result == "lost").sum()
        out.append(f"| {name} | {len(X)} | {w} | {l} | {len(X) - w - l} | ${X.pnl.sum():,.0f} | "
                   f"{X.pnl.sum() / (UNIT * (w + l)):+.1%} |")
    out.append(f"\nTotal: ${tot:,.0f}.\n\n| date | straights | straight $ | parlay | parlay $ | day $ | running $ |\n"
               "|---|---|---|---|---|---|---|")
    run = 0.0
    for d in past:
        s = pd.DataFrame(d["straights"])
        p = d["parlay"]
        sp = s.pnl.sum() if len(s) else 0.0
        pp = p["pnl"] if p else 0.0
        run += sp + pp
        rec = f"{(s.result == 'won').sum()}-{(s.result == 'lost').sum()}" if len(s) else "-"
        out.append(f"| {d['date']} | {rec} | {sp:+.0f} | {p['result'] + ' @ ' + format(p['odds'], '.2f') if p else '-'} | "
                   f"{pp:+.0f} | {sp + pp:+.0f} | {run:+.0f} |")
    out.append("\n## Every bet\n\n| date | kind | game | bet | opener | price | model P | final total | result | $ |\n"
               "|---|---|---|---|---|---|---|---|---|---|")
    for d in past:
        for s in d["straights"]:
            out.append(f"| {d['date']} | straight | {s['game']} | {s['bet']} | {s['opener']:.1f} | {s['price']:.3f} | "
                       f"{s['p']:.1%} | {fmt(s['final'])} | {s['result']} | {s['pnl']:+.0f} |")
        if d["parlay"]:
            p = d["parlay"]
            for i, l in enumerate(p["legs"]):
                out.append(f"| {d['date']} | parlay leg {i + 1} | {l['game']} | {l['bet']} | {l['opener']:.1f} | "
                           f"~{l['odds']:.2f} | {l['p']:.1%} | {fmt(l['final'])} | {l['result']} | "
                           f"{'' if i == 0 else format(p['pnl'], '+.0f') + ' (parlay ' + p['result'] + ')'} |")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--render", help="only write the markdown report from a saved JSON")
    ap.add_argument("--today")
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--out", default=str(ROOT / "reports" / "recent_picks.json"))
    ap.add_argument("--shard", default="0/1", help="k/n: run only every n-th day starting at k (parallel runs)")
    a = ap.parse_args()
    if a.render:
        md = ROOT / "reports" / "recent_picks.md"
        md.write_text(render(json.loads(Path(a.render).read_text())))
        print(f"wrote {md}")
        return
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
    if n == 1:
        (ROOT / "reports" / "recent_picks.md").write_text(render(out))
        print(f"wrote {ROOT / 'reports' / 'recent_picks.md'}")


if __name__ == "__main__":
    main()
