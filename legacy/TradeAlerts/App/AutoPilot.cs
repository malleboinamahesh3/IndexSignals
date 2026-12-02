using System.Globalization;
using TradeAlerts.Backtest;
using TradeAlerts.Config;
using TradeAlerts.Data;
using TradeAlerts.History;
using TradeAlerts.Kite;
using TradeAlerts.Market;
using TradeAlerts.Recorder;
using TradeAlerts.Util;

namespace TradeAlerts.App;

/// <summary>
/// Automatic mode: start the app once and leave it running.
///
/// First start: Kite login, instrument list, 150 days of history, a backtest and the R1 rule comparison.
/// Each trading day at 08:30: beep + browser login, refresh instruments and recent history, then alerts and
/// recording from 09:14 to 15:31. After the close: add the day to history, print and save the day's summary
/// (alerts, paper results, recording check, latest backtest and R1 comparison), re-running the backtest and the
/// comparison once a week. Then wait for the next trading day.
/// </summary>
public sealed class AutoPilot
{
    private const string HistoryReadyKey = "auto_history_ready";
    private const string LastBacktestKey = "auto_last_backtest";
    private const string CompareDoneKey = "auto_r1_compare_v6";
    private const string PostCloseDoneKey = "auto_postclose_done";

    private readonly AppSettings _settings;
    private readonly Database _db;
    private readonly TradingCalendar _calendar;
    private readonly TimeSpan _prepareAt;
    private int _researchRunning;

    public AutoPilot(AppSettings settings, Database db, TradingCalendar calendar)
    {
        _settings = settings;
        _db = db;
        _calendar = calendar;
        _prepareAt = Hm.Parse(settings.Auto.PrepareAt);
    }

    public async Task RunAsync(CancellationToken ct)
    {
        using var keepAwake = _settings.Auto.KeepPcAwake ? new KeepAwake() : null;
        using var rest = new KiteRestClient(_settings.Kite.ApiKey);

        PrintBanner();
        AppLog.SetTitle("TradeAlerts | starting");
        _ = Task.Run(() => CommandLoopAsync(ct));
        bool firstPass = true;

        while (!ct.IsCancellationRequested)
        {
            if (!firstPass)
            {
                await SleepUntilNextPreparationAsync(ct);
                if (ct.IsCancellationRequested)
                {
                    break;
                }
            }
            firstPass = false;

            try
            {
                await RunOneCycleAsync(rest, ct);
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested)
            {
                break;
            }
            catch (KiteApiException ex) when (ex.IsTokenError)
            {
                AppLog.Warn($"Kite rejected the login ({ex.Message}). Logging in again in 1 minute.");
                _db.SetSetting("kite_access_token_day", "");
                await DelayAsync(TimeSpan.FromMinutes(1), ct);
                firstPass = true; // retry straight away rather than waiting for tomorrow
            }
            catch (Exception ex) when (IsNetworkError(ex))
            {
                // Internet or Kite unreachable (Wi-Fi dropped, DNS failure, timeout). Keep trying every 30 s.
                AppLog.Warn($"No connection to Kite ({Innermost(ex).Message}). Check the internet; retrying in 30 seconds...");
                AppLog.Info(ex.ToString());
                AppLog.SetTitle("TradeAlerts | NO INTERNET - retrying every 30 s");
                await DelayAsync(TimeSpan.FromSeconds(30), ct);
                firstPass = true;
            }
            catch (Exception ex)
            {
                AppLog.Warn($"Something went wrong: {ex.Message}");
                AppLog.Info(ex.ToString());
                AppLog.Warn("Retrying in 2 minutes. (Full details are in the log file; send them to me if this repeats.)");
                await DelayAsync(TimeSpan.FromMinutes(2), ct);
                firstPass = true;
            }
        }

        AppLog.Show("Automatic mode stopped.");
    }

