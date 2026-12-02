using System.Globalization;
using TradeAlerts.Backtest;
using TradeAlerts.Config;
using TradeAlerts.Core;
using TradeAlerts.Data;
using TradeAlerts.Engine;
using TradeAlerts.History;
using TradeAlerts.Kite;
using TradeAlerts.Live;
using TradeAlerts.Market;
using TradeAlerts.Recorder;
using TradeAlerts.Strategies;
using TradeAlerts.Util;

namespace TradeAlerts.App;

/// <summary>The building blocks used by both the individual commands and automatic mode.</summary>
public static class Workflows
{
    public static async Task<List<Instrument>> LoadInstrumentsAsync(Database db, KiteRestClient rest, DateOnly date, bool forceDownload, CancellationToken ct)
    {
        if (!forceDownload && db.CountInstruments(date) > 0)
        {
            var cached = db.LoadInstruments(date);
            Console.WriteLine($"Using today's saved instrument list ({cached.Count:N0} rows).");
            return cached;
        }

        var all = new List<Instrument>();
        foreach (var exchange in new[] { "NSE", "BSE", "NFO", "BFO" })
        {
            Console.Write($"Downloading {exchange} instruments... ");
            var csv = await rest.GetInstrumentsCsvAsync(exchange, ct);
            var parsed = InstrumentDump.Parse(csv);
            var relevant = parsed.Where(InstrumentDump.IsRelevant).ToList();
            Console.WriteLine($"{parsed.Count:N0} rows, keeping {relevant.Count:N0}");
            all.AddRange(relevant);
        }

        db.SaveInstruments(date, all);
        Console.WriteLine($"Saved {all.Count:N0} instruments for {date:dd-MMM-yyyy}.");
        return all;
    }

    public static void PrintInstrumentSummary(List<Instrument> instruments, AppSettings settings)
    {
        var today = Ist.Today;

        void Describe(string label, IEnumerable<Instrument> contracts)
        {
            var list = contracts.Where(i => i.Expiry >= today).ToList();
            if (list.Count == 0)
            {
                Console.WriteLine($"  {label,-8}: no contracts found");
                return;
            }
            var expiries = list.Select(i => i.Expiry!.Value).Distinct().OrderBy(e => e).Take(3)
                .Select(e => e.ToString("ddd dd-MMM", CultureInfo.InvariantCulture));
            var lots = list.Select(i => i.LotSize).Distinct().OrderBy(l => l);
            Console.WriteLine($"  {label,-8}: lot {string.Join("/", lots)} | next expiries {string.Join(", ", expiries)}");
        }

        Console.WriteLine("Contract check:");
        Describe("NIFTY", instruments.Where(i => i.Segment == "NFO-OPT" && i.Name == "NIFTY"));
        Describe("SENSEX", instruments.Where(i => i.Segment == "BFO-OPT" && i.Name == "SENSEX"));
        Describe("SBIN", instruments.Where(i => i.Segment == "NFO-OPT" && i.Name == "SBIN"));

        var plan = UniverseBuilder.Build(instruments, today, settings.Recorder);
        int indexContracts = plan.OptionsByName["NIFTY"].Count + plan.OptionsByName["SENSEX"].Count;
        int stockContracts = plan.OptionsByName.Where(p => !UniversePlan.IsIndexName(p.Key)).Sum(p => p.Value.Count);
        Console.WriteLine($"  F&O stocks with an NSE cash match: {plan.StockUnderlyings.Count}");
        Console.WriteLine($"  India VIX: {(plan.Vix is null ? "not found" : "found")}");
        Console.WriteLine($"  Option contracts in the chosen expiries: index {indexContracts:N0}, stock {stockContracts:N0}");
    }

    public static List<(uint Token, string Label)> HistoryItems(UniversePlan plan)
    {
        var items = new List<(uint Token, string Label)>
        {
            (plan.NiftyIndex.InstrumentToken, "NIFTY 50"),
            (plan.SensexIndex.InstrumentToken, "SENSEX")
        };
        if (plan.Vix is not null)
        {
            items.Add((plan.Vix.InstrumentToken, "INDIA VIX"));
        }
        foreach (var (name, equity) in plan.StockUnderlyings)
        {
            items.Add((equity.InstrumentToken, name));
        }
        return items;
    }

