"""Fill the holes in sportsbookreview.com's NCAAB feed from ESPN's public APIs.

SBR serves pages with no games (or games without odds) for many 2026-27 dates. For those games this
module adds rows in SBR's own shape to data/raw/sbr_live/ncaab/{totals,spread}/<day>.json, so
sbr_live.parse(), unify() and scripts/recent_picks.py read them unchanged:
  * finals, teams, start time  : ESPN scoreboard
  * opening and latest total and spread : ESPN's per-game odds (DraftKings from 2025-26, ESPN BET in
    2024-25, about ten books in 2023-24; closing totals only before that)
SBR rows that carry an opener are never touched, and added rows are tagged "source": "espn", so a
re-run replaces only its own rows. ESPN days are cached under data/raw/espn/ncaab/ (a day is re-read
while any of its games is unfinished).

usage: python -m data.espn_fill fetch 2026-11-01 2026-12-29    # ESPN scoreboard + odds, cached
       python -m data.espn_fill merge 2026-11-01 2026-12-29    # add the missing rows to the SBR files
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from config_loader import ROOT
from data import sbr_live

RAW = ROOT / "data" / "raw" / "espn" / "ncaab"
SITE = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/mens-college-basketball"
ID0 = 900_000_000_000                     # added rows get integer ids that cannot meet SBR's
WORKERS = 8
NOT_BOOKS = ("live", "accuscore", "consensus", "teamrankings")      # in-game prices, models, averages


def _get(url: str):
    for k in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2 ** k)
        except Exception:  # noqa: BLE001
            time.sleep(2 ** k)
    raise RuntimeError(f"ESPN gave no answer for {url}")


def _num(x):
    try:
        return float(str(x).lstrip("ouOU").replace("EVEN", "100").replace("even", "100"))
    except (TypeError, ValueError):
        return None


def _spread(x):
    return 0.0 if str(x).upper() in ("PK", "EVEN", "OFF PK") else _num(x)


def _snap(it: dict, when: str) -> dict:
    """{total, over, under, home_spread} of one book's 'open', 'close' or 'current' snapshot."""
    s = it.get(when) or {}
    am = lambda k: _num((s.get(k) or {}).get("american"))
    hs = (((it.get("homeTeamOdds") or {}).get(when) or {}).get("pointSpread") or {}).get("american")
    return {"total": am("total"), "over": am("over"), "under": am("under"), "home_spread": _spread(hs)}


def _event(e: dict, odds: bool = True) -> dict:
    c = e["competitions"][0]
    t = {x["homeAway"]: x for x in c["competitors"]}
    st = e["status"]["type"]
    out = {"id": int(e["id"]), "start": pd.Timestamp(e["date"]).isoformat(), "status": st["name"],
           "completed": bool(st.get("completed")), "detail": st.get("shortDetail"),
           "neutral": bool(c.get("neutralSite")), "books": {}}
    for s in ("home", "away"):
        out.update({f"{s}_id": int(t[s]["team"]["id"]), f"{s}_name": t[s]["team"]["displayName"],
                    f"{s}_score": _num(t[s].get("score"))})
    j = _get(f"{CORE}/events/{e['id']}/competitions/{e['id']}/odds?limit=50") if odds else None
    for it in (j or {}).get("items", []):
        name = str((it.get("provider") or {}).get("name", ""))
        if any(k in name.lower() for k in NOT_BOOKS):
            continue
        last = _snap(it, "close") if (it.get("close") or {}).get("total") else _snap(it, "current")
        if last["total"] is None or not 90 <= last["total"] <= 220:
            last["total"] = _num(it.get("overUnder"))                # older seasons: one number, no opener
        out["books"][name] = {"open": _snap(it, "open"), "last": last}
    return out


def fetch(start: str, end: str, odds: bool = True) -> None:
    """odds=False: teams and finals only (one request a day), for seasons whose openers ESPN does not have."""
    RAW.mkdir(parents=True, exist_ok=True)
    for d in pd.date_range(start, end):
        p = RAW / f"{d:%Y-%m-%d}.json"
        if p.exists() and all(g["completed"] or g["status"] in ("STATUS_CANCELED", "STATUS_POSTPONED")
                              for g in json.loads(p.read_text())):
            continue
        ev = (_get(f"{SITE}?dates={d:%Y%m%d}&groups=50&limit=400") or {}).get("events", [])
        with ThreadPoolExecutor(WORKERS) as ex:
            games = list(ex.map(lambda e: _event(e, odds), ev))
        p.write_text(json.dumps(games))
        print(f"{d:%Y-%m-%d}: {len(games)} games, {sum(any(b['open']['total'] for b in g['books'].values()) for g in games)} "
              f"with an opener, {sum(g['completed'] for g in games)} final", flush=True)


