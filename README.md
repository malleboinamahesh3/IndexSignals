# IndexSignals

Intraday **option-buying alerts** for NIFTY, SENSEX and NSE F&O stocks, built on Zerodha Kite Connect.
Alerts go to Telegram and to a local dashboard (http://127.0.0.1:8765).

> **It never places orders.** Every alert is an idea that you can check and trade yourself in Kite.
> This is a personal research tool, not investment advice. Option buying is risky: SEBI's study found
> that about 9 in 10 individual F&O traders lose money. The win rates below come from back-tests on past
> data with modelled option prices, and future results will be different.

| Section | What it does |
| --- | --- |
| 🔷 **Index** | NIFTY / SENSEX option alerts from tested strategies (trend-day, momentum, breadth thrust and others). Each alert gives ATM and ITM strikes, plus two NIFTY "budget" strikes priced ₹100–150 and ₹50–100. It follows the trade with a trailing stop and exits by 15:15. |
| 📈 **Stocks** | F&O stock option alerts (S-R1A early momentum, 09:30–10:45). The main strike fits the lot-cost budget (₹20,000 by default), and a high-risk "runner" strike is about 2 OTM. |
| ⚡ **Scalping** | Paper only (on the dashboard, never sent to Telegram): SC1/SC2 trend-day scalps and SC3 for comparison. |

Strategies with a strong 5-year record send **real Telegram alerts**. All the others run as **paper**
trades on the dashboard, so their live results can be compared with the back-test before any of them is promoted.
`PROJECT_NOTES.md` has the full list of strategies, the research findings and the change history.

---

## What you need

1. **A Windows PC** that is on and signed in by 09:00 on market days.
2. **Python 3.10 or newer** from https://www.python.org/downloads/. Tick **"Add python.exe to PATH"** when installing.
3. **Your own Zerodha Kite Connect app** from https://developers.kite.trade. It is a paid subscription that
   includes historical data; check the current price there. In the app's settings, set the **Redirect URL** to:
   ```
   http://127.0.0.1:5005/kite
   ```
   Note the **API key** and **API secret**.
4. **A Telegram bot** (optional, recommended). In Telegram, message **@BotFather**, send `/newbot` and copy the bot token.
5. **Git for Windows** (optional), only if you want automatic backups and one-click updates: https://git-scm.com/download/win

## Install (once)

```bat
git clone https://github.com/malleboinamahesh3/IndexSignals.git
```
Or use **Code → Download ZIP** on GitHub and unzip it, for example to `Documents\IndexSignals`.
Then double-click these in the folder, in this order:

| Step | File | What it does |
| --- | --- | --- |
| 1 | `Setup-IndexSignals.bat` | Creates a private Python environment (`.venv`) inside the folder and installs the packages. Your other Python installs are not touched. |
| 2 | `Setup-Kite.bat` | Asks for **your** Kite API key and secret and saves them in `settings.local.json`. That file stays on your PC and is never uploaded. |
| 3 | `Setup-Telegram.bat` | Connects your Telegram bot. Send your bot any message when the script asks you to. |
| 4 | `Enable-AutoStart.bat` | Optional: starts the app by itself at 09:00 Monday to Friday. Weekends and market holidays are skipped. |
| 5 | `Download-StockHistory.bat` | Optional: downloads 5 years of 1-minute data for all F&O stocks (about 1 hour and 1.5 GB). It is only needed for stock back-tests. Live stock alerts download the last 40 days by themselves on the first run. |

## Every day

- `Start-IndexSignals.bat` starts the app, or auto start does it at 09:00.
- A Kite login page opens once a day. Log in, and the app takes it from there.
- Open the dashboard at http://127.0.0.1:8765. It has a 🔷 Index | 📈 Stocks | ⚡ Scalping switch, and Settings for the budgets.
- After market close, the day's alerts and trades are saved as CSV files in `records\YYYY\YYYY-MM-DD\`. If the folder is linked to GitHub (cloned, or `Link-GitHub.bat`), everything that changed in the folder (records and code) is committed and pushed. `.gitignore` keeps keys and big data out.

## Automatic orders (test phase: scalps, NIFTY, 1 lot)

The app can place and close orders itself for chosen alerts. It starts in **shadow** mode, where the full order logic
runs on live prices against a simulated exchange and nothing is sent to Kite. The ⚡ Scalping page shows every step.

| Mode | What happens |
| --- | --- |
| `off` | Nothing. |
| `shadow` (default) | "Would buy / stop at / moved stop / sold" on the dashboard. No real orders. |
| `live` | Real orders through Kite Connect. 1 lot, MIS, one position at a time. |

**One trade in live mode:**
1. BUY LIMIT at the ask.
2. Stop-loss-limit order at the exchange (−20%).
3. The stop is moved up at +10%, +20%, and so on.
4. Exit: cancel the stop, then SELL LIMIT at the bid (MARKET with protection as a last resort).

**Safety rules:**
- Daily loss limit, maximum trades per day and maximum premium per lot.
- No entries after 15:05; exit at 15:15.
- Any rejection stops auto-trading for the day.
- The red **STOP AUTO-TRADING** button closes the position and stops new trades.

**Requirements for live mode** (SEBI/exchange rules since April 2026):
1. A **static public IP** on the PC's internet connection.
2. Register it in the Kite developer console under Profile → IP Whitelist.
3. Enter the same IP under Scalping → Automatic orders → settings, choose `live` and Save. It takes effect at the next start.

The app checks the PC's IP before every entry. On another network it doesn't trade.

## "Take order" buttons on index alerts

On the Today tab, every real index alert lists each option on its own line: ATM, ITM and the two budget strikes. Each line has a
**Take order** button.

- **One click:** a confirmation box shows the quantity, live price, cost and the move since the alert. Then the app buys
  (lots per click: setting, default 1).
- **Right after the buy:** a stop-loss goes to the exchange (−20%; budget lines −30%) and is trailed by the alert's tested rule,
  counted from your own buy price.
- **Closing:**
  - automatically on the stop or trailing stop, the alert's index stop or strategy exit, or 15:15;
  - by hand with **Close order**, or **Close all my orders**.
- **Same mode as scalps:** in `shadow` the buttons simulate; in `live` they place real orders (static IP needed).
- **A rejected order** (e.g. not enough funds) only shows a message. Nothing else stops.
- **🎯 ₹200–320 line** (like the Finest platform): the alert's own index, nearest expiry *including the same day* on expiry days,
  the strike nearest ATM priced ₹200–320. Sized for ₹30–50k: SENSEX 5 lots, NIFTY 2 lots. It's tracked with the alert's own
  stop and trail. Settings key `sweet`.
- **STOP AUTO-TRADING** can be undone with **▶ Resume** the same day. A stop for the loss limit or a Kite rejection can't be
  undone that way.

## Other files

| File | Use |
| --- | --- |
| `Dashboard.bat` | View the dashboard without starting the live engine (for example, in the evening). |
| `Backtest-All.bat` | Replays every index strategy over the last 5 years of Kite history. |
| `Check-Phase1.bat` / `Watch-Live.bat` | Check the indicators against the Kite chart. |
| `Backup-Now.bat` | Saves today's records and pushes them to GitHub straight away. |
| `Link-GitHub.bat` | For a folder that was unzipped or copied (not cloned): links it to the GitHub repository so backups can push. |
| `Update-IndexSignals.bat` | Gets the newest code from GitHub (`git pull`). Your settings and data are kept. |
| `Disable-AutoStart.bat` | Turns auto start off. |

## Folder layout

```
IndexSignals\
  app\indexsignals\        the app (Python). New index strategy = drop a file in app\indexsignals\strategies\
  records\                 daily CSV backup of alerts, trades, paper tests, stock recorder (committed)
  research\                analysis and back-test scripts used to choose the strategies (see research\README.md)
  legacy\TradeAlerts\      the older C# app (source only), replaced by the Stocks section
  PROJECT_NOTES.md         decisions, strategy list, research findings, change history
  -- created on your PC, never committed --
  .venv\  settings.local.json  settings.json  indexsignals.db  stocks\  logs\  reports\
```

Everything the app reads and writes is inside this folder.
- To use another location, set the environment variable `INDEXSIGNALS_HOME`.
- If an old TradeAlerts install is in `Documents\TradeAlerts`, the app shares its daily Kite login and API keys with it. This is optional.

## Private files: never share these

`settings.local.json` holds your Kite API key and secret and your Telegram bot token. `indexsignals.db`
holds the day's Kite login. Both are listed in `.gitignore`, so git never uploads them. If one of them leaks,
regenerate the key at developers.kite.trade or with @BotFather (`/revoke`).

## Restore on a new PC

1. Install Python (and Git), then run `git clone https://github.com/malleboinamahesh3/IndexSignals.git`.
2. Run `Setup-IndexSignals.bat`, `Setup-Kite.bat` and `Setup-Telegram.bat`.
3. Your past records are already in `records\`. If you saved the stock history somewhere (for example, from the GitHub Release), unzip it into `stocks\`. Otherwise run `Download-StockHistory.bat`.

## Troubleshooting

| Problem | Fix |
| --- | --- |
| "Python 3.10 or newer was not found" | Install Python from python.org with "Add to PATH" ticked. Close the window and run setup again. |
| Kite login page says "invalid redirect" | In your Kite Connect app, the Redirect URL must be exactly `http://127.0.0.1:5005/kite`. |
| "Kite API key/secret not set" | Run `Setup-Kite.bat`. |
| No Telegram messages | Run `Setup-Telegram.bat` again and send the bot a message while it waits. |
| Dashboard does not open | Another copy may already be running. The app opens the existing dashboard instead of starting twice. |
