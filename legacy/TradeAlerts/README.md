# TradeAlerts

A .NET 8 console app for intraday **option alerts** on NIFTY, SENSEX and NSE F&O stocks, built on
Zerodha Kite Connect. It prints each trade idea in a box with a beep, follows it as a paper trade until
target, stop or time exit, and prints the exit too. **It never places orders**; you trade in Kite yourself.

| Phase | What is in this build |
| --- | --- |
| 0 Recorder | Daily Kite login, instrument list, 1-minute bars of indices, VIX, all F&O stocks and option strikes near the spot, saved to SQLite |
| 1 Live core | History download, VWAP, opening range, relative volume by time of day, market breadth, Black-Scholes IV/delta/theta, boxed alerts with beeps |
| 2 Strategies + backtest | I1 and R1 alerts; backtester that replays history through the same strategy code, with costs, slippage and an in/out-of-sample split |
| 3 Paper trading | Every alert is journalled and tracked to its exit; `mark`, `alerts` and `report` compare live results with the backtest |
| 4 More strategies | I2 credit spread and I3 expiry-day butterfly, live and in backtests |
| 5 Auto-execution | Not active. `Execution/IOrderRouter.cs` is the hook; it needs a static IP, an exchange Algo-ID through Zerodha and passing Phase 3 first |

## The strategies

| ID | Name | When | What the alert says |
| --- | --- | --- | --- |
| IX | Every-day NIFTY / SENSEX option buying (v10, from the 2-year study) | NIFTY and SENSEX | **Breadth thrust** (NIFTY + SENSEX, 10:00-10:15): at least 65% of F&O stocks up and the index up 0.2%+ since 09:15 -> BUY CALL (35% / -0.2% -> BUY PUT); study ~69-72% won. **30-minute breakout** (NIFTY only, 09:45-13:00): 1-minute close 0.1% beyond the 09:15-09:44 range, exit if it closes 0.25% back inside; study ~64% won. Nearest weekly expiry, delta 0.50-0.65, stop -25%, trailing stop in 10% steps, out by 15:00. NIFTY alerts on about 78% of days |
| I1 | Expiry-day opening-range breakout - **off** (replaced by IX) | NIFTY/SENSEX | `Strategies.I1.Enabled` turns it back on |
| R1 | Early momentum - **the main strategy** (v8 rules from the 2-year study) | F&O stocks, decision at 10:15, then every minute until 10:45 | Stock up (down) 2.5%+, beyond yesterday's high (low), volume **4x** usual for the time, within 0.5% of the day's extreme, **at least 75% of F&O stocks up** for calls (at most 25% for puts), an option with delta 0.55-0.65 and spread up to 1.5%. Strongest first, up to 4 a day (about 0.6 a day on average; many days none). Stop -22%; **step trailing stop**: at +10% the stop goes to +4%, at +20% to +14%, and so on (MOVE STOP boxes). Out by 15:00. 2-year study: ~67% of alerts made money |
| R1 grade B / watch | Extra stock alert on days without a grade-A alert (v9) | F&O stocks, 10:15-11:00 / 11:00-11:15 | **Grade B**: one stock up (down) 3%+ on 3.5x volume with breadth 60% (40%), trailing stop in 8% steps - 2-year study ~66% won, profitable. **WATCH ONLY**: if still nothing by 11:00, the best remaining mover (2%+, 2x volume) - ~54% won but lost on average, for watching or paper only. Together A+B alerted on 64% of days and in 103 of 106 weeks; with the watch pick, 96% of days |
| I2 | Credit spread - **off** (it sells options) | NIFTY/SENSEX | Kept in the code; `Strategies.I2.Enabled` turns it back on |
| I3 | Expiry-day butterfly - **off** (it has sold legs) | NIFTY/SENSEX | Kept in the code; `Strategies.I3.Enabled` turns it back on |

Every number above is a setting in `appsettings.json` (section `Strategies`). They are starting points to
test in the backtest, not proven values.

## Getting started (once)

1. **Kite Connect app** (paid "Connect" plan, needed for market data): https://developers.kite.trade →
   *My apps* → create an app. Set its **Redirect URL** to:

   ```
   http://127.0.0.1:5005/kite
   ```

   With this, each morning you only log in to Zerodha in the browser; the app receives the login itself.
   (Any other redirect URL also works, but then you paste the browser address into the window.)
