"""Current numbers from The Odds API land on the right game."""
import json
import sys
from pathlib import Path

import pandas as pd

from config_loader import ROOT
from data import oddsapi

sys.path.insert(0, str(ROOT / "scripts"))
import recent_picks as R  # noqa: E402

T = pd.Timestamp("2026-12-30T00:00:00Z")


def quote(away, home, line, over=1.9, under=1.9, book="fanduel", start=T):
    return [dict(away_name=away, home_name=home, start=start, book=book, line=line, side=s, price=p)
            for s, p in (("over", over), ("under", under))]


def slate(*games):
    b = json.dumps({"draftkings": {"open": 140.5, "current": 140.5, "current_over": -110, "current_under": -110}})
    return pd.DataFrame([dict(away_name=a, home_name=h, start=T, books_json=b) for a, h in games])


def test_current_numbers_go_to_the_right_game(monkeypatch):
    B = pd.DataFrame(quote("Norfolk St Spartans", "Tennessee Volunteers", 139.5, 2.05, 1.8)
                     + quote("New Orleans Privateers", "Kansas Jayhawks", 155.5)
                     + quote("South Carolina St Bulldogs", "South Carolina Gamecocks", 141.5)
                     + quote("Omaha Mavericks", "Kansas St Wildcats", 147.5))
    stamp = lambda hours: f"{pd.Timestamp.now(tz='UTC') - pd.Timedelta(hours=hours):%Y%m%dT%H%M%SZ}"
    monkeypatch.setattr(oddsapi, "latest_snapshot", lambda sport: Path(f"basketball_ncaab_{stamp(0)}.json"))
    monkeypatch.setattr(oddsapi, "board", lambda p: B)
    s = R.odds_api_now(slate(("Norfolk State Spartans", "Tennessee Volunteers"), ("LSU New Orleans Privateers", "Kansas Jayhawks"),
                             ("South Carolina State Bulldogs", "South Carolina Gamecocks"), ("Omaha Mavericks", "Kansas State Wildcats"),
                             ("Yale Bulldogs", "San Francisco Dons")))
    got = [json.loads(b).get("fanduel") for b in s.books_json]
    assert [g and g["current"] for g in got] == [139.5, 155.5, 141.5, 147.5, None]
    assert (got[0]["open"], got[0]["current_over"], got[0]["current_under"]) == (None, 105, -125)
    monkeypatch.setattr(oddsapi, "latest_snapshot", lambda sport: Path(f"basketball_ncaab_{stamp(20)}.json"))
    old = R.odds_api_now(slate(("Norfolk State Spartans", "Tennessee Volunteers")))         # yesterday's numbers
    assert "fanduel" not in json.loads(old.books_json[0])


def test_line_now_comes_from_the_fresh_slate_not_the_cached_frame(monkeypatch):
    """Features are cached by games and openers, so the engine's frame can carry an earlier run's prices."""
    fresh = json.dumps({"draftkings": {"open": 140.5, "open_over": -110, "open_under": -110, "current": 143.5,
                                       "current_over": -110, "current_under": -110}})
    s = slate(("Yale Bulldogs", "San Francisco Dons")).assign(books_json=fresh)
    cached = dict(away_name="Yale Bulldogs", home_name="San Francisco Dons", away="yale", home="sf", line=140.5, eligible=True,
                  p_best=0.56, best_side=1, books_json=slate(("a", "h")).books_json[0])

    def run_card(*a, **k):
        R.L.main_line_probs(None, {})                       # as the engine does: hands over the calibrators
        return {"main": pd.DataFrame([cached]), "target_card": pd.DataFrame()}
    monkeypatch.setattr(R, "slate_all", lambda d: (s, {}))
    monkeypatch.setattr(R.L, "main_line_probs", lambda P, cals: None)
    monkeypatch.setattr(R.L, "run_card", run_card)
    monkeypatch.setattr(R, "p_at", lambda *a: 0.5)
    pick = R.day_picks("2026-12-28", live=False)[0][0]
    assert (pick["opener"], pick["now_line"], pick["toward_us"]) == (140.5, 143.5, 3.0)