def _espn_row(g: dict, market: str) -> dict:
    """One ESPN game as an SBR gameRow for `market` ('totals' or 'spread')."""
    views = []
    for name, b in g["books"].items():
        def line(x):
            if market == "totals":
                return {"total": x["total"], "overOdds": x["over"], "underOdds": x["under"]}
            return {"homeSpread": x["home_spread"]}
        views.append({"sportsbook": name.lower().replace(" ", ""), "openingLine": line(b["open"]),
                      "currentLine": line(b["last"])})
    final = g["completed"] and g["status"] == "STATUS_FINAL"
    return {"gameView": {"gameId": ID0 + g["id"], "source": "espn", "startDate": g["start"],
                         "awayTeam": {"fullName": g["away_name"], "displayName": g["away_name"]},
                         "homeTeam": {"fullName": g["home_name"], "displayName": g["home_name"]},
                         "awayTeamScore": g["away_score"], "homeTeamScore": g["home_score"],
                         "gameStatusText": "Final" if final else g["detail"], "consensus": None},
            "oddsViews": views}


def _has_open(row: dict) -> bool:
    return any(o and (o.get("openingLine") or {}).get("total") is not None for o in row["oddsViews"])


def _tokens(name: str) -> set:
    return set("".join(ch if ch.isalnum() else " " for ch in name.lower()).split())


def _same_game(row: dict, g: dict) -> bool:
    """An SBR row and an ESPN game of one day are the same game: both teams share most of their words, or one
    does and the finals agree (SBR and ESPN name some teams differently, and now and then a final is off by one)."""
    v = row["gameView"]
    hs, as_ = v.get("homeTeamScore"), v.get("awayTeamScore")
    share = lambda a, b: len(_tokens(a) & _tokens(b)) / min(len(_tokens(a)), len(_tokens(b))) > 0.5
    home, away = v["homeTeam"]["fullName"], v["awayTeam"]["fullName"]
    pairs = [(share(home, g["home_name"]), share(away, g["away_name"])),       # neutral sites can be listed
             (share(home, g["away_name"]), share(away, g["home_name"]))]       # the other way round
    if any(all(p) for p in pairs):
        return True
    done = g["completed"] and str(v.get("gameStatusText", "")).startswith(("Final", "End"))
    return done and {hs, as_} == {g["home_score"], g["away_score"]} and any(any(p) for p in pairs)


def _hours_apart(row: dict, g: dict) -> float:
    return abs(pd.Timestamp(row["gameView"]["startDate"]) - pd.Timestamp(g["start"])).total_seconds() / 3600


def _sbr_rows(d: pd.Timestamp) -> list:
    """SBR's own games of one day that carry an opener."""
    rows = sbr_live._rows(sbr_live.RAW / "totals" / f"{d:%Y-%m-%d}.json")
    return [r for r in rows if r["gameView"].get("source") != "espn" and _has_open(r)]


def merge(start: str, end: str) -> pd.DataFrame:
    """Write the days' totals and spread files with ESPN rows for every game SBR has no opener for."""
    rep = []
    for d in pd.date_range(start, end):
        day, p = f"{d:%Y-%m-%d}", RAW / f"{d:%Y-%m-%d}.json"
        if not p.exists():
            continue
        games = [g for g in json.loads(p.read_text()) if g["status"] not in ("STATUS_CANCELED", "STATUS_POSTPONED")]
        T, S = (sbr_live.RAW / m / f"{day}.json" for m in ("totals", "spread"))
        # an SBR row stuck mid-game would hide the final: ESPN's row takes over once its game is complete
        own = [r for r in _sbr_rows(d) if str(r["gameView"].get("gameStatusText", "")).startswith("Final")
               or not any(g["completed"] and _same_game(r, g) for g in games)]
        near = own + [r for k in (-1, 1) for r in _sbr_rows(d + pd.Timedelta(days=k))]      # a midnight tip can sit
        spr = {r["gameView"]["gameId"]: r for r in sbr_live._rows(S) if r["gameView"].get("source") != "espn"}
        add = [g for g in games if not any(_same_game(r, g) and _hours_apart(r, g) < 12 for r in near)]  # on either day
        for path, rows in ((T, own + [_espn_row(g, "totals") for g in add]),
                           (S, [spr[r["gameView"]["gameId"]] for r in own if r["gameView"]["gameId"] in spr]
                            + [_espn_row(g, "spread") for g in add])):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"pageProps": {"oddsTables": [{"oddsTableModel": {"gameRows": rows}}]}}))
        rep.append({"day": day, "espn_games": len(games), "sbr_kept": len(own), "added": len(add),
                    "with_open": sum(_has_open(r) for r in own + [_espn_row(g, "totals") for g in add])})
    return pd.DataFrame(rep)


if __name__ == "__main__":
    if sys.argv[1] == "fetch":
        fetch(sys.argv[2], sys.argv[3], odds="--no-odds" not in sys.argv)
    else:
        R = merge(*sys.argv[2:4])
        print(f"{len(R)} days: {R.espn_games.sum()} games, {R.sbr_kept.sum()} kept from SBR, {R.added.sum()} added, "
              f"{R.with_open.sum()} with an opener")