2. **.NET 8 SDK**: check `dotnet --list-sdks`; install from https://dotnet.microsoft.com/download/dotnet/8.0 if needed.
3. **Start it**: double-click `Start-TradeAlerts.bat` (or run `dotnet run -c Release` in this folder).
   The first start asks for your Kite API key and secret and saves them to
   `Documents\TradeAlerts\appsettings.local.json`. Keep that file private.

That's all. The window stays open and the app runs on its own from then on.

## What the app does by itself

| When | What happens |
| --- | --- |
| First start (any day) | Moves data from an older version into `Documents\TradeAlerts`, Kite login, today's contracts, 150 days of 1-minute history (a few minutes, once), first backtest and the R1 rule comparison |
| Each trading day, 08:30 | Three rising beeps and the Zerodha login opens in your browser. Log in; that's your only daily step |
| 08:30 - 09:14 | Refreshes contracts and recent history, loads yesterday's levels and volume profiles |
| 09:14 - 15:31 | Alerts in the window with beeps (two high = BUY CALL, two low = BUY PUT, three = spread/butterfly, one long = EXIT), and records all data |
| After the close | Adds the day to history, prints the day summary (alerts and outcomes, 20-day paper-vs-backtest report, recording check, latest backtest and R1 comparison) and saves it to `reports\day_yyyy-MM-dd.txt`. Re-runs the backtest and comparison once a week |
| Between sessions | Waits for the next trading day (weekends and holidays skipped). Keeps the PC from sleeping; the screen can still turn off |

If the app is restarted during the day, open alerts are restored and the same idea is not alerted twice.
If something fails (network, Kite), it says so and retries after two minutes.

The window shows only alerts, MOVE STOP and EXIT boxes, the 15-minute "I1: no alert - why" notes, R1's
10:15 decision ("alerted the strongest 3: ..., not alerted: ...") and warnings. Connection details go to the
log file (`logs\tradealerts_yyyy-MM-dd.log`); the window title shows the live status, last data time and
alert counts. If the PC sleeps or data stops for a while, a yellow warning is printed and alerts that were
open during the gap are marked unreliable and left out of the results.

While it runs, type into the window at any time:

```
mark 12 taken      record that you traded alert #12 (or: mark 12 skipped)
alerts             today's alerts and their paper outcomes (alerts --full for the full text)
report             paper results for the last 20 days vs the backtest
results            the last saved backtest and R1 comparison tables
backtest, compare  re-run them now (only outside 09:00-15:45)
```

To check the build before trusting it, you can run `dotnet run -- selftest` once: it runs R1 on a made-up
session and prints a sample BUY CALL and EXIT alert.

To start it automatically with Windows: press Win+R, type `shell:startup`, and put a shortcut to
`Start-TradeAlerts.bat` in that folder.

## Backtesting

```
dotnet run -- backtest                              # all strategies, last 90 days
dotnet run -- backtest --strategy R1 --from 2026-06-01 --to 2026-11-06
dotnet run -- backtest --strategy I1,I2
```