    private async Task RunOneCycleAsync(KiteRestClient rest, CancellationToken ct)
    {
        var today = Ist.Today;
        bool tradingDay = _calendar.IsTradingDay(today);
        var sessionEnd = _settings.Recorder.SessionEndTime;

        AppLog.Info("Cycle start: checking the Kite login.");
        DataLocation.WarnIfDiskLow();

        // 1. Login (beeps so you notice if you are away from the screen).
        AppLog.SetTitle("TradeAlerts | waiting for your Kite login");
        Chime();
        var token = await KiteLogin.EnsureAccessTokenAsync(_settings.Kite, rest, _db, forceNew: false, ct);

        // 2. Today's contracts.
        AppLog.Info("Kite login OK; loading contracts and history.");
        AppLog.SetTitle("TradeAlerts | preparing");
        var instruments = await Workflows.LoadInstrumentsAsync(_db, rest, today, forceDownload: false, ct);
        Workflows.PrintInstrumentSummary(instruments, _settings);
        var plan = UniverseBuilder.Build(instruments, today, _settings.Recorder);

        // 3. History: a long first download once, then just the missing days.
        bool historyReady = _db.GetSetting(HistoryReadyKey) is not null;
        int days = historyReady ? _settings.History.LiveLookbackDays : _settings.Auto.FirstRunHistoryDays;
        if (!historyReady)
        {
            AppLog.Show($"First run: downloading {days} days of 1-minute history. This takes a few minutes, once.");
        }
        await new HistoryService(_db, rest).EnsureMinuteHistoryAsync(
            Workflows.HistoryItems(plan), days, Workflows.LastCompletedSession(_calendar), ct);
        _db.SetSetting(HistoryReadyKey, Ist.DateKey(today));

        // 4. Research, only when there is time before the session: the first R1 comparison of this version,
        //    and the weekly backtest.
        bool timeBeforeSession = !tradingDay || Ist.Now.TimeOfDay < new TimeSpan(8, 45, 0) || Ist.Now.TimeOfDay >= sessionEnd;
        // The comparison takes about half an hour, so in the morning it is left for after the close.
        bool longTimeFree = !tradingDay || Ist.Now.TimeOfDay < new TimeSpan(8, 0, 0) || Ist.Now.TimeOfDay >= sessionEnd;
        if (longTimeFree && _db.GetSetting(CompareDoneKey) is null)
        {
            RunCompare();
        }
        if (timeBeforeSession && BacktestDue(today))
        {
            RunBacktest(today);
        }

        // 5. The session.
        if (tradingDay && Ist.Now.TimeOfDay < sessionEnd)
        {
            await Workflows.RunSessionAsync(_settings, _db, _calendar, rest, token, instruments, alerts: true, startNow: false, ct,
                refreshHistory: false, printSummary: false);
        }

        // 6. After the close.
        if (tradingDay && Ist.Now.TimeOfDay >= sessionEnd && _db.GetSetting(PostCloseDoneKey) != Ist.DateKey(today))
        {
            await AfterCloseAsync(rest, plan, today, ct);
        }
        else if (!tradingDay)
        {
            AppLog.Show($"{today:ddd dd-MMM} is not a trading day; nothing to trade today.");
        }
    }

    private async Task AfterCloseAsync(KiteRestClient rest, UniversePlan plan, DateOnly today, CancellationToken ct)
    {
        AppLog.Show("Market closed. Preparing the day's summary.");
        AppLog.SetTitle("TradeAlerts | day summary");

        // Kite's history for today is complete a few minutes after 15:30.
        await Workflows.WaitUntilAsync(new TimeSpan(15, 40, 0), "today's history", ct);
        await new HistoryService(_db, rest).EnsureMinuteHistoryAsync(
            Workflows.HistoryItems(plan), _settings.History.LiveLookbackDays, Workflows.LastCompletedSession(_calendar), ct);

        bool weekly = BacktestDue(today);
        var summary = ConsoleCapture.Run(() =>
        {
            Console.WriteLine();
            Console.WriteLine($"========== Day summary {today:ddd dd-MMM-yyyy} ==========");
            Workflows.PrintAlerts(_db, today);
            Console.WriteLine();
            LiveReport.Print(_db, today.AddDays(-(_settings.Auto.ReportDays - 1)), today);
            Console.WriteLine();
            CoverageReport.Print(_db, today);

            if (weekly || _db.GetSetting(CompareDoneKey) is null)
            {
                Console.WriteLine();
                Console.WriteLine("Research run:");
                if (weekly)
                {
                    RunBacktest(today);
                }
                RunCompare();
            }
            else
            {
                Workflows.PrintLatestResearch(_db);
            }
        });

        var path = Workflows.SaveReport($"day_{today.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)}.txt", summary);
        _db.SetSetting(PostCloseDoneKey, Ist.DateKey(today));
        Console.WriteLine();
        if (path is not null)
        {
            AppLog.Show($"Day summary saved to {path}");
        }
        AppLog.Show("Day done. Type 'mark <id> taken' here for any alert you traded.");
    }

