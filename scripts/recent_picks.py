"""Today's picks plus a replay of the last N days, NCAAB, current production rule:
best 5 straight bets a day (locked v3 engine, P >= 53%, best opening line and price across books)
plus the day's 2.5+ parlay (TARGET card, park-factor engine) when the engine finds one.

Each past day is rebuilt exactly as it would have been that morning: run_card() uses only games
before the date as history; the day's games enter as an unplayed slate (their final scores are
read afterwards only to grade). Stakes: $100 a straight bet, $100 a parlay, no doubling.

Line moves: picks are chosen at the opener and are never dropped because the line moved. Each pick
also shows the best current line, how far the market moved toward (+) or against (-) our side, and
the engine's probability at the current number (its distribution around the opener, the move not
treated as information). A move toward us makes the number you can still get worse, not the pick.

usage: python scripts/recent_picks.py --today 2026-11-30 --days 14 [--shard k/n]
       python scripts/recent_picks.py --today 2026-12-05 --days 0 --out reports/picks_2026-12-05.json
       python scripts/recent_picks.py --render saved.json        # report (saved.md) from merged shard output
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
from backtest.odds_cards import american_to_decimal, best_main
from backtest.wf2 import Z95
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
                cl = o.get("currentLine") or {}
                books[o["sportsbook"]] = {"open": o["openingLine"]["total"],
                                          "open_over": o["openingLine"].get("overOdds"),
                                          "open_under": o["openingLine"].get("underOdds"),
                                          "current": cl.get("total"), "current_over": cl.get("overOdds"),
                                          "current_under": cl.get("underOdds")}
        if not books:
            continue
        rows.append({"home_name": key[1], "away_name": key[0],
                     "line_open": float(np.median([b["open"] for b in books.values()])),
                     "home_spread_open": sp.get(gv["gameId"], np.nan), "books_json": json.dumps(books),
                     "start": gv.get("startDate"), "neutral": None})
    return pd.DataFrame(rows), finals


MAX_SNAPSHOT_AGE = pd.Timedelta(hours=2)


def _words(name) -> set:
    """Words of a team name, with 'St' read as 'State' (The Odds API writes 'Norfolk St Spartans')."""
    w = "".join(ch if ch.isalnum() else " " for ch in str(name).lower().replace("'", "")).split()
    return {"state" if x == "st" else x for x in w}


def _share(a: set, b: set) -> float:
    return len(a & b) / max(1, min(len(a), len(b)))


def odds_api_now(slate: pd.DataFrame) -> pd.DataFrame:
    """Add tonight's totals from the newest The Odds API snapshot (`python -m data.oddsapi ncaab`, 1 credit) to
    books_json as current numbers: books SBR and ESPN do not carry, and fresher ones for books they do."""
    from data import oddsapi
    p = oddsapi.latest_snapshot(oddsapi.NCAAB)
    if p is None or slate.empty:
        return slate
    age = pd.Timestamp.now(tz="UTC") - pd.to_datetime(Path(p).stem.rsplit("_", 1)[-1], format="%Y%m%dT%H%M%SZ", utc=True)
    if age > MAX_SNAPSHOT_AGE:
        print(f"The Odds API snapshot is {age / pd.Timedelta(hours=1):.0f} hours old: not used (python -m data.oddsapi ncaab)")
        return slate
    by = [(_words(a), _words(h), t, g) for (a, h, t), g in oddsapi.board(p).groupby(["away_name", "home_name", "start"])]
    out = []
    for r in slate.itertuples():
        books, a, h = json.loads(r.books_json), _words(r.away_name), _words(r.home_name)
        hit = [g for ga, gh, t, g in by if abs(t - pd.Timestamp(r.start)) < pd.Timedelta(hours=3)
               and _share(a, ga) > 0.5 and _share(h, gh) > 0.5]
        if len(hit) == 1:                                       # two candidates: leave the game as it is
            for name, x in hit[0].groupby("book"):
                o, u = x[x.side == "over"], x[x.side == "under"]
                if len(o) == 1 and len(u) == 1 and o.line.iloc[0] == u.line.iloc[0]:
                    am = lambda d: round((d - 1) * 100) if d >= 2 else round(-100 / (d - 1))
                    books.setdefault(name, {"open": None, "open_over": None, "open_under": None}).update(
                        current=float(o.line.iloc[0]), current_over=am(o.price.iloc[0]), current_under=am(u.price.iloc[0]))
        out.append(json.dumps(books))
    return slate.assign(books_json=out)


def side_txt(s):
    return "OVER" if s == 1 else "UNDER"


STALE_SHARE, STALE_MIN_GAMES = 0.8, 20


def stale_books(slate: pd.DataFrame) -> set:
    """Books whose 'current' total still equals their opener in >= 80% of the day's games (at least 20):
    on 5 Dec 2026 BetRivers (94%) and Hard Rock (86%) against 22-59% for the other books, i.e. a feed that
    is not updating. Their current numbers are left out of 'line now'; their openers are still used."""
    same, tot = {}, {}
    for bj in slate.get("books_json", []):
        for name, b in json.loads(bj).items():
            if b.get("current") is not None:
                tot[name] = tot.get(name, 0) + 1
                same[name] = same.get(name, 0) + (b["current"] == b["open"])
    return {b for b in tot if tot[b] >= STALE_MIN_GAMES and same[b] / tot[b] >= STALE_SHARE}


def best_current(books_json, side: int, max_dev: float = 3.0, skip: set = frozenset()):
    """(best current line for `side`, its decimal price, book, median current line) across books,
    leaving out `skip` (stale feeds); the same outlier guard as best_main, around the median current line."""
    try:
        books = {k: v for k, v in json.loads(books_json).items() if k not in skip}
    except Exception:  # noqa: BLE001
        return np.nan, np.nan, None, np.nan
    cur = [b.get("current") for b in books.values() if b.get("current") is not None]
    if not cur:
        return np.nan, np.nan, None, np.nan
    med = float(np.median(cur))
    best = None
    for name, b in books.items():
        line, price = b.get("current"), b.get("current_over" if side == 1 else "current_under")
        if line is None or price is None or abs(line - med) > max_dev:
            continue
        dec = float(american_to_decimal(price)[0])
        if np.isnan(dec):
            continue
        key = (-line if side == 1 else line, dec)
        if best is None or key > best[0]:
            best = (key, float(line), dec, name)
    return (best[1], best[2], best[3], med) if best else (np.nan, np.nan, None, med)


def p_at(r, side: int, line: float, cals) -> float:
    """The locked engine's win probability for `side` at `line`, from its distribution around the opener
    (as volume_study.frame prices the best book's line). It does not treat the line move as information."""
    if np.isnan(line):
        return np.nan
    thr = np.ceil(line + 0.5) - 0.5 if side == 1 else np.floor(line - 0.5) + 0.5
    sm = np.array([side * r.mu / r.sd])
    sb = np.array([side * (r.line - thr) / r.sd])
    return float(cals[r.season].prob(sm, sb, z=Z95, side=side)[0][0])


def move_label(toward: float) -> str:
    if np.isnan(toward):
        return "no current line"
    return "no move" if toward == 0 else ("moved toward us" if toward > 0 else "moved against us")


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
        slate = slate[pd.to_datetime(slate.start, utc=True) > pd.Timestamp.now(tz="UTC")]    # not under way or over
        if slate.empty:
            return [], None
        slate = odds_api_now(slate)
    skip = stale_books(slate)
    import backtest.odds_cards as OC
    orig, orig_mlp, orig_bl, seen = L.pending_from_sbr, L.main_line_probs, OC.build_legs, {}

    def spy(P, cals):                              # keep the locked engine's calibrators (run_card's last call)
        seen["cals"] = cals
        return orig_mlp(P, cals)

    def spy_legs(P, cals, calm, **kw):             # the first call prices the parlay (card engine)
        seen.setdefault("card_cals", cals)
        return orig_bl(P, cals, calm, **kw)

    L.pending_from_sbr, L.main_line_probs, OC.build_legs = (lambda d: slate), spy, spy_legs
    try:
        # parlay from the park-factor engine; R["main"] (straights) is always the locked engine's
        R = L.run_card(date, None, engine="v3", card_engine="venue")
    finally:
        L.pending_from_sbr, L.main_line_probs, OC.build_legs = orig, orig_mlp, orig_bl
    if "error" in R:
        return [], None
    fin = lambda a, h: finals.get((a, h), np.nan)
    starts = {(r.away_name, r.home_name): r.start for r in slate.itertuples()}
    # books from the slate, not the engine's frame: features are cached by games and openers, so a second run on
    # the same day gets the first run's current prices back
    books = {(r.away_name, r.home_name): r.books_json for r in slate.itertuples()}
    M = R["main"]
    # Picks are chosen at the OPENER (P >= 53%), never at the current line: a pick whose line has since moved
    # toward our side stays on the list, shown with the current number and the probability there.
    S = M[M.eligible & (M.p_best >= FLOOR)].sort_values("p_best", ascending=False).head(TOP)
    straights = []
    for _, r in S.iterrows():
        side = int(r.best_side)
        a, h = r.get("away_name", r.away), r.get("home_name", r.home)
        line, price, book = best_main(books.get((a, h)), side)
        if np.isnan(line):
            line, price, book = r.line, 1 + 100 / 110, None
        cl, cp, cb, cmed = best_current(books.get((a, h)), side, skip=skip)
        toward = side * (cmed - r.line) if not np.isnan(cmed) else np.nan
        res = grade(fin(a, h), side, line)
        straights.append({"date": date, "kind": "straight", "game": f"{a} @ {h}", "start": starts.get((a, h)), "bet": f"{side_txt(side)} {line:.1f}",
                          "opener": r.line, "price": round(price, 3), "book": book or "-110 assumed",
                          "p": round(float(r.p_best), 3),
                          "now_line": cl, "now_price": round(cp, 3) if not np.isnan(cp) else np.nan, "now_book": cb or "",
                          "now_median": cmed, "toward_us": toward, "move": move_label(toward),
                          "p_now": round(p_at(r, side, cl, seen["cals"]), 3) if not np.isnan(cl) else np.nan,
                          "final": fin(a, h), "result": res,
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
            cl, cp, cb, cmed = best_current(books.get((a, h)), side, skip=skip)
            toward = side * (cmed - float(g.line)) if not np.isnan(cmed) else np.nan
            main = bool(c[f"main_{leg}"])
            # a main-line leg is bet at a real number, so price the best number on offer now; an alternate
            # line keeps its number (its price moves with the market instead)
            p_now = (p_at(g, side, cl, seen["card_cals"]) if main and not np.isnan(cl)
                     else float(c[f"p_{leg}"]) if not main else np.nan)
            legs.append({"game": f"{a} @ {h}", "start": starts.get((a, h)), "bet": f"{side_txt(side)} {line:.1f}", "opener": float(g.line),
                         "odds": round(float(c[f"odds_{leg}"]), 2), "main_line": main,
                         "p": round(float(c[f"p_{leg}"]), 3), "now_median": cmed, "toward_us": toward,
                         "now_line": cl if main else line, "now_price": round(cp, 3) if main and not np.isnan(cp) else np.nan,
                         "now_book": (cb or "") if main else "", "p_now": round(p_now, 3) if not np.isnan(p_now) else np.nan,
                         "move": move_label(toward), "final": fin(a, h), "result": res})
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
    for x in straights + (parlay["legs"] if parlay else []):
        x["stale_books_skipped"] = sorted(skip)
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
    if D.get("note"):
        out.append(D["note"] + "\n")
    num = lambda v, f: "—" if v is None or (isinstance(v, float) and np.isnan(v)) else format(v, f)
    if now:
        d = now[0]
        out.append(f"## Today ({today})\n")
        stale = (d["straights"][0].get("stale_books_skipped") if d["straights"] else None) or []
        out.append("Picks are chosen at the opener (P >= 53% there). A pick whose line has since moved toward our side "
                   "stays on the list; the current number and the model's probability there are shown beside it."
                   + (f" Line now leaves out {', '.join(stale)} (current line still at the opener in 80%+ of "
                      "today's games: a feed that is not updating)." if stale else "") + "\n")
        out.append("| kind | game | bet (at the open) | price | P at open | line now (best) | move | P now |\n"
                   "|---|---|---|---|---|---|---|---|")
        for s in d["straights"]:
            now_txt = (f"{num(s.get('now_line'), '.1f')} @ {num(s.get('now_price'), '.3f')} ({s.get('now_book') or '—'})"
                       if s.get("now_line") is not None else "—")
            mv = s.get("move", "—")
            if s.get("toward_us") not in (None, 0) and not np.isnan(s.get("toward_us", np.nan)):
                mv += f" ({s['toward_us']:+.1f})"
            out.append(f"| straight | {s['game']} | {s['bet']} | {s['price']:.3f} ({s['book']}) | {s['p']:.1%} | "
                       f"{now_txt} | {mv} | {num(s.get('p_now'), '.1%')} |")
        if d["parlay"]:
            p = d["parlay"]
            for l in p["legs"]:
                mv = l.get("move", "—")
                if l.get("toward_us") not in (None, 0) and not np.isnan(l.get("toward_us", np.nan)):
                    mv += f" ({l['toward_us']:+.1f})"
                if l.get("main_line") and l.get("now_line") is not None:
                    now_txt = (f"{num(l.get('now_line'), '.1f')} @ {num(l.get('now_price'), '.3f')} "
                               f"({l.get('now_book') or '—'})")
                else:
                    now_txt = f"same alt line (market median {num(l.get('now_median'), '.1f')})"
                out.append(f"| parlay leg | {l['game']} | {l['bet']} (opener {l['opener']:.1f}) | "
                           f"~{l['odds']:.2f}{'' if l['main_line'] else ' (alt, est.)'} | {l['p']:.1%} | "
                           f"{now_txt} | {mv} | {num(l.get('p_now'), '.1%')} |")
            out.append(f"\nParlay: combined ~{p['odds']:.2f}, chance all legs win {p['p_joint']:.1%}.\n")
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
        md = Path(a.render).with_suffix(".md")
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
        md = Path(a.out).with_suffix(".md")
        md.write_text(render(out))
        print(f"wrote {md}")


if __name__ == "__main__":
    main()