It prints, per strategy, trades, win rate, average win and loss, expectancy per trade (rupees per lot,
after costs and slippage), return per trade, profit factor, total and maximum drawdown, for all, in-sample
(first 70% of days) and out-of-sample (last 30%). A CSV of every trade goes to `Documents\TradeAlerts\backtests\`.

**How option prices are found in a backtest:**

- Days the recorder ran (from Phase 0 onwards): real recorded option prices, bid/ask and OI.
- Earlier days: Kite has no expired-option history, so prices are modelled with Black-Scholes, using India
  VIX as the volatility for indices and recent realised volatility × 1.2 for stocks, plus a 1% spread.
  OI confirmation is skipped on these days. Treat these results as approximate.
- Backtests start no earlier than 1 Sep 2025, when expiry weekdays changed.

Exits are checked at each minute's close, so intraminute spikes are not seen. Lot sizes and strike steps
are today's. Costs (`Costs` section) use typical Zerodha rates; check them with Zerodha's brokerage calculator.

## Rule comparison

`compare` backtests R1 and I1 on the same days under several rule sets and prints one table for each.
R1: the old rules, v5 (decided once at 10:15), then the v6 default (keep checking until 10:45, spread up to
1.5%) and one change at a time from it (top 3, volume 3x, breadth 60/40, until 11:00, first-come, skip at the
day high, stop to entry at +15%). I1: every day vs expiry day only, and the range-exit buffer (none, 0.1%,
0.2%, no range exit). Per rule set it shows alerts per day, how they ended, win rate, rupees per lot after
costs, drawdown, the win rate in the first 70% and last 30% of days, and Hit+12%. Days with real recorded
option prices are shown separately. It runs by itself after the close on the first day of a new version
(about 30-40 minutes) and weekly after that, and is saved to `reports\r1_compare_*.txt`.

## Long-history study

`Start-Study.bat` (or `dotnet run -c Release -- study --days 730`) downloads about 2 years of 1-minute
history for every F&O stock and the indices straight from Kite and writes a compact research file
(`reports\study_*.zip`) - nothing is added to the database. It keeps the full 1-minute path of every
stock-day that moved 1.5%+ with 1.5x volume between 10:00 and 11:00, market breadth per minute, lot sizes
and the app's live alerts. That file is used to test rule changes on ~500 trading days instead of ~60.
It takes about 30-40 minutes and can run while the normal window is open (it only reads the database).

## Staying reliable

- Only one copy runs at a time; a second start says "already running" and closes.
- If the internet or Kite drops, the window title shows NO INTERNET and it retries every 30 seconds.
- Clicking inside the window no longer pauses the program (QuickEdit is turned off).
- Free disk space is checked at every start and each morning; below 10 GB a yellow warning is printed.
  The recorder adds roughly 250 MB a day to `tradealerts.db`.
- Keep the lid open and the charger in; sleep stops the data (the app warns and marks affected alerts).

## Phase gates

| Gate | Check |
| --- | --- |
| Phase 0 | `check` prints "Phase 0 gate: PASS" after one full session |
| Phase 2 | `backtest` shows positive expectancy after costs, also out-of-sample; for R1 and I1 a win rate above about 42% |
| Phase 3 | 4 weeks and 40+ alerts per strategy, with `report` showing live returns "INSIDE band" |

## Individual commands (optional)

| Command | What it does |
| --- | --- |
| (no command) | Automatic mode: everything above, every trading day |
| `run` | One session of alerts + recording. `--now` starts immediately until Ctrl+C |
| `record` | Recording only, no alerts. `--now` as above |
| `alerts [yyyy-MM-dd]` | A day's alerts and outcomes; `--full` shows the full alert text |
| `mark <id> taken\|skipped` | Record whether you traded an alert |
| `report` | Paper results vs backtest. `--days N` or `--from/--to yyyy-MM-dd` |
| `history` | Download 1-minute history (`--days N`, default 150) |
| `backtest` | `--strategy`, `--from`, `--to` |
| `compare` | R1 old rules vs each change (`--from`, `--to`) |
| `login` | Force a fresh Kite login |
| `instruments` | Re-download today's instruments; shows lot sizes and expiries |
| `check [yyyy-MM-dd]` | Recording coverage report |
| `selftest` | Offline checks and a sample alert |

## Data

Everything is in `Documents\TradeAlerts` whichever folder the program runs from:
`tradealerts.db` (SQLite), `logs\`, `reports\` (day summaries, comparisons) and `backtests\` (trade CSVs).
`Storage.DatabasePath` in `appsettings.json` can point elsewhere. Tables:

| Table | Contents |
| --- | --- |
| `alerts` | Every alert, its legs, target/stop, exit, paper P&L, net P&L after costs, taken/skipped |
| `minute_bars` | Recorded 1-minute bars (indices, VIX, stocks, options) with OI and best bid/ask |
| `hist_candles` | Downloaded 1-minute history (indices, VIX, F&O stocks) |
| `instruments` | Each day's instrument list |
| `subscriptions`, `recorder_runs`, `settings` | Recording bookkeeping and the day's Kite token |

## Holidays

`Market.Holidays` in `appsettings.json` lists exchange holidays (Nov-Dec 2026 included). Add 2027 dates
when NSE publishes them; expiries and "trading days to expiry" depend on this list.

## Project layout

```
Program.cs                    commands and self-test
App/                          automatic mode, setup wizard, keep-awake, shared workflows
Config/AppSettings.cs         all settings
Core/Models.cs                Instrument, Tick, MinuteBar, Candle
Kite/                         REST client (session, instruments, quotes, history), login, tick decoder, WebSockets
Data/                         SQLite: instruments, bars, history, alerts
History/HistoryService.cs     incremental 1-minute history download
Market/                       option math, trading calendar, underlying state (VWAP, range, relative volume)
Strategies/                   I1, R1, I2, I3, shared option picking, signal model
Engine/                       paper positions and exits, cost model
Alerts/AlertPrinter.cs        boxed console alerts and beeps
Live/LiveEngine.cs            live alerts on top of the recorder
Backtest/                     backtest engine, market view, metrics and live report
Recorder/                     what to record, minute bars, session loop
Execution/IOrderRouter.cs     Phase 5 hook (inactive)
```