    /// <summary>The latest session whose full history Kite can serve right now.</summary>
    public static DateOnly LastCompletedSession(TradingCalendar calendar)
    {
        var now = Ist.Now;
        var today = DateOnly.FromDateTime(now);
        return calendar.IsTradingDay(today) && now.TimeOfDay >= new TimeSpan(15, 40, 0)
            ? today
            : calendar.PreviousTradingDay(today);
    }

    /// <summary>
    /// One trading session: refresh recent history, then (optionally after waiting for 09:14) record the
    /// session and, with alerts on, run the live engine. Prints the day's alerts and coverage at the end.
    /// </summary>
    public static async Task RunSessionAsync(AppSettings settings, Database db, TradingCalendar calendar, KiteRestClient rest,
        string accessToken, List<Instrument> instruments, bool alerts, bool startNow, CancellationToken ct,
        bool refreshHistory = true, bool printSummary = true)
    {
        var today = Ist.Today;
        var plan = UniverseBuilder.Build(instruments, today, settings.Recorder);

        LiveEngine? engine = null;
        if (alerts)
        {
            if (refreshHistory)
            {
                await new HistoryService(db, rest).EnsureMinuteHistoryAsync(HistoryItems(plan), settings.History.LiveLookbackDays,
                    calendar.PreviousTradingDay(today), ct);
            }
            engine = new LiveEngine(settings, db, plan, calendar);
            engine.LoadHistory(today);
            engine.RestoreOpenAlerts(today);
        }

        if (!startNow)
        {
            await WaitUntilAsync(settings.Recorder.SessionStartTime, "start of recording", ct);
        }
        ct.ThrowIfCancellationRequested();

        if (alerts)
        {
            var enabled = StrategyFactory.Create(settings.Strategies).Where(IsEnabled(settings)).Select(s => s.Id);
            AppLog.Show($"Alerts on ({string.Join(", ", enabled)}). Prices are recorded at the same time. Ctrl+C stops.");
        }

        var recorder = new RecorderService(settings, db, rest, accessToken, plan, engine);
        await recorder.RunAsync(ignoreSessionEnd: startNow, ct);

        if (printSummary)
        {
            Console.WriteLine();
            if (alerts)
            {
                PrintAlerts(db, today);
                Console.WriteLine();
            }
            CoverageReport.Print(db, today);
        }
    }

    private static Func<IStrategy, bool> IsEnabled(AppSettings settings) => s => s.Id switch
    {
        "I1" => settings.Strategies.I1.Enabled,
        "R1" => settings.Strategies.R1.Enabled,
        "IX" => settings.Strategies.IX.Enabled,
        "I2" => settings.Strategies.I2.Enabled,
        "I3" => settings.Strategies.I3.Enabled,
        _ => true
    };

    private const string BacktestTextKey = "backtest_last_text";
    private const string BacktestDateKey = "backtest_last_date";
    private const string CompareTextKey = "compare_last_text";
    private const string CompareDateKey = "compare_last_date";

    /// <summary>Lot sizes and strike steps for backtests come from the latest saved instrument list.</summary>
    private static UniversePlan? LatestPlan(AppSettings settings, Database db)
    {
        var dumpDate = db.LatestInstrumentDate();
        if (dumpDate is null)
        {
            Console.WriteLine("No instrument list saved yet. Log in once (start the app) so lot sizes and strike steps are known.");
            return null;
        }
        return UniverseBuilder.Build(db.LoadInstruments(dumpDate.Value), dumpDate.Value, settings.Recorder);
    }

    private static (DateOnly From, DateOnly To) BacktestRange(AppSettings settings, TradingCalendar calendar, DateOnly? fromOption, DateOnly? toOption)
    {
        var to = toOption ?? LastCompletedSession(calendar);
        var from = fromOption ?? to.AddDays(-settings.Auto.BacktestDays);
        var earliest = ParseDate(settings.Backtest.EarliestDate) ?? new DateOnly(2025, 9, 1);
        if (from < earliest)
        {
            Console.WriteLine($"Starting at {earliest:dd-MMM-yyyy}: expiry weekdays were different before that.");
            from = earliest;
        }
        return (from, to);
    }

