"""ESPN filler for the SBR feed: what is kept, what is added, and how lines are read."""
import json

import pytest

from data import espn_fill as E
from data import sbr_live


def game(i, home, away, hs, as_, total=140.5, spread=-3.5, done=True):
    book = {"open": {"total": total, "over": -110.0, "under": -110.0, "home_spread": spread},
            "last": {"total": total + 1 if total else None, "over": -108.0, "under": -112.0, "home_spread": spread}}
    return {"id": i, "start": "2026-12-22T00:00:00+00:00", "status": "STATUS_FINAL" if done else "STATUS_SCHEDULED",
            "completed": done, "detail": "Final" if done else "7:00 PM", "neutral": False, "home_id": 1, "away_id": 2,
            "home_name": home, "away_name": away, "home_score": hs, "away_score": as_,
            "books": {"DraftKings": book} if total else {}}


def sbr_row(gid, home, away, hs, as_, total, status="Final"):
    return {"gameView": {"gameId": gid, "startDate": "2026-12-22T00:00:00+00:00", "homeTeam": {"fullName": home},
                         "awayTeam": {"fullName": away}, "homeTeamScore": hs, "awayTeamScore": as_, "gameStatusText": status},
            "oddsViews": [None, {"sportsbook": "betmgm", "openingLine": {"total": total, "homeSpread": -2.5},
                                 "currentLine": {"total": total, "homeSpread": -2.5}}]}


@pytest.fixture
def dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "RAW", tmp_path / "espn")
    monkeypatch.setattr(sbr_live, "RAW", tmp_path / "sbr")
    for d in ("espn", "sbr/totals", "sbr/spread"):
        (tmp_path / d).mkdir(parents=True)
    return tmp_path


def write(dirs, games, rows):
    (dirs / "espn" / "2026-12-21.json").write_text(json.dumps(games))
    page = {"pageProps": {"oddsTables": [{"oddsTableModel": {"gameRows": rows}}]}}
    for m in ("totals", "spread"):
        (dirs / "sbr" / m / "2026-12-21.json").write_text(json.dumps(page))


def rows(dirs, m="totals"):
    return sbr_live._rows(dirs / "sbr" / m / "2026-12-21.json")


def test_merge_keeps_sbr_openers_and_adds_the_rest_once(dirs):
    write(dirs, [game(1, "Clemson Tigers", "Virginia Cavaliers", 65, 74), game(2, "Drake Bulldogs", "Yale Bulldogs", 70, 71),
                 game(3, "Ohio Bobcats", "Rio Grande", 100, 60, total=None)],
          [sbr_row(77, "Clemson Tigers", "Virginia Cavaliers", 65, 74, 138.5), sbr_row(78, "Drake", "Yale", 70, 71, None)])
    for _ in range(2):                                    # a re-run replaces its own rows only
        E.merge("2026-12-21", "2026-12-21")
        got = {r["gameView"]["gameId"]: r for r in rows(dirs)}
        assert set(got) == {77, E.ID0 + 2, E.ID0 + 3}
    assert got[77]["oddsViews"][1]["openingLine"]["total"] == 138.5
    assert got[E.ID0 + 2]["oddsViews"][0]["openingLine"]["total"] == 140.5
    assert {r["gameView"]["gameId"] for r in rows(dirs, "spread")} == set(got)


def test_neutral_site_game_listed_the_other_way_round_is_not_added_twice(dirs):
    write(dirs, [game(1, "Houston Cougars", "Florida Gators", 80, 82)],
          [sbr_row(77, "Florida Gators", "Houston Cougars", 82, 80, 150.5)])
    E.merge("2026-12-21", "2026-12-21")
    assert [r["gameView"]["gameId"] for r in rows(dirs)] == [77]


def test_scheduled_games_with_shared_words_stay_apart(dirs):
    g = game(1, "Indiana State Sycamores", "Drake Bulldogs", 0, 0, done=False)
    assert E._same_game(sbr_row(7, "Indiana State Sycamores", "Drake Bulldogs", 0, 0, 139.5, "19:00 ET"), g)
    assert not E._same_game(sbr_row(7, "Arizona State Sun Devils", "Drake Bulldogs", 0, 0, 139.5, "19:00 ET"), g)
    assert not E._same_game(sbr_row(7, "Indiana State Sycamores", "Northwestern State Demons", 0, 0, 1, "19:00 ET"), g)


def test_lines_are_read_as_american_and_pick_em_is_zero():
    it = {"open": {"total": {"american": "o140.5"}, "over": {"american": "EVEN"}, "under": {"american": "-120"}},
          "homeTeamOdds": {"open": {"pointSpread": {"american": "EVEN"}}}}
    assert E._snap(it, "open") == {"total": 140.5, "over": 100.0, "under": -120.0, "home_spread": 0.0}


def test_a_final_that_differs_by_a_point_is_still_the_same_game():
    g = game(1, "Oregon Ducks", "Southern Jaguars", 100, 84)
    assert E._same_game(sbr_row(7, "Oregon Ducks", "Southern University Jaguars", 100, 85, 150.5), g)
    assert not E._same_game(sbr_row(7, "Oregon Ducks", "Idaho Vandals", 100, 85, 150.5), g)


def test_midnight_game_that_sbr_files_under_the_next_day_is_not_added_twice(dirs):
    write(dirs, [game(1, "Hawai'i Rainbow Warriors", "Alabama State Hornets", 79, 67)], [])
    page = {"pageProps": {"oddsTables": [{"oddsTableModel": {"gameRows": [
        sbr_row(77, "Hawai'i Rainbow Warriors", "Alabama State Hornets", 79, 67, 140.5)]}}]}}
    (dirs / "sbr" / "totals" / "2026-12-22.json").write_text(json.dumps(page))
    E.merge("2026-12-21", "2026-12-21")
    assert rows(dirs) == []


def test_sbr_row_stuck_mid_game_gives_way_to_the_final(dirs):
    write(dirs, [game(1, "Dartmouth Big Green", "Stonehill Skyhawks", 55, 47)],
          [sbr_row(77, "Dartmouth Big Green", "Stonehill Skyhawks", 52, 47, 131.5, "00:08 2nd")])
    E.merge("2026-12-21", "2026-12-21")
    assert [(r["gameView"]["gameId"], r["gameView"]["homeTeamScore"]) for r in rows(dirs)] == [(E.ID0 + 1, 55)]