    private static Exception Innermost(Exception ex)
    {
        while (ex.InnerException is not null)
        {
            ex = ex.InnerException;
        }
        return ex;
    }

    private static bool IsNetworkError(Exception ex)
    {
        for (Exception? e = ex; e is not null; e = e.InnerException)
        {
            if (e is HttpRequestException or System.Net.Sockets.SocketException or System.Net.WebSockets.WebSocketException or TimeoutException
                || (e is TaskCanceledException && e.InnerException is TimeoutException))
            {
                return true;
            }
        }
        return false;
    }

    private bool BacktestDue(DateOnly today)
    {
        var last = Workflows.ParseDate(_db.GetSetting(LastBacktestKey));
        return last is null || today.DayNumber - last.Value.DayNumber >= _settings.Auto.BacktestEveryDays;
    }

    private void RunBacktest(DateOnly today)
    {
        AppLog.Show("Running the backtest of all strategies...");
        Workflows.RunBacktest(_settings, _db, _calendar, null, null, "all");
        _db.SetSetting(LastBacktestKey, Ist.DateKey(today));
    }

    private void RunCompare()
    {
        AppLog.Show("Running the R1 rule comparison (old rules vs each change)...");
        Workflows.RunCompare(_settings, _db, _calendar, null, null);
        _db.SetSetting(CompareDoneKey, Ist.DateKey(Ist.Today));
    }

    /// <summary>Waits until PrepareAt on the next trading day (or now, if that time has already come today).</summary>
    private async Task SleepUntilNextPreparationAsync(CancellationToken ct)
    {
        var target = NextPreparationTime(Ist.Now);
        if (target <= Ist.Now)
        {
            return;
        }

        AppLog.Show($"Next session: {target:ddd dd-MMM}. I'll ask for the Kite login at {target:HH:mm}. Leave this window open.");
        AppLog.SetTitle($"TradeAlerts | waiting - Kite login {target.ToString("ddd HH:mm", CultureInfo.InvariantCulture)}");
        while (!ct.IsCancellationRequested && Ist.Now < target)
        {
            // Short steps so the wait stays right even if the PC slept or the clock changed.
            await DelayAsync(TimeSpan.FromSeconds(30), ct);
        }
    }

    private DateTime NextPreparationTime(DateTime nowIst)
    {
        var today = DateOnly.FromDateTime(nowIst);
        if (_calendar.IsTradingDay(today) && nowIst.TimeOfDay < _settings.Recorder.SessionEndTime)
        {
            var prepare = today.ToDateTime(TimeOnly.FromTimeSpan(_prepareAt));
            return prepare > nowIst ? prepare : nowIst;
        }

        var next = today.AddDays(1);
        while (!_calendar.IsTradingDay(next))
        {
            next = next.AddDays(1);
        }
        return next.ToDateTime(TimeOnly.FromTimeSpan(_prepareAt));
    }

    /// <summary>Commands typed into the running window.</summary>
    private async Task CommandLoopAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            string? line;
            try
            {
                line = await ConsoleInput.NextLine().WaitAsync(ct);
            }
            catch (OperationCanceledException)
            {
                return;
            }

            if (line is null)
            {
                return; // no interactive console
            }

