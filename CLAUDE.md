# Notes for Claude

## Daily NCAAB picks

- Production rule: best 5 straight bets a day (locked v3 engine, model probability >= 53% at the
  opening total) plus the day's 2.5+ parlay. Build them with
  `python scripts/recent_picks.py --today <date> --days 0 --out reports/picks_<date>.json`.
  A replay of past days (each day rebuilt from data before it) is the same script with `--days N`.
- Refresh the season's data first:
  `python -c "import sys; sys.path.insert(0, 'scripts'); from predict_cards import update_history; update_history('<date>')"`.
  It skips any saved day older than yesterday, so a day's file saved before its games finished stays
  stale: move `data/raw/sbr_live/ncaab/{totals,spread}/<day>.json` for such days aside before refreshing, and put
  them back if the new copy has no games (on 22 Dec 2026 it had none, and the Dec 4-5 openers were lost).
  Finished games are `Final...` and, rarely, `End`.
- An empty card can mean a blank odds feed, not "no picks". SBR returned pages with no games for Dec 4-15 and Dec 22,
  2026. Check that today's and recent days' files have rows (`sbr_live._rows(path)`); remove blank ones so they are
  retried. Fallback used that day: ESPN's scoreboard API (finals, today's DraftKings open and current lines) and its
  event odds API (past openers). DraftKings' opener was 0.6 points from SBR's median on average (56 games).
  On 24 Dec 2026 SBR had games again for Dec 22-23 (86 and 11), but Dec 5, 9 and 14 were still blank.
- No college games Dec 24-26, 2026 (back Dec 27 with 4, Dec 28 with 36). On such a day say there are no model picks, then,
  if a top 5 is still wanted, give the biggest market favorites, labelled as such, with how often all five win.
- `data/raw` and `data/processed` are gitignored. In a fresh container run `pip install -r requirements.txt`,
  `python -m data.ncaab_ingest`, then `python -m data.sbr_live fetch` (about an hour at one request a
  second; run it on its own, not in parallel), then the refresh above.

## Parlays to a target payout (on request)

- Take the day's top 2-3 picks by probability at the **opener** and move each line until the combined price reaches
  the target. Every leg must be priced at the same book.
- Chance of landing at the closing number, 2011-26 (`reports/parlay_target_check.md`): 2x 51%, 2.5x 42%, 3x 37%,
  5x 22-23% (25-29% at the opening numbers). Tell the user that a 5x lands about once in 4-5 tries.
- Do not re-rank legs by the model's probability at the current number: 5x then landed 18-22%. And do not add a game
  because the model disagrees with a line that has moved a lot: it does not see the news behind the move. In 2021-26,
  betting back toward the opener after a 5+ point move, with no pick at the opener, won 42% (430 games).
- Favorites in leagues the model does not cover: check that the game still matters to the team before giving the pick.
  On 22 Dec 2026 two 95-96% favorites lost, one of them (Kolossos) already qualified from its group.
  Tables with average margins: `booscore.com/zh/league/china-nbl-221` and `/wcba-220` (China), `druga.aba-liga.com/standings/`
  (ABA 2). The WCBA plays the same pair twice in a row on one court, so check the first result.

## Line moves (the user's standing preference)

- Choose picks at the **opener**. Never drop or discount a pick because the line moved after the open:
  if it was >= 53% at the opener, show it, including when the line has since moved toward our side.
- With each pick show the opener, the best current line and price, how far the line moved toward (+)
  or against (-) our side, and the model's probability at the current number
  (`scripts/recent_picks.py` does this). Let the user decide whether to take the moved number.
  "Line now" leaves out books whose feed is not updating (current = opener in 80%+ of the day's games;
  BetRivers and Hard Rock on 5 Dec 2026).
- Context for that decision: `reports/line_move_check.md` (2011-26). Picks whose line moved toward us
  won about 60% at the opener and 53-55% at the closing number (about break-even to +4% at -110), more
  than the engine's own figure at the moved number.
