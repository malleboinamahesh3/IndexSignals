# IndexSignals – project notes (keep this file; give it to Claude in any new chat)

Last updated: 02-Dec-2026

## What it is
- Alerts-only app for NIFTY and SENSEX option buying (never places orders). Python, Telegram + web dashboard (http://127.0.0.1:8765).
- Folder: C:\Users\HP\Documents\IndexSignals (code in app\indexsignals, private Python in .venv).
- GitHub: https://github.com/malleboinamahesh3/IndexSignals (code, research, records; README.md = install on any Windows PC).
- TradeAlerts (C# app for stock options, C:\Users\HP\Documents\TradeAlerts) stays separate. IndexSignals reuses its Kite keys
  (appsettings.local.json) and shares the daily Kite login token (tradealerts.db + indexsignals.db). Login once a day in either app.
- Private: Kite API key/secret, Telegram bot token (settings.local.json). Never share them.

## Status
- Phase 1 Kite data + indicators (matched Kite chart) – DONE
- Phase 2 Strategies as plug-ins + 5-year backtest (matched study) – DONE
- Phase 3 Live engine: alerts with ATM + 1-step ITM strikes, trailing stops, exits 15:15, paper trades, Telegram – DONE
- Phase 4 Dashboard (Today, Strategies, Backtest, Chart, Settings) – DONE
- Auto start 09:00 Mon–Fri (Enable-AutoStart.bat / Disable-AutoStart.bat), skips weekends, stops on holidays, single instance – DONE
- Phase 5 Forward test – STARTS 30-Nov-2026, run 3–4 weeks, then review with Claude:
  compare live vs backtest, promote paper → live (40+ trades, 65%+ wins, positive average), demote weak live ones,
  check modelled option prices vs real.

## Changes after day 1 (30-Nov)
- Day 1: 3 real alerts, all won (+Rs 3,898 ITM/lot). It was NOT a trend day by the rule (NIFTY max 0.63x, SENSEX 0.72x);
  the gain came from the gap and the 15:29 closing print. Dashboard trend-day label fixed to use 09:15-15:14 only.
- Since Aug 2026 Kite index price freezes 15:15-15:29 (closing session); the closing jump is unpredictable -> no alerts after 15:15 (user agreed).
- Paper test running (dashboard only, Telegram unchanged): Fib 1.272 extension of the day's swing as target; once reached,
  test stop keeps 85% of best profit. 5-yr backtest: Rs 276 vs 273/trade. Review after 2-3 weeks in Strategies tab.
- Kept: move measured from the open (from prev close tested worse); NIFTY A2 stays paper; SENSEX lot is 25 live.

## Budget options (added 01-Dec, in Telegram with every real alert)
- User has low capital (~Rs 20k). Each real alert also shows 2 NIFTY budget strikes in price bands Rs100-150 and Rs50-100 (nearest to ATM inside the band, liquid:
  spread <=5%, OI>0). SENSEX alerts use NIFTY strikes (they move together). One budget trade per direction at a time.
- Own exits: stop -30%, trail at +10% -> +4%, every +10%. Also closed by strategy exit / index stop / 15:15. Dashboard Strategies tab shows results.
- 5-yr model test: NIFTY <=50: 70% win, ~Rs2.8k/lot, 2.6% return on cost; <=100: 70% win, ~Rs5.5k/lot, 3.3%; ATM 3.4%.
  <=Rs25 and SENSEX cheap strikes lose. Settings key "budget": {"bands":[[100,150],[50,100]],"exit":[30,10,6],"enabled":true}.
- Platform strategies reviewed (Finest Capital Research): SMA 9/21, EMA 9/21+RSI, MACD, MACD+Supertrend all lose for option buying
  (5-yr). Short straddle looks good in the model but needs a live paper test. User will review the platform again.

## 01-Dec fixes (installed 15:46)
- Auto start now stops yesterday's app via the process on port 8765 (Windows Terminal ignores window-title kill).
- App stores Kite daily candles (official closes, table bars_day) at start; dashboard change uses the official previous close (matches Groww).
- Setting engine.use_official_close (default false): strategies' prev close/gap/pivots from official close. TO DO: compare both on
  days since Aug-2026 once bars_day is filled (after the 02-Dec start), then decide.

## One-time steps for the user
1. Setup-IndexSignals.bat (adds flask)  2. Setup-Telegram.bat  3. Enable-AutoStart.bat
Daily: just log in to Kite when the page opens. Laptop on and signed in to Windows by 09:00.

## Decisions made by the user
- Real Telegram alerts only for high-confidence strategies; others run as paper (dashboard only), promoted later by results.
- Every alert gives ATM and ITM strike. One real trade per index and direction; other agreeing strategies = "also agrees" note.
- No daily pause by default (Settings can pause after N stop-outs, e.g. 5). Max option spread 5%.
- N3 sends one alert, labelled STRONG when RSI > 70, normal when 60–70.
- New strategies must be easy to add: drop a file in app\indexsignals\strategies\ (auto-discovered).

## Strategies
Real alerts (5-year win %): N7 NR4 expansion 77–78, N9 Extended trend 75–77, N8 80-20 day + open at extreme 76,
N5 Mid-day trend 75–77, N2R Trend day + RSI 60 72–75, N3 Momentum burst 71, A4 Supertrend 7,3 15-min (SENSEX) 70,
A1 Oops reversal 68–70, A2 DD Nifty 4-indicator (SENSEX) 67, A3 Gap play (NIFTY, needs app running by 09:20) 65,
A5 Heikin Ashi Keltner + 15-min Supertrend 62–63.
Paper: N1, N4, N6, A2 NIFTY, B1 Camarilla, B2 ORB30, B4 Noise area, P1 Keltner 2.5, P2 HA EMA 9/21, P3 user's EMA-RSI-SAR-MACD.

## Key findings from the research
- 332 YouTube strategy transcripts + external sources + own search, all tested on 5 years (Dec 2021 – Nov 2026).
- Random option buying loses (about −₹120/trade). The edge is on TREND DAYS: index moved > 0.75 × its 20-day average
  daily range from the open, in one direction. Most real alerts come on trend days, usually 11:00–13:00. Sideways days: usually no alert.
- Strength beats pullbacks. Realistic ceiling ≈ 72–78% win. Complex 4-condition filters overfit.
- Late start is OK: the app downloads today's candles; set-ups before start are not alerted.
  Kept if started at 10:00 ≈ 76% of alerts / 89% of profit; 11:00 ≈ 61% / 72%. A3 needs start by 09:20.
- Exits: premium stop (usually 20%) + step trail (e.g. 8/5), strategy's own exit, index stop, time exit 15:15.
- Lots: NIFTY 65, SENSEX 20. Option prices in backtests are modelled (Black-Scholes on VIX), so treat as estimates.

## Full report
"5-Year Strategy Backtest — NIFTY, SENSEX & Stock Options": https://claude.ai/artifact/ET6ywBkvAALYQYecsiY73a

## Stock options module (decided 01-Dec evening) - research on full 5-yr data (218 F&O stocks, 1,240 days, 1-min)
- Data: Documents\IndexSignals\stocks\*.npz (Download-StockHistory.bat, resumable). Validation: R1A on full data 61.4% vs study 62.2%.
- REAL: S-R1A extended 09:30-10:45: up/down 2.5%+, beyond prev high/low, 4x usual volume, within 0.5% of day extreme,
  breadth >=75% (<=25%), NIFTY >=0.3% same way; up to 4/day strongest first; stop -22%, trail +10 -> +4 every 10%; out 15:00.
  5 yrs: 1,060 trades, 64.5% win, Rs ~444/lot avg, alerts on ~35% of days.
- PAPER: R1B (+NIFTY) and Gap&Go (gap 2.5%+, 3x volume, break of 15-min range) - ~58-60% win, not proven beyond R1A.
- DROPPED: R1 Watch, v6 loose rules, ORB 5/15-min stocks-in-play (loses after costs), afternoon continuation (48%),
  second-leg pullback, trend-day leader, open-at-low filter.
- Strikes: main = nearest-to-ATM with 1-lot cost <= Rs 20,000 budget (else proven strike + 'above budget');
  runner = ~2 OTM, lot cost ~Rs 5-10k, own exit stop -30%, trail +20/+10, labelled high risk; no strike < Rs 5k/lot;
  liquidity: spread <=2%, OI>0, traded today. All settings.
- Index section adds IX breadth thrust (real, NIFTY 66.5%, SENSEX 69.6%).
- One app (Python), Index | Stocks switch, Telegram labels; smaller recorder; TradeAlerts retired after 1-2 weeks side by side.

## Build 01/02-Dec: stock section (S1+S2+S5) - code in app\indexsignals
- stocks_live.py: one Kite quote call for all ~218 F&O stocks every 4 s; official prev close from quote; volume vs usual
  (20-day cumulative-volume profile per minute); breadth = % stocks above prev close; first-15-min range.
- stock_strategies.py: S-R1A (real), S-R1B (paper), S-GAP (paper). stock_engine.py: strike picker (main within budget,
  runner 2-6 OTM Rs5-10k), exits, Telegram '📈 STOCK', ledger tables stock_trades / stock_bars / stock_breadth (recorder).
- Starts in a background thread at 09:00 (history top-up ~1-2 min); index alerts never wait for it.
- strategies/ix_breadth.py: IX breadth thrust (index, real both). Backtest on stored breadth: NIFTY 66.7%, SENSEX 70.1%.
- Dashboard: Index | Stocks switch; Settings: stock budget per lot, runner on/off. Index alerts now start with '🔷 INDEX'.
- Validation: live engine replay of 12-Nov, 23-Nov, 30-Nov gave exactly the research's R1A stocks.

## Scalping section (added 02-Dec evening) - PAPER ONLY, dashboard tab '⚡ Scalping'
- Research: SEBI 91% of F&O traders lose; Taiwan day-trader study: 13-15% profitable after costs, <1% persistently.
  5-yr 1-min tests: VWAP+MACD, Bollinger+RSI, Supertrend 3-min, EMA 9/21 cross (+5% target) all lose after costs.
- SC1 trend-day pullback (1-min dip to EMA20, back through EMA9, day move >=0.75x range): 64.5% won, +Rs204-254 (app model)
- SC2 trend-day 15-min breakout: 62% won, +Rs215-291. Exits stop -20%, trail 10/6, one trade at a time per index.
- SC3 benchmark = Finest platform 'EMA crossover with RSI' (RSI <70 calls / >30 puts, +5% target, -20% stop): 67.8% won
  but -Rs308-327/trade, 0/6 years. SC3M = RSI as momentum (>70 CE, <30 PE): rare, also loses in model.
- Promotion to real Telegram alerts only after 40+ trades with 60%+ won AND positive profit on real prices.
- User's Finest account exits fast because of rupee trailing settings (Trailing Start 1000 / Gap 500 at 100 qty);
  another client with the same strategy held to +29-32% on 02-Dec.

## GitHub + portability (02-Dec evening)
- Repo layout: app\ (code), records\ (daily CSV backup, auto-pushed after market close), research\ (scripts + dev-tests),
  legacy\TradeAlerts\ (C# source v10), README.md (install for anyone), PROJECT_NOTES.md.
- Never committed (.gitignore): settings.local.json (Kite key/secret, Telegram token), *.db (Kite login), .venv, stocks\, logs, reports.
- App reads only its own folder (INDEXSIGNALS_HOME overrides). Kite keys: settings.local.json via Setup-Kite.bat; on this laptop they
  were copied once from TradeAlerts automatically. TradeAlerts login sharing stays optional.
- New PC / other user: Setup-IndexSignals.bat (any Python 3.10+), Setup-Kite.bat (own Kite Connect app, redirect
  http://127.0.0.1:5005/kite), Setup-Telegram.bat. Stocks section downloads 40 days of history itself on first run.
- Backup: after the day summary the app writes records\YYYY\DATE\*.csv and pushes (Backup-Now.bat by hand).
  Link-GitHub.bat links an existing folder; Update-IndexSignals.bat pulls new code.
- Too big for git: stock history (re-download with Download-StockHistory.bat), TradeAlerts DB 5.8 GB (copy to an external drive).
- Sync rule (from 02-Dec): the LAPTOP is the master copy. Claude writes changes to the laptop folder; the app's daily backup
  (after the day summary, or Backup-Now.bat) commits everything changed (git add -A) and pushes. Claude does not push code
  to GitHub directly (avoids conflicts). GitHub never changes the laptop by itself; Update-IndexSignals.bat pulls on request.

## Automatic orders (built 03-Dec, test phase) - app\indexsignals\autotrade.py
- Goal (user): test auto order placing/closing on scalps only, 1 lot; losses acceptable, functionality first.
- Rules researched: static IP mandatory for API orders (register in Kite developer console > Profile > IP Whitelist,
  change max once a week); <10 orders/sec needs no algo registration; MARKET orders need market_protection;
  SL-M not allowed for options / on BSE -> stop is SL-limit; 25 modifications per order -> stop order renewed at 20;
  Kite Connect Rs500/month already includes orders. Static IP: user's ISP (requested 03-Dec, ~72 h).
- Modes off / shadow / live (settings "auto"). Default shadow: same state machine on a simulated exchange with live prices.
- Live flow: BUY LIMIT at ask(+0.5%), wait 10 s, re-price once, else cancel (missed) -> on fill SL-limit SELL at -20%
  (limit 5% under trigger) -> trail = strategy rule on own fill (at +10% stop +4%, every +10%) via modify ->
  exit (target / alert's strategy exit / index stop / 15:15 / STOP button): cancel stop, wait for CANCELLED (never sell twice),
  SELL LIMIT at bid, re-price -1%/-2%, last resort MARKET with protection 10%. Stop triggered but limit not filled in 6 s
  -> exit at bid. Network error on place -> look up order by tag before anything else.
- Limits: 1 lot (hard), one position at a time, SC1+SC2, NIFTY, daily loss Rs2,000, 6 trades/day, premium Rs15,000/lot,
  no entry after 15:05. Any rejection -> halted for the day (open position still closed). Restart in live mode -> an
  open auto MIS position (tagged IS...) is closed. IP checked before each entry (api.ipify.org vs settings auto.static_ip).
- Records: tables auto_positions, auto_orders; dashboard Scalping page panel + STOP button; Telegram in live mode.
- Tests: research\dev-tests\test_autotrade.py - 20 scenario checks (fills, missed, target, race with stop, rejection,
  stop rejected, partial fill, network error, 25-mod cap, loss limit, kill switch, gap through stop, no IP, CANCEL PENDING,
  MODIFY PENDING) all pass; 23-Oct replay in shadow: 6 auto trades, index alerts unchanged (10 / 7 won / +Rs1,911).
- Also added 03-Dec: morning check on Telegram at ~09:17 (Kite prices, candles, stocks loaded, auto mode / IP).
- NEXT: when static IP arrives -> user registers it -> settings auto.static_ip + mode live -> first live day watched.

## "Take order" buttons on real index alerts (built 03-Dec night) - user's decisions
- Each option line (ATM, ITM, budget Rs100-150, Rs50-100) of a REAL index alert has its own Take order button (dashboard Today tab).
- Trail = option A: the strategy's tested rule from the user's own fill (index legs stop/step/gap of the strategy; budget legs 30/10/6).
- Manual positions ALSO close on the alert's own index stop / strategy exit / 15:15 (user: yes). The alert's premium stop/trail
  exits are not copied (the position has its own from its own fill). Close order / Close all my orders / cancel a pending buy.
- No capital limit (user decides); a rejection (funds) is only reported, no halt. Several manual positions at once.
  Lots per click: setting auto.manual_lots (default 1, max 10). Confirmation warns when price moved >= 10% since the alert.
- Disabled when: mode off, alert closed, after 15:05, STOP pressed / halted. Scalp daily loss limit does not block buttons.
- Restart in live mode now RESUMES an open position (keeps its exchange stop, trail 10/6, out by 15:15) instead of closing it.
- Tests: research\dev-tests\test_manual_orders.py (23 checks) + test_autotrade.py (20) pass; tests\replay_clicks.py replays a
  day clicking every line through the dashboard API.
- NEXT: Telegram buttons (Take order / Close order from the phone), after the dashboard version is used for a few days.

## 03-Dec: Finest platform trades analysed + SC4 + 🎯 line (research\finest\ = daily log of Finest trades)
- Finest 03-Dec: 8 SENSEX trades, qty 100 (5 lots), 6 won, +Rs14,629. ALL same-day expiry (03-DEC) options, premium Rs200-320
  (ATM to ~2 ITM). Entries AGAINST the latest short move (calls after EMA down-crosses / RSI ~30, puts after up-crosses) =
  mean-reversion fade. Winners exited in 1-5 min (+25..47 pts, ~5 pts below peak = user's rupee trail 1000/500 at qty 100),
  losers held 10-17 min, worst -10%. Two pairs exited the same second -> signal-based exits too.
- 5-yr model test (research\scripts\finest_fade.py): fade or follow of 2/3/5-min EMA crosses, 2-min RSI 60/40, VWAP stretch,
  all days or expiry days, Finest exits or ours: ALL about -1%/trade (SENSEX ~46-50% won, NIFTY ~60% won). No edge in model.
- SC4 (paper scalp): Finest-style fade of the 3-min EMA 9/15 cross, same-day expiry on expiry days, stop -10%, trail 4/2.
  On 03-Dec live data it fires SENSEX PUT 11:12 (Finest: 11:10/11:14).
- 🎯 Rs200-320 line on every REAL index alert: own index, nearest expiry INCLUDING same day, strike nearest ATM inside the
  band (spread <= limit, OI > 0), SENSEX 5 lots (100 qty) / NIFTY 2 lots (130 qty) for Rs30-50k capital, tracked with the
  alert's own stop/trail (comparable with ATM/ITM), own Take order button (qty = those lots). Settings "sweet".
- Also 03-Dec: Resume button (undoes only the STOP button), open tabs reload themselves after app restart/update,
  all Kite requests over IPv4 (whitelist the IPv4 static IP 223.230.2.93 once Airtel confirms it is static).
- User to send the Finest order list daily in December -> research\finest\DATE.csv.

## 03-Dec evening: stop/trail test (research\scripts\stop_test.py, 5 yrs, real-alert strategies, ~5,700 trades)
- now (stop -20%, trail 8/5 etc.): 69% won, Rs321/trade, 39 min hold.  stop -10%: 56% won, Rs193 (-40% profit) -> REJECTED.
  stop -15%: 65%, Rs277.  stop -10% + quick trail 5/2: 63%, Rs156.  stop -20% + quick trail 5/2: 76% won, Rs282, 22 min.
- User decision: quick trail 5/2 ONLY for "Take order" positions (setting auto.manual_trail = [5, 2]); the stop stays the
  alert's (-20% / budget -30%). Alerts, scalps and scalp auto-trades keep their tested rules.
- 03-Dec night: live orders accept 2 registered IPs (Kite whitelist: 122.175.38.165 = static per Airtel, 223.230.2.93 = current;
  remove 223 once Airtel confirms). Settings Save applies immediately (mode off/shadow/live without restart; mode can't change
  while a position is open). Resume undoes STOP.
- 04-Dec fix: a daily-loss stop from SHADOW trades blocked LIVE after switching mode (and a higher limit didn't re-check it) -
  now re-checked on Save. STOP without an open position no longer latches. Laptop IPv4 changed 223.230.2.93 -> 223.230.2.104
  overnight = DYNAMIC: stay in shadow until Airtel's static 122.175.38.165 is active on the line.
- 04-Dec 11:37 FIRST LIVE ORDER reached Kite (BUY 65 NIFTY 25750PE @136.10 = Rs8,847, SC3) - IP/API path works. Rejected:
  "margin required 23,049, available 15,012" (~14k already used elsewhere in the account). Fixes: free-funds check from Kite
  before every order (skip with message), funds rejection no longer halts the day (Resume allowed), dashboard auto panel
  broke on a NaN (missed order without price) -> fixed.
- 04-Dec afternoon (first live day): 2 live auto trades - SC3 25700CE 188.25->150.55 stop (-Rs2,511), SC4 25750PE 130.25->132.55
  (+Rs90, trail 4/2 sold at +1.8% before a run to 140). User could not exit from Kite: the app's pending SL SELL makes a second
  SELL look like a fresh short (Rs1.96L margin) -> app now detects a position closed in Kite (cancels its stop, stops managing,
  never sends another sell); right way to exit in Kite = MODIFY the pending SL order (or the app's Close button).
  Auto rows show Now / Stop / live P&L. Auto-trade trail never tighter than 5/2 (setting auto.auto_trail).
  NOT done: widening the stop -20% -> -25% when "OI looks bullish" - widening stops after entry is a known loss-maker and OI can't be
  back-tested here (no history); instead log OI/PCR at every stop-out and review after ~20 stop-outs.
- 04-Dec 14:35 (user's data check): on REAL prices 3-4 Dec, SC3 19 trades 17 won +Rs9,256/lot; SC1 -4,426, SC2 -5,670, SC4 +11.
  SC3 needs >= ~80-83% wins (+5% target vs -20% stop); live 89% vs model 68% -> keep measuring (40-trade rule).
  Live 12:37 loss was the ENTRY: paper 185.80, live 188.25 (ask+0.5%, 2 s later) -> +5% target missed by < Rs1, then -20%.
  Fixes: buy limit at the ask (entry_buffer_pct 0), target counted from the signal price (never below fill +2.5%),
  auto-trades on NIFTY + SENSEX (SC3 SENSEX 8/8), SC4 row in the results table.
- 04-Dec evening: Finest account got 2 new strategies - 'MACD' (MACD 12/26/9 line x signal, no reversal, 09:15-15:00)
  and 'MACD + Supertrend' (same, Supertrend 10/3 must agree). Also listed: Golden Crossover SMA, EMA crossover with RSI (=SC3).
  5-yr model (research/scripts/macd_study.py, ATM next-expiry): every variant 1/3/5-min, follow/fade, 3 exit sets loses
  ~-0.1% to -1.9%/trade; win% 25-30 with opposite-cross exit, 59-63 with our -20%/trail 5/2, 50-53 with -10%.
  Finest 04-Dec: 6 NIFTY 08DEC PEs (next expiry, ATM-1 ITM, Rs117-145, 4-5 lots), 4 won, -Rs6,529; 10:37 trade -27%
  (-Rs12,220) -> no tight stop. Entries land within ~0-6 min of 1-min MACD crosses, but on 04-Dec AGAINST the cross
  (PE after up-crosses, after +30-40 pt spikes), on 03-Dec WITH it -> mixed; probably several strategies/option charts.
  Our SC4 13:15 25750PE = Finest 13:13 25750PE (same set-up).
  Added SC5 (1-min MACD) and SC6 (MACD+Supertrend) as PAPER scalps with SC3's exits (+5% / -20%) - signal-only comparison.
  Scoreboard 30-Nov..04-Dec (real prices, 1 lot ATM): scalps 43 trades 60% won -Rs5.7k (SC3 21: 76% +6.5k; SC4 12: 42% -3.1k);
  index 98 trades 47% -Rs89k (A1/A3/A5/B1/IX 16 trades all won +16.4k; P3 35 trades 46% -26k; N3/N7 0/8; N2R/N6/P1/A2 <40%).
  Finest 03+04 Dec: 14 trades, 64% won, +Rs8.1k at 4-5 lots.
- 04-Dec night (user): paper and live exits must be identical; scalps trail only, no fixed target. Ladder agreed:
  +5->+3, +8->+5, +10->+8, +15->+13, +20->+18, then every +5% locks level-2 (strategies/base.py trail_level, used by the
  paper engine AND autotrade). SC1/SC2/SC4/SC5/SC6 on the ladder (stop -20%, SC4 -10%). SC3 (and SC3M) keep the +5% target
  with NO trail in paper and live (auto no longer adds 5/2 to SC3). New paper SC3T = SC3 entries + ladder, to compare exits.
  auto_trail setting now only widens old-style step trails. Tests M20-M22 cover it.
- 04-Dec night: LIVE PRICE STREAM (app/indexsignals/ticker.py) - Kite WebSocket, standard library only (no install),
  ported from TradeAlerts KiteTicker.cs/TickParser.cs: full mode (price + best bid/ask), order postbacks, auto-reconnect
  with back-off and re-subscribe, 15 s watchdog. Tokens come from Kite's own ltp/quote replies (kite.tokens).
  settings "ticker": {"mode": "compare"} (default) - stream runs beside the normal calls and is MEASURED only
  (events kind 'ticker' every 30 min + day end: same-price %, stream age; 'ws_order' = each order update with its second).
  "on": streamed prices used when < 3 s old, normal ltp call only every 5 s as backup (or when a price is missing/stale);
  a fast thread runs autotrade.tick every ~1 s and at once on an order update (main loop stops ticking auto while the
  stream is healthy; falls back automatically). Entry bid/ask from the stream when fresh, else quote API.
  Plan: Mon 07-Dec compare -> review in the evening -> switch to "on" for Tue if clean. Tests: research/dev-tests/test_ticker.py.
- 04-Dec 23:15: Backup-Now failed "not currently on a branch": the 15:36 auto-backup's pull --rebase stopped on a conflict
  (research/scripts/finest_fade.py edited on both sides), then Backup-Now committed on the detached HEAD.
  backup.py now syncs safely: clears a half-finished rebase/merge without touching files, fetch, branch+index = GitHub,
  then per changed file: records/ + research/finest/ + new files -> this PC's; code edited here after GitHub's last change
  -> pushed; otherwise GitHub's copy replaces the old one here (updates arrive); conflict-marked files never committed.
  Push retried up to 3x if GitHub moved on. Test: research/dev-tests/test_backup_sync.py (recreates the jam).
- 05-Dec night: SCALP LAB (research/scripts/scalp_lab.py, results research/results/scalp_lab_2026-12-05.txt): 25 public/book
  rules (Power of Stocks 5EMA, Raschke/Connors Holy Grail, Connors RSI(2), VWAP bounce, ORB15, BB squeeze, ST+VWAP,
  inside bar, SC3 filters, pullback vs momentum vs counter-trend). In the model (ATM next expiry) relative to SC3
  (68% / -Rs300 target, 62% / -Rs200 ladder): pullback-with-trend best, momentum-with-trend OK, against-trend worst.
  Finest pattern = against the last 1-3 min, WITH the bigger trend. Added PAPER scalps (ladder exits, SC4T -10% stop):
  SC3V (SC3 + VWAP side), SC4T (SC4 + 3-min EMA50 trend + VWAP agree), SC7 (3-min RSI(2) <5 dip in EMA50 up-trend above
  VWAP; best: 71-75% target / 66-69% ladder), SC7M (momentum twin), SC8 (5-min inside-bar breakout in trend, VWAP side).
  App vs lab signals: 96-100% identical (SC4T 85%: SC4's today-only EMAs). Review after 2-3 weeks of real prices.
- 05-Dec evening SESSION STUDY (research/scripts/session_study.py, results research/results/session_study_2026-12-05.txt):
  entries after 13:45 win 6-8 pts less for every scalp (too little time before 15:15); SC7 on quiet days (range so far
  < 50% of 10-day avg) 55-59% vs 69-72% -> filter (SC7 NIFTY 69.0%/-Rs38, SENSEX 71.7%/+Rs12 in the model);
  SC3V +1.5 pts when VIX not falling; strong 15-min moves continue only 45-53% (no chase edge); NIFTY leads SENSEX
  ~1 min (corr 0.125 vs 0.014) - verify with stream data; expiry/day-before effects = likely model artefact.
  Applied to the not-yet-started paper scalps: SC3V/SC4T/SC7/SC7M/SC8 last entry 13:44; SC7 range filter; SC3V VIX filter.
  SC3/SC4 unchanged. Data: user to take Dhan Data API (Rs499+GST/month, 5-yr minute + expired options with OI/IV).
- 05-Dec 22:34 DECISION (user): take only the Dhan Data API (Rs499+GST); user may share details Mon 07-Dec. Plan: download
  5 yrs NIFTY/SENSEX expired options (ATM+/-10, CE/PE, 1-min, OI, IV) -> rebuild back-tester on real prices -> new strategies
  (OI build-up, gamma regime selector, IV filter, OI-anchored stops, re-entry after stop) -> 2-3 weeks live paper -> keep best.
  OWN OI RECORDING: not now (Dhan covers history). Build it with a settings switch (default OFF) together with the Dhan
  downloader; turn ON only when the Dhan subscription is stopped. Dhan keys go in settings.local.json (user adds them).
- 06-Dec: Dhan Data API integration (app/indexsignals/dhan.py): Setup-Dhan.bat (asks Client ID + token, saves to
  settings.local.json, test call) and Download-DhanData.bat (rolling expired options, NIFTY NSE_FNO/13 + SENSEX BSE_FNO/51,
  WEEK expiryCode 1, ATM+/-3 default, --wide = +/-10, 1-min OHLC/volume/OI/IV/strike/spot, 30-day windows newest first,
  resumable, empty windows cached, stops on 401/403; combined per series in dhan_data/combined/; dhan_data/ git-ignored).
  Credentials never pasted in chat (user offered; declined for safety). Test: research/dev-tests/test_dhan.py.
- 06-Dec 22:00: rollingoption returned DH-905 for a 5-day test. Dhan (forum reply, 02-Nov-2026): "you can now fetch up to
  1 day of data per API request". Downloader switched to ONE weekday per call (toDate = next day, auto-detected and saved
  as dhan.date_end), day files dhan_data/<IDX>/<YYYY>/<date>.csv.gz with all 14 series, newest first, ~0.6 s per call
  (~36k calls for 5 yrs x 2 indices x ATM+/-3 -> several hours, resumable).
- 07-Dec 03:00-04:30 REAL-PRICE RE-TEST (Dhan data, research/scripts/real_lab.py + real_exits_oi.py, results
  research/results/real_prices_2026-12-07.txt). Data: NIFTY 1,238 days (Dec-21..4-Dec-26), SENSEX 882 days (May-23..),
  ATM+/-3 CE/PE 1-min with OI/IV; rolling series = nearest weekly expiry incl. same-day. Engine validated against the live
  app's SC3 trades of 3-4 Dec (entries within Rs0-2, same exits/minutes on 10 of 12).
  Results (app's own strategy code, 1 lot, 0.3%/side + Rs60): ALL scalps lose over 5 yrs. Best SC7: NIFTY 71% / -Rs66,
  SENSEX 74% / -Rs6 (~break-even). SC3 70% / -Rs136 NIFTY, 65% / -Rs158 SENSEX (live 76% over 5 days was a small sample).
  SC4 52-54%; SC1/SC2/SC5/SC6/SC8 57-66%, -Rs90..-150. Exit grid: no exit turns them positive; +5% target maxes win%
  (77-80%) but loses more; ladder with -15/-20% stop best. IV at entry matters: option IV < 15 -> SC7 NIFTY 74.6%/-Rs25,
  SC7M/SC8 +4-5 pts and Rs40-100 better; OI/PCR features: no consistent effect.
  => Do NOT run scalps live. Next: re-test the index (real-alert) strategies on real prices; IV<15 filter; option-selling
  (hedged credit spreads) research - where the 5-yr data says the money goes (time decay).
- 07-Dec 07:40 MOVE MAP (research/scripts/move_map.py): every 3 min 09:30-13:44, 5 yrs, real ATM CE+PE bought at k+1
  with scalp exits, labelled win/loss; 30+ indicator/OI/IV features at k; gradient boosting trained on older years,
  tested on unseen newer years. First run showed 90-95% test win = LOOK-AHEAD LEAK (3-min RSI used the forming candle);
  fixed + leak test (changing future prices must not change past features). Clean result: random entries 67-68% win,
  -Rs127; model's best picks on unseen years 66-72% win, WORSE Rs (train 98% = overfit). => our indicators do not predict
  5-30 min option outcomes; scalp "win rates" come from the exit design, not the entries.
  SELL TEST (sell_test.py): 09:20 short straddle / iron fly, per-leg SL: NIFTY +Rs20..+130/day, SENSEX -28..+456/day,
  50-60% days won, worst day -6k..-13k, recent years weaker with tight SL; SL 40% best. Thin edge, needs filters.
- 07-Dec 08:30 INDEX STRATEGIES ON REAL PRICES (research/scripts/real_index.py = app backtester with Dhan prices for the
  same ITM/ATM strike; results research/results/real_index_2026-12-07.txt; note strategies keep state in f.memory ->
  reset per run). Unlike the scalps, MOST index strategies are PROFITABLE on real prices (1 lot, costs incl.):
  NIFTY: A1 +475/trade 72% (76 trades), N8 +383, N5 +350, N1 +344, N9 +285, N4 +274, N2R +237 (6/6 yrs), N6 +227 (6/6),
  N7 +191, A5 +188, P1 +107 (6/6), A2 +102, B1 +90, B2 +66, N3 +60, A3 +22; SENSEX weaker: N5 +193, A5 +172, N9 +146,
  N8 +137, A2 +126, others +26..+93; NEGATIVE: A4 SENSEX -79, P3 -52/-89. IX untested (no breadth history here).
  Win rates 60-72%. Model overstated N-series rupees ~2x but ranking held. Live 30-Nov..4-Dec index loss = small sample
  dominated by P3 and a bad 1-2 Dec. => edge is in the longer-hold index ideas, not 5-min scalps.
- 07-Dec 08:00 (user: apply now, before market): A4 SENSEX live -> paper; N1, N4, N6 NIFTY paper -> live (real alerts).
  P3 stays paper. Watch N3, N7 (recent NIFTY years negative) and A3 (~break-even) in the 2-3 week review.
- 07-Dec 08:10 WHY SCALPS FAIL (real prices): (1) only inside a profitable index trade, same direction: win +3..+11 pts
  (SC3V 79%, SC7 74-79%, SC3 75-77%) but Rs still ~-80 (SENSEX SC7 +34, SC7M new years +40); (2) expiry days kill
  buying scalps: SC7 57% vs 76-78% other days, SC7M/SC1 41-47% vs 67-71%; (3) costs are NOT the cause: at 0.05%/side
  slippage SC7 NIFTY still -33 (SENSEX +29), SC3V -100. Structural: avg loss (-15..-20%) >> avg win (+3..+5%) at
  5-min holds; indicators ~ random at that horizon (move map). Index trades earn +200..+470 by holding the move.
- 07-Dec 08:40 EXPIRY-DAY DESIGN (research/scripts/expiry_lab.py, real same-day option prices): normal-day scalps fail on
  expiry (exits too tight for same-day gamma). Grid of entries x strikes x exits: only strong late bursts work, robustly
  across nearby settings (0.4-0.5% moves, after 11:00/12:00, wide exits); weak/early moves lose. Added PAPER:
  EX1 = expiry day, after 11:00, first 20-min move >= 0.5% -> same-day ATM, stop -50%, target +100%, else 15:15
  (app code on real prices: NIFTY 33 trades 45% +Rs504, SENSEX 23 trades 65% +Rs1,285, both halves positive);
  EX1T = same entry, stop -40% + ladder x3 (SENSEX 70% +Rs696; NIFTY -Rs166). Small samples -> paper, re-check monthly.
- 07-Dec 15:20: Monday compare-mode stream review: connected all day, 0 reconnects, age 0.2-0.4 s, same price as REST
  92-96%. Laptop settings.json "ticker": {"mode": "on"} from 08-Dec (applies at next app start). No real alerts on 07-Dec
  was correct: replay of all index strategies on the day's data = app exactly (only paper B1, P1, P3; NIFTY day move
  0.35x avg range < 0.75x trend-day need, no gap).
- 07-Dec 19:00 UI refresh: app/indexsignals/real_results.json (5-yr real-price stats per strategy+index, from real_index.py
  / real_lab.py) shown on Strategies (grouped REAL ALERTS / PAPER, sorted by real Rs/trade) and Scalping (real NIFTY/SENSEX
  columns + "what it does", sorted best first). Today tab: P&L boxes (real alerts, paper, my orders) + trend-day meter bar.
  Settings: live price stream mode (off/compare/on, next start) + current stream status; About text updated (orders exist).
  Regenerate real_results.json after re-running the real-price studies.

## Stock options: swing / BTST / watchlist research (07-Dec) - research/results/stock_swing_2026-12-07.txt
- Trigger: user's X/Twitter screenshots (LAURUSLABS, MPHASIS, HCLTECH BTST ...) - why don't we get daily stock alerts like them?
- How X accounts work: post many calls (morning watchlist / BTST lists / WhatsApp groups), show only winners, targets =
  chart levels or +30-60% premium; style is positional/BTST on monthly options, not a tested system. Can't be verified.
- Our 5-yr tests (218 stocks, option prices modelled, engine calibrated to R1A 64%):
  * daily-chart setups (55-day/52-week breakouts, EMA pullback, NR7, gap-and-hold) add only ~0.1-0.3% over 3 days -> lose with options.
  * BTST strength (up 3%+, 2.5x vol, at day high, above 20d high; buy 15:15, sell 09:20): 48% won but +Rs885/lot, 5/5 yrs -> offered, not built.
  * call breakouts from an evening watchlist: 61-63% won, lose money (0-2/5 yrs).
  * strongest edge: short-term REVERSAL after selloffs (stock below 20/55-day low on a weak-market day rises next day 58-62%).
- Built (PAPER, 07-Dec): S-WLP put watchlist breakdown (71% won, Rs446, 4/5 yrs - lost 2023), S-BNC call bounce after
  selloff (63.5%, Rs298, 5/5 yrs). 5-min closes 09:24-11:04, exits like R1A. Daily levels from the 1-min files (stockdata.levels).
  Replay 26-Oct / 02-Nov: 5 of 6 and 2 of 3 research stocks fired (small volume/breadth differences).
- Data bug found and fixed in research: rolling 200-day average needs min_periods (missing days blanked most stocks before 2025).
- Real-price check: Download-DhanStockOptions.bat fetches Dhan OPTSTK (MONTH, ATM+/-3) only for the ~755 stock-days in
  research/swing/needed_days.csv (~1 h); then research/scripts/swing_real.py re-runs the trades. Promote only if real prices agree.
- 08-Dec REAL-PRICE CHECK (Dhan stock options, 564 stock-days): S-WLP holds (288 trades, 70.5% won, Rs321/lot);
  S-BNC fails (-Rs407/lot; model ignored IV falling after selloffs); R1A-like reference 65% / Rs139.
  A -30% stop beat -22% on BOTH real prices and the 5-yr model for all three -> S-WLP/S-BNC now use (60,30,10,6).
  S-R1A (live) left at -22% for now: proposed to user, not changed. real trades: research/swing/real_trades.csv
- 08-Dec 08:55: user approved -30% stop for S-R1A (live) too -> main_exit (60,30,10,6).

## 08-Dec BUG (fixed same day): main loop failed from 10:44 to close
- Cause: SC3 is target-only (exits step 0). Its first LIVE alert (SENSEX 10:44) got a 🎯 budget leg with step 0 ->
  _manage_budget did best/step -> ZeroDivisionError every tick. The exception skipped the rest of tick(): candle refresh
  (no new index/scalp signals after 10:44), stock section (no recording, no stops, no 15:00 exit -> stock legs closed at
  15:36 'end of day'), and the SC3 🎯 leg itself (its +Rs12,563 'end of day' result is NOT valid).
  Exits of trades already open still worked (premium manager runs earlier in tick()).
- Fix: budget legs use trail_level() with the alert's own ladder / target; each loop step wrapped in _guard() (an error is
  printed + saved as an 'error' event but never blocks the rest); app window output now also saved to logs/app_<date>.log.
  Test: research/dev-tests/test_budget_guard.py.
- Price stream 'on' mode: 124 reconnects today (TimeoutError) vs 0 in compare mode on 07-Dec - to be checked with the new log.
- 09-Dec BUG fixed: lot size came from the LAST instrument row read (a far SENSEX expiry, lot 25). Current SENSEX lot is 20
  (25 from Jan-2027 expiries). Effect: SENSEX ₹ results 25% too high since the Kite list changed; live auto-orders (shadow
  now) would have sent qty 25 -> rejected. Now: lot per expiry (Options.lot_for), legs use the contract's own lot_size.
- 09-Dec Finest: 10 SENSEX trades, 7 won, +Rs10,060 (avg +3.8%/trade; wins ~+7.5%, losses ~-4.9% => tight ~5% stop,
  quick exits). Ours: SC3 family 32/34 won (target +5%); wide-stop scalps (SC4/5/6/7M, P3) lost on a choppy day.
- 09-Dec Finest-style exits test (REAL Dhan prices, 5 yrs, all scalps, NIFTY+SENSEX, research/results/finest_exits_2026-12-09.csv):
  tight stop + quick exit LOWERS win rate (stop5/tgt7 36%, stop5/tgt5 41%, stop3/tgt7 25%, stop7/tgt7 44%) vs our
  exits 62.5%; Rs/trade all negative (-98 to -129; ours -122). No variant profitable in any year. 5% of an ATM weekly
  premium is inside 1-2 minute noise. Finest's 70% on 09-Dec = one choppy day / their entries, not the exit rule. Not adopted.
- 09-Dec GO-LIVE decision: user waits one more week (review on 18-Dec). Proposed Group 1 (NIFTY, 1 lot, Take-order button):
  A1, N8, N5, N1, N9, N4, A5; Group 2 (watch): N2R, N6 NIFTY, IX, N5/A5 SENSEX. Not live: all scalps, P1-P3, A4, A2, B2,
  N3/N7 SENSEX, stock strategies (paper). Rules: 1 lot, Rs3k daily loss limit, max 3 trades/day, pause at -Rs10k, review after 20 trades.
- 10-Dec: laptop internet (DNS) dropped twice: ~10:08-10:28 and 14:44-15:16 (no alerts, no stop/trail management; open
  trades closed at 15:16). Telegram errors printed the request URL incl. the BOT TOKEN into logs/app_*.log (local only,
  logs/ is git-ignored) -> telegram.py now redacts it; today's log cleaned.
- 10-Dec Finest: 8 SENSEX CALLS (0-DTE expiry day) bought into a falling market 12:20-13:53, 2 won, -Rs21,886; stops -14% to -40%. Our SENSEX puts 13:18-14:00 (SC7M +2397, SC6 +1592, A2 live +331) caught that fall.
- 11-Dec: Finest 4 NIFTY trades 3 won +Rs1,438 (4 lots). Ours: real -Rs4,891 (index -583, scalps -4,308), paper +24,132 (trend afternoon), first S-WLP paper trades +3,394 (PIIND +4,193). Internet down 09:15-09:36 (no opening alerts) and ~14:07-14:11; Telegram outbox delivered the held message.

## 11-Dec CONSOLIDATION study (REAL prices, 5 yrs, SENSEX lot 20) - research/scripts/consolidate.py, results/consolidate_2026-12-11.txt
- Overlap (same day+side within 30 min): N6 takes 93% of N2R's trades, N7 77% of N2R, P2 95% of P3, N1 81% inside N4,
  EX1 = EX1T entries, A5/A2 -> P1 70-85%. Many strategies are the same trade.
- KEY: signals CONFIRMED by another good strategy within 30 min win 67-82% (Rs150-900/lot); LONE signals of most
  strategies LOSE (A5 alone 54%/-391, A2 -210, A3 -224, P1 -175, N2R -644). Exceptions that pay alone: A1, N8.
- Design 'confluence': NIFTY voters N1,N4,N9,N2R,A5 -> trade when 2+ agree (max 2 open) + A1, N8 alone:
  841 trades (~14/month), 69.1% won, Rs260/lot avg, Rs218k total on 1 lot, 6/6 years (+9k..+62k/yr), max DD Rs19.6k.
  vs one-position-first-signal: Rs90k; ranked dedupe: negative (lone signals of lower strategies lose).
- SENSEX: no robust edge after lot fix (best: N5 alone 4/4 yrs +Rs88) -> paper.
- Proposed plan sent to user 11-Dec (build CF as paper, decide at 18-Dec review).
- 11-Dec (user): SENSEX alerts everywhere (live/paper/scalps/index) now use ONE strike priced Rs180-250: nearest the money inside the band (fastest), spread <= limit, OI > 0, ties -> volume. No ATM/ITM, 🎯 or budget lines on SENSEX alerts; skipped with a note if no strike qualifies. Setting: settings.json strike_band {SENSEX:[180,250]}. DB atm_* columns hold that strike for SENSEX from 12-Dec.
- 11-Dec (user "yes, add it"): silent ATM reference for banded (SENSEX) alerts, all tiers. BudgetLeg label "ATM-ref", silent=True:
  entry at the ATM ask at the same time, alert's own stop/trail/target on its own premium, closed with the alert (non-stop exits) or by its own stop.
  No Telegram, not in alert text, hidden on dashboard cards and /api/budget, no order button. Results: DB budget table label='ATM-ref';
  events kind='atmref' hold both strikes' % and Rs at the alert's exit (same exit time). Compare at the 18-Dec review.
- 13-Dec (user): live scalps = SC7M, SC8, SC3V on NIFTY + SENSEX (tiers live, auto.strategies = these 3); SC3 SENSEX / SC3T NIFTY
  back to paper. New auto.scalp_exit {on, stop, min_lock, lock_step} (dashboard "Live scalp exits"): applies ONLY to live-tier
  scalp alerts and their real orders (auto + Take order). Once profit crosses min_lock% it is locked (back to it = sell);
  ladder ((m,m),(m+2s,m+s)) then every +s: min 5 step 5 -> +5 locks 5, +15 locks 10, +20 locks 15. No fixed target.
  Paper scalps / index alerts keep their own exits. Lots per auto trade now configurable 1-10 (was hard 1).
  Max-premium check is per lot. Starting values 20/5/5 - user sets their own. Trade has ladder/target/own_exit fields.
- 13-Dec (user): duplicate scalps deleted - SC3M, SC3T, SC4T, SC6. Their rules kept as options on the originals (default off,
  set in settings.json "strategies" -> id): SC3 "momentum" (was SC3M), SC3 "use_ladder" (was SC3T), SC4 "trend_filter"
  (was SC4T, incl. no entries after 13:45), SC5 "use_st" (was SC6). Verified: identical signals and exits vs the old classes
  on the last 40 days, both indices. Past trades of the removed ids stay in the DB. Remaining scalps: SC1 SC2 SC3 SC3V SC4
  SC5 SC7 SC7M SC8 (+ EX1/EX1T expiry). Next: user to review the related-but-not-duplicate ones.
- 13-Dec (user): merged pairs. SC3 -> SC3V (option "vwap_filter": false = plain SC3; momentum / use_ladder options moved
  with it). SC7 -> SC7M (option "dip_entries": true adds SC7's dip buys with its min_range check; "momentum_entries" default
  on). Abstract bases _EmaRsi / _RsiTrend. Verified identical signals + exits vs old SC3, SC3V, SC7, SC7M on the last 40 days
  (both on = exact union). Defaults = the live behaviour. Scalps now: SC1 SC2 SC3V SC4 SC5 SC7M SC8 (+ EX1/EX1T).
- 13-Dec (user): EX1T merged into EX1 - option "use_ladder": true = EX1T's exit (stop -40% + LADDER3, no target); default
  = EX1 (stop -50%, target +100%). Same entries; verified identical signals/exits. Real prices (5 yrs): EX1 NIFTY 33 trades
  +Rs504, SENSEX 23 +Rs1,285; EX1T NIFTY -Rs166, SENSEX +Rs696 -> EX1's exit kept as default. Both paper.
- 13-Dec (user): "use_ladder" removed from SC3V (SC3T's exit gone for good). SC3V own exit = -20% stop / +5% target, used
  only on paper or if live scalp exits are switched off; live SC3V follows auto.scalp_exit. EX1 keeps its use_ladder option.
- 13-Dec (user): scalp names by role, shown as "ID-Name" (Strategy.title; dashboard snm()): SC1-Trend-Day Pullback,
  SC2-Trend-Day Breakout, SC3V-VWAP EMA Cross, SC4-EMA Cross Fade, SC5-MACD Cross, SC7M-Trend Momentum,
  SC8-Inside-Bar Breakout, EX1-Expiry-Day Burst. IDs unchanged (settings, live list, history). Index alerts keep "ID Name".
- 13-Dec (user): index clean-up. Deleted P2, P3, N7 (losing). N6 merged into N2R: option "band_filter" = "chop" (default,
  N2R as before), "bands" (Bollinger width > bbw_min 0.6 = old N6), "either". Verified on 250 days: default = old N2R,
  bands = old N6 (same alerts), either = exact union. Laptop: the 4 removed modules are overwritten with empty stubs
  (no device shell to delete) - safe to delete by hand. Index strategies now: A1 A2 A3 A4 A5 B1 B2 B4 IX N1 N2R N3 N4 N5 N8 N9 P1.
- 13-Dec (user "yes, do it"): CF - Confluence alert, NIFTY, PAPER (settings "confluence"). Engine._confluence after each
  voter/specialist trade is created: voters N1 N4 N9 N2R A5 -> CF when 2+ DIFFERENT voters same side within 30 min (this one
  included); specialists A1, N8 -> CF alone; max 2 CF open. CF trade = copy of the trigger strategy (id "CF", allow_stack,
  cf_trigger) -> same option pick, stop/trail, strategy exit; reason lists the voters. Individual alerts unchanged.
  SENSEX: no CF (no robust combination on 5 yrs; new Rs180-250 strike needs fresh data). Review at 18-Dec + 1 week.
- 13-Dec (user): (1) "#" serial column (1 = first of the day) in Index open/closed, Scalps today and both auto-order tables.
  (2) Separate automatic-orders BOOK for index strategies: AutoTrader(book="index") with settings "auto_index" (mode, strategies,
  leg ITM/ATM, lots, Take-order lots, daily loss Rs3,000, 3 trades/day, max premium), static IP shared from "auto" (ip_source).
  auto_positions.book column; each book counts/limits only its own rows; only the scalp book recovers positions after a restart.
  Engine: auto (scalp) + auto_index; book_for(t) routes on_signal / on_trade_exit / Take order (index + CF -> index book).
  Dashboard: one panel template abHTML/autoB(book) - Scalping tab ('scalp') and Index > Today ('index'); /api/auto?book=.
  (3) "index_exit" {on, stop, min_lock, lock_step} applies to ALL index trades (live, paper, CF, 🎯 and 💰 lines, orders):
  your stop + lock only - strategy exits (exit_now), index stop / target and built-in trails are OFF while on. 15:15 exit stays.
  Defaults 20 / 5 / 5 until the user sets theirs. Mode shadow, no strategies yet (user adds them).
- 13-Dec (user): auto-order "Strategies" is now a tick-box list (both books): /api/auto returns "choices" (index: all index
  strategies + CF; scalp: SC*/EX1) with their live/paper tiers; Save sends the ticked ids. Saved ids that no longer exist
  still show (ticked, "no longer exists") so nothing is dropped silently. Also 13-Dec 19:35: the laptop had TWO app copies
  running and the old code had saved the Index panel into "auto" -> fixed settings (scalp SC7M/SC8/SC3V, index A1/IX); user restarted.
- 13-Dec (user "verify after renames"): Strategies page - "Exit" column now shows the rule alerts follow NOW (_exit_text:
  your index/scalp settings where they apply, else the strategy's own). real_results.json index part refreshed from the 11-Dec
  re-run (SENSEX lot 20) - was 7-Dec (e.g. A1 NIFTY +475 -> +344); deleted ids dropped from both parts. No other stale ids in app code.
- 13-Dec (user): Fib paper test REMOVED (engine _fib_target/_fib_update + exit hook, /api/fibtest, Strategies section).
  Added 30-Nov: 1.272 Fib extension target, then keep 85% of best. 5-yr backtest Rs276 vs 273/trade (no edge). App 01..11-Dec,
  532 trades: real alerts 73 -> real +0.06% vs test -0.33%; trades that reached the target (86): real +9.5% vs test +9.1%;
  better 40 / worse 38 -> no benefit. Also moot now: index exits come from the user's settings. DB table fibtest kept (history).
  Budget-lines note on the Strategies tab now says they follow the index exit settings.
- 13-Dec (user): Strategies table grouped per strategy - one strategy cell spanning its NIFTY + SENSEX rows (Exit spans too
  when equal). Sections: Index real alerts on at least one index / Index paper only / Scalping; sorted by the best real
  Rs/trade. Tier change re-renders. Scalp rows now show their 5-yr real results (REAL["scalp"]). API rows carry "section".
- 14-Dec: two app copies ran again (09:20 + 09:25; user closed the 09:20 one). The old guard only checked the dashboard port
  8765, which opens AFTER login + loading, so a copy started meanwhile slipped through. New: _single_instance() in __main__
  takes an exclusive lock (127.0.0.1:8764, SO_EXCLUSIVEADDRUSE) at the very start; a 2nd copy prints "already running",
  opens the dashboard and exits. Start-IndexSignals.bat --auto now also kills the holder of 8764 (deploy after hours: a
  running .bat must not be edited).
- 14-Dec review fixes: (1) 6 Telegram alerts refused ("can't parse entities") - SC7M PUT reasons contain "RSI(2) 5 < 5"; a raw
  "<" breaks Telegram HTML and refused messages are not queued. Now reasons / exit reasons are html-escaped (engine, stocks) and
  telegram._post resends once as plain text if formatting is refused. SC7M shows RSI(2) with 1 decimal.
  (2) User switched the scalp auto book to LIVE (~14:40) with SC4 ticked; SC4 is a paper-tier alert so the real order used SC4's
  own exits (-10%, ladder) instead of the user's scalp exits. Now scalps ticked for auto orders also follow auto.scalp_exit.
  First real order: SC4 NIFTY 25850PE 1 lot 83.90 -> 86.45, +Rs105.75.
  Day: 13 real alerts 8 won -Rs4,609 (live scalps SC3V -3,650, SC7M -1,388; avg win Rs237 at ~+4.4% vs avg loss -Rs1,301 at -20.5%:
  the +5% lock sells winners right after +5% while losers run to -20%). Paper SC4/SC5 (own ladder) 38/40 won +Rs8,236.
  SENSEX: band strike +Rs490 vs silent ATM +Rs3,832 at the same exit times (27 trades, same 23 wins; ATM costs ~2.3x).
- 14-Dec (user "yes" to 3 tests on APP days only, 07..14-Dec, 6 days): (1) SC7M skip if index already moved > 0.3% our way in
  the 30 min before: kept 32 -> 81% won, Rs331 avg, Rs10,588, 5/6 good days vs all 46 -> Rs8,913, 3/6; skipped 13 -> -Rs2,031.
  Not monotonic (0.3-0.4% bucket bad, >0.4% ok on 6 trades) - small sample, keep testing. (2) SC3V 5/15-min trend agreement:
  no help (15-min agreeing -Rs1,245 vs not +Rs2,407) -> rejected. (3) exits test needs option minute prices for 5..14-Dec:
  Dhan files end 5-Dec -> user to run Download-DhanData.bat --wide. Results: research/results/scalp_filters_appdays_2026-12-14.csv.
- 14-Dec evening (user): (1) "Close" button on every open automatic position (both panels) -> /api/order/close (manual_close
  works for auto positions too). (2) Switching SHADOW -> LIVE/OFF with shadow positions open: they are simulated, so apply()
  closes them at the bid first ("closed: switched SHADOW -> LIVE"); a REAL open position still blocks a mode change.
  (3) Applied the SC7M late-entry filter: max_prior_move 0.3% (momentum entries only; 0 = off). Replay check: every removed
  signal that was an app trade had mv30 > 0.3%.
- 14-Dec exit test on APP days (Dhan wide data 03..11-Dec; 338 of 382 scalp alerts matched to their real option, 14-Dec not yet
  on Dhan). Live set SC3V/SC7M/SC8 (74 alerts), your-settings form (lock m once +m crossed, raise every 5):
  stop 20 / lock 5 (current) Rs896 total, 73% won, 2/5 good days, -11,193 without best day = WORST of all tested.
  stop 10 / lock 15 -> Rs35,431, 53% won, 4/5 good days, +13,718 without best day (recommended); stop 10 / lock 20 -> Rs47,863
  but 3/5 days; no lock at all -> Rs12,104 (lock is needed). Pattern: early locks cut winners; 10% stop cuts losers.
  SC4 / SC5 lose under every exit. Caveats: 5 days, ATM strikes on SENSEX (band strikes from 14-Dec), win rate ~50%.
- 14-Dec (user): LIVE lasts one day. apply(live) stores live_day=today; finish() (after the 15:15 exits) calls back_to_shadow()
  -> mode SHADOW saved + Telegram "🌙 ... back to SHADOW"; at start, a LIVE saved on an earlier day starts as SHADOW (covers the
  app being closed before the end of day). A real open position keeps LIVE. Same-day restart stays LIVE (position recovery).
  Both books. Dashboard label: "live (real orders - today only, back to shadow after the close)".
- 14-Dec (user asked to check a YouTube "9 EMA" scalping strategy, Bull Runner, transcript in Telugu): 5-min chart, 9 EMA
  must slope; candle touches EMA and closes on the trend side (hammer / normal / big); entry on break of its high (low),
  stop = its low (high), target 1:2, ITM option, claims 80% win. Test on APP days 03..11-Dec with real Dhan ITM prices:
  as described 41 trades, 32% won, -Rs27,157, 2/7 good days; 9 variants (slope, 1:1/1:1.5, candle types, 3-min) all lose;
  1-min version flat (+Rs634 / 78 trades, 44%). Overlaps SC1 (EMA pullback) and SC3V. Verdict: not worth adding.
- 14-Dec support/resistance study (user asked): app days 03..11-Dec, real ITM option prices; level sets prior-day H/L/C,
  floor pivots, intraday 5-min swing levels, round numbers; setups bounce / breakout / break-and-retest; 1:2 or next level.
  30 variants: most lose (swing-level and round-number setups worst; retests poor). Only prior-day high/low BREAKOUT looks
  good: 20 trades, 55% won, +Rs15,566 to next level (+7,729 without best day, 4/6 good days), mostly NIFTY. Best of 30 on
  7 days -> treat as a lead, not proof. Overlaps A1 (Oops, prior-day H/L) and B1 (Camarilla). Not built; offered as paper.
- 14-Dec (user: "both") SC9 Prior-Day Breakout added, PAPER on both indices (dashboard only): 5-min close through yesterday's
  H/L/C by >=0.05% -> buy the break of that candle within 5 min; index stop = candle's other end, target = next prior-day
  level else 2x risk, 15:15; -40% premium safety stop; max 3/day, one at a time, 09:30-14:30. test_sc9 replays 03..11-Dec
  through the class: the same 20 entries as the study. Strategies page shows its exit via `exit_note`.
  Level FILTER for live scalps (SC3V/SC7M/SC8), 03..11-Dec (74 alerts, real prices): skip when yesterday's H/L/C or a floor
  pivot (P/R1/S1) is within X% AHEAD of the entry. Prev H/L only: no help. Prev+pivots 0.1%: 47 kept, +Rs7,073 vs +Rs896
  (your exits 20/5/5), 4/5 good days; 0.2%: 19 kept, +Rs13,513. 14-Dec (not in the study, app's own results): 0.2% kept 8
  +Rs881 vs all 16 -Rs2,892. Promising but skips many trades; NOT applied - user to decide.
- 14-Dec level filter BUILT for SC3V and SC7M only (not SC8 - breakouts fire at levels by design): params level_filter
  "watch" (default) / "on" / "off", level_pct 0.1. Levels: yesterday's H/L/C + floor pivots P/R1/S1; a CALL with one
  0..0.1% ABOVE the entry price (PUT: below) is marked in the alert "⚠ level ahead: ... (level filter would skip)" and
  sig.extra["level_ahead"]; "on" drops the signal. Study 07..14-Dec, 90 alerts: kept +Rs111 avg, would-skip -Rs275 avg.
  Judge the marked alerts at the 18-Dec review, then settings.json strategies.SC3V/SC7M.level_filter = "on" if they keep
  losing. test_level_filter: replay 07..14-Dec, watch = off + marks (~1/3 marked), on = watch - marked.
- 15-Dec daily Kite login (user: can it be automated?). Zerodha: manual login once a day is an exchange rule, no automatic
  token refresh for individual users, they advise against automating it (no TOTP/password scripts - not built). Built
  instead (login from laptop OR phone, whichever first):
  * auth._telegram_login: the login link goes to your Telegram; log in on the phone, the phone shows "can't be reached"
    (address points at the laptop) - send that address to the bot; only your chat id is accepted, older messages are
    skipped, a message without a code gets a help reply; the laptop redirect / console paste still work in parallel.
    Telegram "✅ Kite login done (from your phone / on the laptop)" or "❌ code not accepted". Reminders 08:45 and 09:05.
  * Auto start moved 09:00 -> 08:30 (re-run Enable-AutoStart.bat). New task "IndexSignals 09:10 check" (Start bat
    --check): starts the app only if it is not running (never stops a running copy) + Telegram notice.
  * Start bat --auto stops the old copy ONLY before 09:15 (a late run after the laptop was off must never kill a copy
    started by hand that may hold a position).
  test_phone_login P1-P6 + reminders.
- 14-Dec night: user STOPPED taking Finest orders (losing too) - the app's own live orders are the test now (no more daily
  Finest comparisons unless asked). User set scalp exits 10/15/5 (and index exits) in the panels.
  User left it to me -> ALL scalps (live, paper, auto orders) now follow the scalp exit settings, so paper results show
  what a strategy would earn with the real exits (fair promote/demote). Exceptions: SC9 (index stop/target, its tested
  exit) and EX1 (expiry design -50/+100). base.uses_scalp_exit / OWN_EXIT_SCALPS; engine._enter + Strategies page use it;
  panel label "Scalp exits (ALL scalps ...)". test_scalp_exit_all E1-E6. Suggested to user: untick SC4 from auto orders.
- 15-Dec: Enable-AutoStart failed on the 2nd task ("The parameter is incorrect") - ":" is not allowed in a Windows task
  name. Renamed to "IndexSignals 0910 check". The 08:30 task was registered fine.
- 15-Dec: Strategies page empty - /api/strategies 500 "bool is not JSON serializable": the paper "promote" flag was a numpy
  bool, first evaluated fully when SC5 NIFTY passed 40 paper trades at >= 65% won (49, 76%). Wrapped in bool().
  test_strategies_api rebuilds it (fails without the fix). Dashboard change -> restart the app.
  15-Dec day: live alerts 18, -Rs475 (index A3/B1/IX x2 4/4 +4,734; SC3V 1/6 -5,273); confirm 3 lost -4,023; paper 25
  -10,112 (SC9 first day 0/4 -6,864, SC5 SENSEX -3,221). Real order: B1 NIFTY 26000PE +Rs1,965 (index book live).
  Level filter labelled 3 SC7M alerts, 2 won (+1,221) - no help today.
- 16-Dec: no real orders (index book LIVE 09:17-09:55 only, nothing fired). Live alerts 22, 5 won, -Rs9,785 on a -1.1% day;
  11 of 20 losers stopped within 5 min. SC4 paper +4,326; SC5 NIFTY 0/6.
- 17-Dec: app did not auto-start at 08:30 (laptop off/asleep?) - user started it 08:55. No real orders (both SHADOW). Live
  alerts 14, 2 won, -Rs8,841; brief internet drops 12:17 / 13:10 / 15:01 (ticker reconnected). SC4 paper 8/11 +5,403
  (3rd good day -> promote candidate); SC9 0/6 -7,032.
  Level filter watch results 15..17-Dec: 10 labelled, 2 won, -Rs5,565 (17-Dec 6/6 lost, -5,302).
  User OK -> level filter ON by default for SC3V / SC7M (labelled alerts are now skipped; settings can set "watch");
  SC9 switched OFF via new class attribute `enabled = False` (load_all honours it; settings strategies.SC9.enabled=true
  turns it back on). test_scalp_exit_all E7/E8.
- 17-Dec evening TURN study (user: catch the swings seen on the 5-min HA chart; small candles before turns; RSI/MACD; OI).
  research/scripts/turns/*. 17-Dec swings (>=0.15%): bottoms 09:55, 11:20, 13:30; tops 10:45, 12:50, 14:25. App alerts came
  AT the ends of moves (sold 09:55-09:57 at the bottom, bought x5 10:45-10:51 at the top) - momentum-confirmation entries.
  Signals on 11 app days (index proxy) + real ITM prices 03..11-Dec: HA flip, HA flip after leg, "small candles before
  flip" (0/7), EMA9/20 cross, SAR flip, MACD hist turn, squeeze break -> none hold with real option prices.
  RSI hook (5-min RSI14 <35 / >65 in last 3 bars, then turns back >= 3 pts) with exits 20/30/5: 31 trades, 55% won,
  +Rs28,480 (03..11-Dec real prices), 5/7 good days, +19,345 without best day; index proxy 8/11 days incl. 14..17-Dec;
  with 10/15/5 it loses. Noise: median 5-min candle 0.089% (75th 0.12%) vs 10% option stop ~0.13% index.
  OI/volume (Dhan 03..11-Dec, strikes fixed per day): volume skew corr +0.49 with PAST 15m, ~0 with next 15/30m; strongest
  OI/PCR readings right 53-56%, sign flips by day -> OI follows price intraday; not worth capturing live.
  Exits on real alerts 03..11-Dec: live set SC3V/SC7M/SC8 10/15/5 +38,990, 15/25/5 +46,909, 15/20/5 +43,930, 20/30/5 +29,692.
  SC4 03..11-Dec lost on every exit (10/15/5 -24,493, 0/5 days) - its good 15..17-Dec run is not enough to promote yet.
- 17-Dec evening (user: "do the necessary changes as best you feel" + daily Dhan download):
  * SC10 RSI Turn added, PAPER on both indices (dashboard only): 5-min RSI(14) (Wilder, warmed on yesterday's candles)
    below 35 in one of the 3 candles before, then the closed candle turns it up > 3 -> CALL (mirror > 65 -> PUT);
    09:30-14:45; own exits 20/30/5 (OWN_EXIT_SCALPS += SC10; trail_ladder ((30,30),(40,35))). test_sc10: 122/124 signals
    equal to the study (2 early 04-Dec candles differ - warm-up).
  * Scalp exits in settings.json changed 10/15/5 -> 15/25/5 (live set on 03..11-Dec real prices: +46,909 vs +38,990;
    10% stop sits inside normal 5-min noise). Index exits unchanged (10/10/5, not studied yet).
  * Daily Dhan download: `python -m indexsignals dhan daily` (Download-DhanData-Daily.bat, no pause, log
    logs\dhan_daily.log) - last ~3 weeks, wide strikes, empty answers for the last 7 days NOT saved (retried), no combine;
    Telegram on new days / token refused / no credentials. Task "IndexSignals Dhan daily" 07:45 Mon-Sat registered by
    Enable-AutoStart.bat (user must re-run it). test_dhan_daily D1-D4.
  * SC4: NOT promoted (lost every day 03..11-Dec on real prices).
- 18-Dec: app started 08:52 by hand (08:30 task did not run again); Dhan daily task never ran (no logs\dhan_daily.log,
  newest Dhan file 11-Dec) -> user must re-run Enable-AutoStart.bat. No real orders (both SHADOW). Live 8 alerts 4 won
  +Rs614 (index A1/B1/A3 3/3 +3,047; SC8 0/4 -4,942); SC10 first day 0/5 -7,402 (all PUTs on an up day); SC4 2/2 +3,386.
- 19-Dec FINAL REVIEW (app's own results = real live option prices, 30-Nov..18-Dec; user OK "yes"). settings.json:
  paper: SC3V both (wk 14..18: NIFTY -13,224 0/4 days, SENSEX -4,002 0/4), SC7M SENSEX (wk -6,206, 17% won, 0/5),
  SC8 NIFTY (wk -7,294, 1/4), N2R both (-16,334, 1/9 won), N3 both (0/4, -10,749), A5 NIFTY (-2,889);
  SC5 enabled=false (153 alerts, -33,351); scalp auto list EX1,SC3V,SC4,SC7M,SC8 -> EX1,SC4,SC7M.
  Live now: A1, A2 SENSEX, A3 NIFTY, A5 SENSEX, B1 NIFTY, IX both, SC7M NIFTY, SC8 SENSEX (+ N1/N4/N5/N8/N9 - never fired).
  SC4 NOT promoted: wk 14..18 NIFTY 18 alerts 83% +11,595 5/5, SENSEX 21 71% +4,098 5/5, but 03..11-Dec real-price replay
  lost every day -> a chop strategy (EMA-cross fade); still ticked for scalp auto orders (shadow). Regime: momentum
  (SC7M/SC8/SC3V) earns on trend days, fades (SC4) on two-way days - day-type detection is the next study.
- 19-Dec evening FINAL CHECK with Dhan data 03..18-Dec (12 days, real option prices, every real alert replayed, 1-ITM
  strike - for SENSEX the app trades a ₹180-250 band strike, so trust the app's own SENSEX results more):
  * Exits by group: live scalps (SC7M N + SC8 S) 20/30/5 +20,342 (only exit positive 14..18: +1,468); 15/25/5 +18,083
    (-9,826 on 14..18). SC4 NIFTY 20/30/5 +13,246 7/10 days (+1,251 trend week, +11,995 chop week). Index live set
    15/15/5 +23,470 10/12 days, 10/10/5 +17,379 10/12. Every scalp group improves with wider stops.
  * Per strategy, best exits, positive in BOTH weeks: SC4 N, B1 N, SC3V N (+12,300 with 20/30 - its losses were the
    tight exits), SC5 N (+12,064), SC8 S, SC7M N, IX both, A3 N. SENSEX scalps mostly lose (SC5 S -22,628, SC3V S -16,613).
  * Day type: first-hour one-way-ness does NOT predict the rest of the day (5y, 2,546 index-days, corr 0.009); only
    first-hour RANGE carries on (0.48). -> no day-type gating.
  * SC10 RSI Turn 20/30/5 real prices 03..18-Dec: 66 trades, 48% won, +36,220, 8/12 days (14..18: -3,992). Keep paper.
- 19-Dec 21:3x APPLIED (user "yes") in settings.json for Monday: scalp exits 20/30/5, index exits 15/15/5; live scalps
  NIFTY: SC3V, SC4 (promoted), SC7M; SENSEX: SC8 only (SC3V/SC4/SC7M SENSEX paper, SC8 NIFTY paper); scalp auto list
  EX1, SC3V, SC4, SC7M with scalp book indices = ["NIFTY"] (auto orders filter by strategy id + book indices, not by
  tier - so SENSEX alerts of ticked scalps must not reach the book). Index auto list unchanged (A1, A5, B1, IX; note A5
  NIFTY is paper but ticked - rare). Index tiers unchanged. SC5 stays switched off, SC10 paper.
- 19-Dec night 5-YEAR REAL-PRICE BACKTEST (user: strategies that work in any market). research/scripts/realbt
  (realbt.py + evalx.py), trades in research/results/realbt_2026-12-19. Dhan expired-options minute data Dec-2021..
  11-Dec-2026, ATM+-3; the app's own strategy classes/Frame; strike = ATM rounded, one step ITM (as instruments.pick),
  followed as a fixed contract; index expiry days skipped (app trades next week's contract there, Dhan only has the
  nearest); 0.3% slippage each way + Rs60; exits from saved minute paths; TRAIN Dec-2021..2024 / TEST 2025..2026.
  SENSEX weekly options only from mid-2023. A3, IX (need option marks / breadth) and EX1 (expiry days) not testable.
  * SCALPS LOSE over 5 years with real prices - every year for SC10 (-603k NIFTY), SC5, SC4, SC3V, SC8, SC9, SC7M SENSEX;
    still negative with ZERO slippage (SC10 -0.93%/trade, SC4 -0.36%, SC3V -0.10%). Only SC1/SC2/SC7M NIFTY slightly
    positive gross (+1.3..2.5%/trade), not robust train->test. The good Dec-2026 weeks were luck (SC10 +11k Dec, -603k 5y).
  * INDEX strategies robust (positive train AND test with one common exit 20/15/5): N2R NIFTY +92k, A2 SENSEX +68k,
    N1 NIFTY +89k, N8 NIFTY +50k / SENSEX +22k, N9 NIFTY +42k, A5 SENSEX +39k, B1 NIFTY +35k, N3 NIFTY +32k;
    set total 20/15/5 +4.70 lakh (train 3.16, TEST 1.53), 25/15/5 +4.70, 15/15/5 now +3.23, 10/10/5 +1.69.
    Losing: A1 both, N4 both, N5 SENSEX (N5 NIFTY test -10k), N9 SENSEX, N2R SENSEX (test), A2 NIFTY (test), B2, B4, A4, P1 flat.
  * N2R NIFTY and N3 NIFTY were demoted on 19-Dec on 4+2 live alerts - the 5-year test says they are among the best.
- 22-Dec (user: why can't strategies catch the right move / what more can we do). 5-year real-price trades of the best
  index set (N2R/N1/N3/N9/B1 NIFTY, N8 both, A2/A5 SENSEX), exits 15/15/5:
  * normal: 52% alerts won, 53% of days negative, 26/61 losing months, up to 10 losing alerts in a row; still +Rs106/alert.
  * "late" alerts (index already moved its way > 0.5% in 30 min) are the BEST (avg +199 vs +30 when flat) - momentum
    continues more often than it reverses; 22-Dec losers (puts right after the 12:41 low) were reversal bad luck. Do NOT
    add a late-entry skip to index strategies.
  * Time of day: entries after 14:00 lose (442 alerts, -38,861, avg -88); 09:15-10:00 weak (avg +35).
    Rule "no new index entries after 14:00": train +203,670 (vs 207,925, fewer trades), TEST +158,562 (vs +115,446),
    good months 24/37 & 14/24 -> robust; candidate for the 2-week decision. "10:00-14:00 only" also holds (+131k TEST).
  * VIX: low-VIX (<13) alerts barely pay (avg +16) but the skip rule is not robust in good months - not recommended.
- 22-Dec (user): NIFTY alerts carry ONE strike - ATM only. engine: atm_only_indices (settings, default ["NIFTY"]) drops
  the ITM leg and skips the 🎯 and 💰 budget lines for those indices; SENSEX unchanged (one ₹180-250 band strike +
  silent ATM-ref). Index auto orders: settings auto_index.leg ITM -> ATM (autotrade also falls back to the alert's own
  leg). Trades' itm_* columns stay empty for NIFTY from 23-Dec - reviews use coalesce(itm, atm). test_atm_only.
- 23-Dec (user: liquidity sweep, order flow, 9 EMA, VWAP, volume profile, EMA+FVG - can we get the data / build on it?).
  5-year real-option-price tests (research/scripts/ideas, ATM strike, 09:30-14:00, max 3/day, expiry days skipped,
  train 2021-24 / TEST 2025-26): ALL LOSE in train and test with any exit - 9-EMA pullback (NIFTY -1.6 lakh TEST),
  EMA+FVG, ATM-premium VWAP cross, liquidity sweep of last-hour swing (NIFTY -2.4 lakh TEST); opening-range sweep
  NIFTY +3,594 TEST only with 20/30 (train -65k) - not robust; prev-day sweep too rare (32 trades). Not building.
  Data: NIFTY/SENSEX index has NO volume -> VWAP / volume profile need FUTURES volume; Kite historical gives minute
  candles (volume+OI) only for live contracts, expired futures day candles only -> no 5-year futures intraday history;
  could be recorded going forward. Order flow: NSE does not tag aggressor side; real footprint needs paid TBT feeds
  (authorised vendors / colocation); Kite gives 5-level depth + total buy/sell qty (resting orders, easily spoofed).
- 24-Dec DEEP REVIEW (user losing confidence). Data: option prices = Dhan expired-options minute data (Dec-2021..);
  index 1-min candles + VIX = Kite historical API saved by market.py into bars_1m.
  Live record 30-Nov..23-Dec, live+confirm: 238 alerts, 48% won, -Rs63,979, 6/17 good days; avg win +1,098 vs avg loss
  -1,526. Scalps 149 alerts -49,356 (4/12 days); index 89 alerts -14,622. Confirm tier 52 alerts -31,513. Live: first 3
  alerts of a day +14,682 (67% won), 7th+ -77k; before the day's first loss +31,867 (75%), after 3+ losses -71,298;
  index after 14:00 0/6 -9,202; index 09:15-10:00 80% won +8,847.
  5-year check of daily rules on the robust index set (portfolio.py, look-ahead fixed - a loss counts only after its exit):
  20/15/5 all +3.16 lakh train / +1.53 TEST; + no new after 14:00 +2.96 / +1.75 (25/37, 17/24 good months) = best robust.
  Stop-day-after-1st-loss: train halves (1.41 vs 3.16), TEST ~same, worst day -19.7k -> -11.1k (risk tool, not profit).
  Skip confirm: halves profit in BOTH halves -> confirm alerts are fine in the 5y data; the live confirm losses came
  from scalp stacking. Max 3/day: lower train, similar test.
  Diagnosis: (1) losing scalps were live (62% of alerts); (2) settings changed on 1-2 week samples (N2R/N3 demoted after
  4/2 alerts, SC4 promoted after a week); (3) late entries after 14:00; (4) exits where avg loss > avg win.
- 24-Dec correction (user: "N2R, N1, N3, N9, N8 never give alerts - how are they robust?"). Live app and backtest agree
  on 30-Nov..11-Dec (N2R 4 on 2/3-Dec, N3 2 on 2-Dec, N1/N8/N9 none in both) -> app fires them correctly, they are rare.
  Frequency 5y: N1 184 trades on 51 days (0.8 days/month), N8 30 days each index, N9 85 days, N2R 145, N3 119; frequent:
  B1 630 days, A2 SENSEX 398, A5 SENSEX 330. Concentration (20/15/5): WITHOUT the best 5 days N1 -7k, N3 -46k, N8 -3k/-9k
  (their profit = a few big trend days); N2R +23k, N9 +3k (negative without top 10); A2 SENSEX +46k (+25k without
  top 10), A5 +10k, B1 +12k. "Robust" = positive in train AND test, NOT steady - the edge is a few big trend days.
- 29-Dec: BUG - 25-Dec (holiday) the 08:30 start waited for a Kite login for days; on 28-Dec the 09:10 check saw it as
  "running" -> NO alerts on 28-Dec. 29-Dec: started 09:25, internet drops (09:33, 10:18, 13:11, 14:41), restart 09:51 ->
  2 alerts + 2 shadow orders left 'open' (plus 5 alert rows from 04-Dec). 29-Dec live+confirm 17, 9 won, +10,142
  (scalps SC7M/SC3V rode a steady fall); core A2S/A5S/B1/A3/IX -1,002. Trial 21..29-Dec (5 days): current -3,963,
  core -4,364. Dhan token still expired (since 22-Dec).
  FIXES (user OK): auth login wait gives up at 15:30 or next day (SystemExit, LOGIN_POLL_S); Engine._close_orphans at
  start - alert rows still 'open' from an earlier copy: today's closed at the current option price ("app restarted"),
  older without a price; AutoTrader._close_shadow_orphans - same for SHADOW auto positions of its book (live ones are
  left to _recover). test_restart_cleanup R1-R6.

## 29-Dec-2026 — Capital test (virtual ₹25,000 per book, SHADOW only, January)
- Each auto book (scalp `auto`, index `auto_index`) has a `capital` block: on, start (25000), from/to (2027-01-01..2027-01-31),
  lots {NIFTY 2, SENSEX 4}, stopped. Works only in SHADOW mode and inside the dates.
- Balance = start + P&L of closed shadow auto trades of that book in the dates (from the DB, so it survives restarts).
- Sizing: wanted lots for the index, cut to what the balance can pay (balance // premium x lot). Under 1 lot -> test STOPPED,
  Telegram alert, later signals skipped until "reset" is ticked in settings.
- Daily loss limit is the book's normal `max_daily_loss` (user wants 4000 for both).
- Dashboard: 💼 Capital test card in each auto-orders panel (boxes, day-by-day statement, all trades with running balance);
  settings rows in each book's auto-trading settings form. Telegram day line at the close.
- Test: research/dev-tests/test_capital.py.