            var text = line.Trim();
            if (ConsoleInput.LoginInProgress || text.Length == 0 ||
                text.Contains("request_token", StringComparison.OrdinalIgnoreCase) ||
                text.StartsWith("http", StringComparison.OrdinalIgnoreCase))
            {
                continue; // belongs to the login
            }

            try
            {
                HandleCommand(text);
            }
            catch (Exception ex)
            {
                Console.WriteLine($"Command failed: {ex.Message}");
            }
        }
    }

    private void HandleCommand(string text)
    {
        var parts = text.Split(' ', StringSplitOptions.RemoveEmptyEntries);
        switch (parts[0].ToLowerInvariant())
        {
            case "mark":
                if (parts.Length >= 3 && long.TryParse(parts[1], out var id) && parts[2].ToLowerInvariant() is ("taken" or "skipped"))
                {
                    bool taken = parts[2].Equals("taken", StringComparison.OrdinalIgnoreCase);
                    Console.WriteLine(_db.MarkAlert(id, taken) ? $"Alert #{id} marked {(taken ? "taken" : "skipped")}." : $"No alert #{id}.");
                }
                else
                {
                    Console.WriteLine("Usage: mark <alert id> taken|skipped    e.g. mark 12 taken");
                }
                break;

            case "alerts":
                Workflows.PrintAlerts(_db, Ist.Today, showFull: parts.Contains("--full"));
                break;

            case "report":
                LiveReport.Print(_db, Ist.Today.AddDays(-(_settings.Auto.ReportDays - 1)), Ist.Today);
                break;

            case "results":
                Workflows.PrintLatestResearch(_db);
                break;

            case "backtest":
            case "compare":
                RunResearchCommand(parts[0].ToLowerInvariant());
                break;

            default:
                Console.WriteLine("Type: mark <id> taken | mark <id> skipped | alerts | alerts --full | report | results | backtest | compare");
                break;
        }
    }

    /// <summary>Backtests are heavy, so they are not run while the market session is being watched.</summary>
    private void RunResearchCommand(string which)
    {
        var now = Ist.Now;
        bool sessionHours = _calendar.IsTradingDay(DateOnly.FromDateTime(now)) &&
                            now.TimeOfDay >= new TimeSpan(9, 0, 0) && now.TimeOfDay < new TimeSpan(15, 45, 0);
        if (sessionHours)
        {
            Console.WriteLine("Busy with the live session; type it again after 15:45. ('results' shows the last saved tables.)");
            return;
        }
        if (Interlocked.Exchange(ref _researchRunning, 1) == 1)
        {
            Console.WriteLine("A backtest is already running.");
            return;
        }

        try
        {
            if (which == "backtest")
            {
                RunBacktest(Ist.Today);
            }
            else
            {
                RunCompare();
            }
        }
        finally
        {
            Interlocked.Exchange(ref _researchRunning, 0);
        }
    }

    private void PrintBanner()
    {
        Console.WriteLine();
        Console.WriteLine("TradeAlerts - automatic mode");
        Console.WriteLine($"  Each trading day: Kite login at {_settings.Auto.PrepareAt}, alerts and recording "
            + $"{_settings.Recorder.SessionStart}-{_settings.Recorder.SessionEnd}, day summary after the close.");
        Console.WriteLine("  Alerts only - no orders are ever placed. Keep this window open and the laptop lid open; Ctrl+C stops.");
        Console.WriteLine("  Type here any time: mark <id> taken | mark <id> skipped | alerts | report | results");
        Console.WriteLine($"  Data and reports: {DataLocation.Root}");
        Console.WriteLine();
    }

    private void Chime()
    {
        if (!_settings.Alerts.Beep || !OperatingSystem.IsWindows())
        {
            return;
        }
        _ = Task.Run(() =>
        {
            try
            {
                Console.Beep(800, 200);
                Console.Beep(1000, 200);
                Console.Beep(1200, 300);
            }
            catch (Exception)
            {
                // No sound device.
            }
        });
    }

    private static async Task DelayAsync(TimeSpan delay, CancellationToken ct)
    {
        try
        {
            await Task.Delay(delay, ct);
        }
        catch (OperationCanceledException)
        {
            // Stopping.
        }
    }
}