    /// <summary>Backtests all strategies; the printed table is saved so the daily summary can show it again.</summary>
    public static void RunBacktest(AppSettings settings, Database db, TradingCalendar calendar, DateOnly? fromOption, DateOnly? toOption, string filter)
    {
        var text = ConsoleCapture.Run(() =>
        {
            var plan = LatestPlan(settings, db);
            if (plan is null)
            {
                return;
            }
            var (from, to) = BacktestRange(settings, calendar, fromOption, toOption);
            Console.WriteLine($"Backtesting {filter} from {from:dd-MMM-yyyy} to {to:dd-MMM-yyyy}...");
            var trades = new BacktestEngine(settings, db, plan, calendar).Run(from, to, filter);
            var folder = Path.Combine(Path.GetDirectoryName(db.FilePath) ?? ".", "backtests");
            BacktestReport.Print(trades, from, to, settings.Backtest.InSampleShare, db, folder);
        });

        db.SetSetting(BacktestTextKey, text);
        db.SetSetting(BacktestDateKey, Ist.DateKey(Ist.Today));
    }

    /// <summary>R1 old-vs-new rule comparison; saved to the database and to a report file.</summary>
    public static void RunCompare(AppSettings settings, Database db, TradingCalendar calendar, DateOnly? fromOption, DateOnly? toOption)
    {
        var text = ConsoleCapture.Run(() =>
        {
            var plan = LatestPlan(settings, db);
            if (plan is null)
            {
                return;
            }
            var (from, to) = BacktestRange(settings, calendar, fromOption, toOption);
            R1Comparison.Run(settings, db, calendar, plan, from, to);
        });

        db.SetSetting(CompareTextKey, text);
        db.SetSetting(CompareDateKey, Ist.DateKey(Ist.Today));
        var path = SaveReport($"r1_compare_{Ist.Now.ToString("yyyy-MM-dd_HHmm", CultureInfo.InvariantCulture)}.txt", text);
        if (path is not null)
        {
            Console.WriteLine($"Saved to {path}");
        }
    }

    /// <summary>Prints the last saved backtest and R1 comparison tables (they are re-run weekly).</summary>
    public static void PrintLatestResearch(Database db)
    {
        foreach (var (label, textKey, dateKey) in new[]
                 {
                     ("Latest backtest", BacktestTextKey, BacktestDateKey),
                     ("Latest R1 rule comparison", CompareTextKey, CompareDateKey)
                 })
        {
            var text = db.GetSetting(textKey);
            if (string.IsNullOrWhiteSpace(text))
            {
                continue;
            }
            var date = ParseDate(db.GetSetting(dateKey));
            Console.WriteLine();
            Console.WriteLine($"===== {label}{(date is null ? "" : $" (run on {date.Value:dd-MMM-yyyy})")} =====");
            Console.Write(text);
        }
    }

    /// <summary>Writes a text file into Documents\TradeAlerts\reports; returns its path, or null if it failed.</summary>
    public static string? SaveReport(string fileName, string text)
    {
        try
        {
            Directory.CreateDirectory(DataLocation.Reports);
            var path = Path.Combine(DataLocation.Reports, fileName);
            File.WriteAllText(path, text);
            return path;
        }
        catch (Exception ex)
        {
            Console.WriteLine($"Could not save the report: {ex.Message}");
            return null;
        }
    }

