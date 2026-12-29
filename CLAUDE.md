# Notes for Claude

## Daily NCAAB picks

- Production rule: best 5 straight bets a day (locked v3 engine, model probability >= 53% at the
  opening total) plus the day's 2.5+ parlay. Build them with
  `python scripts/recent_picks.py --today <date> --days 0 --out reports/picks_<date>.json`.
  A replay of past days (each day rebuilt from data before it) is the same script with `--days N`.
- Refresh the season's data first. SBR, the old odds source, returned empty pages for almost every day, past seasons
  included, on 29 Dec 2026, so ESPN fills in (`data/espn_fill.py`: finals, plus one book's opening and last total,
  DraftKings this season; SBR rows that have openers are kept):
  `python -m data.espn_fill fetch 2026-11-01 <date>` (finished days are cached), then `python -m data.espn_fill merge
  2026-11-01 <date>`, then `python -c "from data import sbr_live; sbr_live.parse()"`, then `python -m data.oddsapi ncaab`
  (current totals at up to 9 US books, 1 of 500 monthly credits). Do not run `predict_cards.update_history` while SBR is
  blank: it writes the empty pages over the filled days.
- ESPN openers against SBR's on 69 picks of 16-30 Nov 2026: 0.7 points apart on average. The engine rebuilt on them gave
  the same side on 79 of 80 recorded picks; where the openers agreed, its probability was 1.3 points off on average.
  ESPN has no openers for 2021-23, so those two seasons only feed the ratings.
- A replayed day is what the rule would have picked, not a card that was given to the user: say which is which.
- No college games Dec 24-26, 2026 (back Dec 27 with 4, Dec 28 with 36). On such a day say there are no model picks, then,
  if a top 5 is still wanted, give the biggest market favorites, labelled as such, with how often all five win.
- `data/raw` and `data/processed` are gitignored. In a fresh container run `pip install -r requirements.txt` and
  `python -m data.ncaab_ingest`, then fetch and merge each season from ESPN (Nov 1 to Apr 10; `--no-odds` for 2021-22 and
  2022-23; about 10 minutes with three seasons at a time), then the refresh above. The first feature build is slow in
  one process; split by season over 4 processes (each part with the season before it, then `features.store.adopt`) it
  took 2.5 minutes.

## Parlays to a target payout (on request)

- Take the day's top 2-3 picks by probability at the **opener** and move each line until the combined price reaches
  the target. Every leg must be priced at the same book. The card's own 2.5+ parlay uses estimated prices from the open:
  once the lines have moved, its legs may not be on offer, so price the parlay on real alternate lines
  (The Odds API, `alternate_totals`, 1 credit a game).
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
