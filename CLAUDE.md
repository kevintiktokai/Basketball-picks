# Notes for Claude

## Daily NCAAB picks

- Production rule: best 5 straight bets a day (locked v3 engine, model probability >= 53% at the
  opening total) plus the day's 2.5+ parlay. Build them with
  `python scripts/recent_picks.py --today <date> --days 0 --out reports/picks_<date>.json`.
  A replay of past days (each day rebuilt from data before it) is the same script with `--days N`.
- Refresh the season's data first:
  `python -c "import sys; sys.path.insert(0, 'scripts'); from predict_cards import update_history; update_history('<date>')"`.
  It skips any saved day older than yesterday, so a day's file saved before its games finished stays
  stale: delete `data/raw/sbr_live/ncaab/{totals,spread}/<day>.json` for such days before refreshing.
  Finished games are `Final...` and, rarely, `End`.
- `data/raw` and `data/processed` are gitignored. In a fresh container run `pip install -r requirements.txt`,
  `python -m data.ncaab_ingest`, then `python -m data.sbr_live fetch` (about an hour at one request a
  second; run it on its own, not in parallel), then the refresh above.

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