    public static void PrintAlerts(Database db, DateOnly date, bool showFull = false)
    {
        var rows = db.Alerts(date);
        Console.WriteLine($"Alerts for {date:ddd dd-MMM-yyyy}: {rows.Count}");
        foreach (var a in rows)
        {
            string outcome = a.Status == "closed"
                ? $"-> {a.ExitTime} {a.ExitReason} | {a.PnlPerUnit:+0.00;-0.00}/unit | net Rs {a.NetPnlPerLot:N0}/lot"
                : "-> still open";
            string taken = a.Taken switch { 1 => "taken", 0 => "skipped", _ => "not marked" };
            string flags = (a.StopMoved != 0 ? " | stop moved to entry" : "") + (a.Unreliable != 0 ? " | UNRELIABLE (app paused)" : "");
            Console.WriteLine($"  #{a.Id,-4} {a.AlertTime} {a.Strategy,-14} {a.Underlying,-12} entry {a.EntryValue:0.00} {outcome} | {taken}{flags}");
            if (showFull && !string.IsNullOrEmpty(a.AlertText))
            {
                foreach (var line in a.AlertText.Split(Environment.NewLine))
                {
                    Console.WriteLine("        " + line);
                }
            }
        }

        var closed = rows.Where(a => a.Status == "closed").ToList();
        if (closed.Count > 0)
        {
            int Count(string reason) => closed.Count(a => a.ExitReason == reason);
            int other = closed.Count - Count(ExitReasons.Target) - Count(ExitReasons.Stop) - Count(ExitReasons.Breakeven);
            int unreliable = closed.Count(a => a.Unreliable != 0);
            Console.WriteLine($"  Targets {Count(ExitReasons.Target)} | stops {Count(ExitReasons.Stop)} | stopped at entry {Count(ExitReasons.Breakeven)} | " +
                              $"time/other exits {other}{(unreliable > 0 ? $" | {unreliable} unreliable" : "")} | " +
                              $"net Rs {closed.Where(a => a.Unreliable == 0).Sum(a => a.NetPnlPerLot ?? 0):N0} per lot (reliable alerts, 1 lot each)");
        }
    }

    /// <summary>Waits until a time of day today (IST), showing a countdown. Returns at once if already past.</summary>
    public static async Task WaitUntilAsync(TimeSpan timeOfDay, string label, CancellationToken ct)
    {
        bool waited = false;
        while (!ct.IsCancellationRequested && Ist.Now.TimeOfDay < timeOfDay)
        {
            waited = true;
            var left = timeOfDay - Ist.Now.TimeOfDay;
            Console.Write($"\rWaiting for {timeOfDay:hh\\:mm} IST ({label})... {left:hh\\:mm\\:ss} left   ");
            try
            {
                await Task.Delay(1000, ct);
            }
            catch (OperationCanceledException)
            {
                break;
            }
        }
        if (waited)
        {
            Console.WriteLine();
        }
    }

    public static DateOnly? ParseDate(string? text) =>
        text is not null && DateOnly.TryParseExact(text, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var d)
            ? d
            : null;
}

/// <summary>Coverage report used for the Phase 0 gate.</summary>
public static class CoverageReport
{
    private const int SessionMinutes = 375;      // 09:15 to 15:29
    private const int FullSessionThreshold = 370; // a few minutes of slack

    public static void Print(Database db, DateOnly date)
    {
        var (first, last, bars) = db.BarSpan(date);
        Console.WriteLine($"Recording for {date:ddd dd-MMM-yyyy}: {bars:N0} bars, first {first ?? "-"}, last {last ?? "-"}");

        var rows = db.Coverage(date, FullSessionThreshold);
        if (rows.Count == 0)
        {
            Console.WriteLine("No subscriptions recorded for this day.");
            return;
        }

        Console.WriteLine($"{"Role",-16} {"Subscribed",10} {"With data",10} {"Avg min",8} {"Full day",9}");
        foreach (var r in rows)
        {
            Console.WriteLine($"{r.Role,-16} {r.Subscribed,10:N0} {r.WithData,10:N0} {r.AvgMinutes,8:0} {r.FullSession,9:N0}");
        }

        bool pass = true;
        foreach (var role in new[] { "Index", "StockUnderlying" })
        {
            var r = rows.FirstOrDefault(x => x.Role == role);
            if (r is null || r.Subscribed == 0)
            {
                pass = false;
                continue;
            }
            double share = (double)r.FullSession / r.Subscribed;
            if (share < 0.95)
            {
                pass = false;
                Console.WriteLine($"  {role}: only {share:P0} have {FullSessionThreshold}+ of {SessionMinutes} minutes.");
            }
        }

        var niftyToken = db.IndexToken(date, "NIFTY 50");
        if (niftyToken is uint token)
        {
            var gaps = db.GapRanges(date, token);
            if (gaps.Count > 0)
            {
                Console.WriteLine("Missing data (app paused or no connection): " +
                                  string.Join(", ", gaps.Select(g => $"{g.From}-{g.To} ({g.Minutes} min)")));
            }
        }

        Console.WriteLine(pass
            ? "Recording check: PASS (indices and stock underlyings recorded for the full session)."
            : "Recording check: NOT YET (needs a full trading session with no gaps).");
    }
}
