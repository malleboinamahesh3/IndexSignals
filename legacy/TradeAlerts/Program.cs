using System.Buffers.Binary;
using System.Globalization;
using Microsoft.Extensions.Configuration;
using TradeAlerts.Alerts;
using TradeAlerts.App;
using TradeAlerts.Backtest;
using TradeAlerts.Config;
using TradeAlerts.Core;
using TradeAlerts.Data;
using TradeAlerts.Engine;
using TradeAlerts.History;
using TradeAlerts.Kite;
using TradeAlerts.Market;
using TradeAlerts.Recorder;
using TradeAlerts.Strategies;
using TradeAlerts.Util;

CultureInfo.DefaultThreadCurrentCulture = CultureInfo.GetCultureInfo("en-IN");
CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("en-IN");
AlertPrinter.PrepareConsole();

// No command = automatic mode: start once, log in each morning, the app does the rest.
var command = args.Length > 0 ? args[0].ToLowerInvariant() : "auto";
var options = args.Skip(1).ToList();

if (command is "help" or "-h" or "--help")
{
    PrintHelp();
    return 0;
}

if (command == "selftest")
{
    return SelfTest.Run();
}

// Only one copy may record and alert at a time: two copies share the database and Kite's connection limit.
using var singleInstance = new Mutex(initiallyOwned: false, name: "Local\\TradeAlerts_SingleInstance");
bool readOnlyCommand = command is "alerts" or "report" or "check" or "mark" or "study";
bool ownsInstance = false;
if (!readOnlyCommand)
{
    try
    {
        ownsInstance = singleInstance.WaitOne(TimeSpan.Zero);
    }
    catch (AbandonedMutexException)
    {
        ownsInstance = true; // the previous copy closed without releasing it
    }

    if (!ownsInstance)
    {
        Console.WriteLine("TradeAlerts is already running in another window. Use that window; this one will close.");
        Console.WriteLine("(If you can't find it, check the taskbar, or close all TradeAlerts windows and start once.)");
        try
        {
            Thread.Sleep(TimeSpan.FromSeconds(15));
        }
        catch (Exception)
        {
            // ignore
        }
        return 3;
    }
}

// Data lives in a fixed folder (Documents\TradeAlerts) whichever folder the program runs from.
DataLocation.MigrateOldData();
AppLog.Init(DataLocation.Logs);
AppLog.Info($"TradeAlerts started: {(args.Length > 0 ? string.Join(' ', args) : "auto")}");
DataLocation.WarnIfDiskLow();

var configuration = new ConfigurationBuilder()
    .SetBasePath(AppContext.BaseDirectory)
    .AddJsonFile("appsettings.json", optional: false)
    .AddJsonFile(SetupWizard.LocalFileName, optional: true)
    .AddJsonFile(Path.Combine(Directory.GetCurrentDirectory(), SetupWizard.LocalFileName), optional: true)
    .AddJsonFile(Path.Combine(DataLocation.Root, SetupWizard.LocalFileName), optional: true)
    .AddEnvironmentVariables(prefix: "TRADEALERTS_")
    .Build();
var settings = AppSettings.Load(configuration);

using var cts = new CancellationTokenSource();
Console.CancelKeyPress += (_, e) =>
{
    e.Cancel = true;
    Console.WriteLine("Ctrl+C received, finishing up...");
    cts.Cancel();
};

var db = new Database(DataLocation.DatabasePath(settings.Storage.DatabasePath));
var calendar = new TradingCalendar(settings.Market.HolidayDates());

try
{
    switch (command)
    {
        case "auto":
        {
            if (!SetupWizard.EnsureKeys(settings)) return 1;
            await new AutoPilot(settings, db, calendar).RunAsync(cts.Token);
            return 0;
        }

        case "run":
        case "record":
        {
            if (!SetupWizard.EnsureKeys(settings)) return 1;
            bool now = options.Contains("--now");
            var today = Ist.Today;

            if (!now && !calendar.IsTradingDay(today))
            {
                Console.WriteLine($"{today:ddd dd-MMM-yyyy} is not a trading day (weekend or holiday in appsettings.json).");
                Console.WriteLine($"Use '{command} --now' to connect anyway for a test.");
                return 0;
            }
            if (!now && Ist.Now.TimeOfDay >= settings.Recorder.SessionEndTime)
            {
                Console.WriteLine($"Today's session has ended ({settings.Recorder.SessionEnd} IST). Use '{command} --now' to test the connection.");
                return 0;
            }

            using var rest = new KiteRestClient(settings.Kite.ApiKey);
            var token = await KiteLogin.EnsureAccessTokenAsync(settings.Kite, rest, db, forceNew: false, cts.Token);
            var instruments = await Workflows.LoadInstrumentsAsync(db, rest, today, forceDownload: false, cts.Token);
            Workflows.PrintInstrumentSummary(instruments, settings);
            await Workflows.RunSessionAsync(settings, db, calendar, rest, token, instruments,
                alerts: command == "run", startNow: now, cts.Token);
            return 0;
        }

        case "history":
        {
            if (!SetupWizard.EnsureKeys(settings)) return 1;
            int days = IntOption(options, "--days", settings.Auto.FirstRunHistoryDays);
            var today = Ist.Today;
            using var rest = new KiteRestClient(settings.Kite.ApiKey);
            await KiteLogin.EnsureAccessTokenAsync(settings.Kite, rest, db, forceNew: false, cts.Token);
            var instruments = await Workflows.LoadInstrumentsAsync(db, rest, today, forceDownload: false, cts.Token);
            var plan = UniverseBuilder.Build(instruments, today, settings.Recorder);
            var lastSession = Workflows.LastCompletedSession(calendar);
            await new HistoryService(db, rest).EnsureMinuteHistoryAsync(Workflows.HistoryItems(plan), days, lastSession, cts.Token);
            Console.WriteLine($"History is up to date to {lastSession:dd-MMM-yyyy}.");
            return 0;
        }

        case "backtest":
        {
            Workflows.RunBacktest(settings, db, calendar,
                Workflows.ParseDate(StringOption(options, "--from")),
                Workflows.ParseDate(StringOption(options, "--to")),
                StringOption(options, "--strategy") ?? "all");
            return 0;
        }

        case "study":
        {
            // Long-history research export; safe to run while the automatic window is open.
            if (!SetupWizard.EnsureKeys(settings)) return 1;
            int days = IntOption(options, "--days", 730);
            var today = Ist.Today;
            using var rest = new KiteRestClient(settings.Kite.ApiKey);
            await KiteLogin.EnsureAccessTokenAsync(settings.Kite, rest, db, forceNew: false, cts.Token);
            var instruments = await Workflows.LoadInstrumentsAsync(db, rest, today, forceDownload: false, cts.Token);
            var plan = UniverseBuilder.Build(instruments, today, settings.Recorder);
            return await TradeAlerts.Research.StudyExport.RunAsync(rest, db, plan, instruments,
                Workflows.LastCompletedSession(calendar), days, cts.Token);
        }

        case "compare":
        {
            Workflows.RunCompare(settings, db, calendar,
                Workflows.ParseDate(StringOption(options, "--from")),
                Workflows.ParseDate(StringOption(options, "--to")));
            return 0;
        }

        case "alerts":
        {
            var date = options.Count > 0 ? Workflows.ParseDate(options[0]) ?? Ist.Today : Ist.Today;
            Workflows.PrintAlerts(db, date, showFull: options.Contains("--full"));
            return 0;
        }

        case "mark":
        {
            if (options.Count < 2 || !long.TryParse(options[0], out var id) || options[1] is not ("taken" or "skipped"))
            {
                Console.WriteLine("Usage: mark <alert id> taken|skipped     e.g. mark 12 taken");
                return 1;
            }
            bool ok = db.MarkAlert(id, options[1] == "taken");
            Console.WriteLine(ok ? $"Alert #{id} marked {options[1]}." : $"No alert #{id}.");
            return ok ? 0 : 1;
        }

        case "report":
        {
            var to = Workflows.ParseDate(StringOption(options, "--to")) ?? Ist.Today;
            var from = Workflows.ParseDate(StringOption(options, "--from")) ?? to.AddDays(-(IntOption(options, "--days", 1) - 1));
            LiveReport.Print(db, from, to);
            return 0;
        }

        case "check":
        {
            var date = options.Count > 0 ? Workflows.ParseDate(options[0]) ?? Ist.Today : Ist.Today;
            CoverageReport.Print(db, date);
            return 0;
        }

        case "login":
        {
            if (!SetupWizard.EnsureKeys(settings)) return 1;
            using var rest = new KiteRestClient(settings.Kite.ApiKey);
            await KiteLogin.EnsureAccessTokenAsync(settings.Kite, rest, db, forceNew: true, cts.Token);
            return 0;
        }

        case "instruments":
        {
            if (!SetupWizard.EnsureKeys(settings)) return 1;
            using var rest = new KiteRestClient(settings.Kite.ApiKey);
            await KiteLogin.EnsureAccessTokenAsync(settings.Kite, rest, db, forceNew: false, cts.Token);
            var instruments = await Workflows.LoadInstrumentsAsync(db, rest, Ist.Today, forceDownload: true, cts.Token);
            Workflows.PrintInstrumentSummary(instruments, settings);
            return 0;
        }

        default:
            Console.WriteLine($"Unknown command '{command}'.");
            PrintHelp();
            return 1;
    }
}
catch (OperationCanceledException)
{
    Console.WriteLine("Stopped.");
    return 0;
}
catch (KiteApiException ex)
{
    Console.WriteLine(ex.Message);
    if (ex.IsTokenError)
    {
        Console.WriteLine("Log in to Kite again (start the app, or run 'login').");
    }
    return 2;
}

// ---------------------------------------------------------------- helpers

static string? StringOption(List<string> options, string name)
{
    int i = options.IndexOf(name);
    return i >= 0 && i + 1 < options.Count ? options[i + 1] : null;
}

static int IntOption(List<string> options, string name, int fallback) =>
    int.TryParse(StringOption(options, name), out var v) && v > 0 ? v : fallback;

static void PrintHelp()
{
    Console.WriteLine("""
        TradeAlerts - intraday option alerts for NIFTY, SENSEX and F&O stocks (alerts only, never places orders)

        Normal use: start the app with no command (or double-click Start-TradeAlerts.bat) and leave it open.
          It asks for your Kite key once, then each trading day logs you in at 08:30, gives alerts and
          records data 09:14-15:31, and prints the day's report after the close. While it runs you can type:
          mark <id> taken | mark <id> skipped | alerts | alerts --full | report | results
          (and after 15:45: backtest | compare)
          Data, logs and daily summaries are kept in Documents\TradeAlerts.

        Individual commands (optional, for manual use):
          run [--now]       One session of alerts + recording (--now: start immediately, until Ctrl+C)
          record [--now]    One session of recording only
          alerts [date]     A day's alerts and paper outcomes (--full for full text)
          mark <id> taken   Record that you traded an alert (or: skipped)
          report            Paper results vs backtest (--days N, or --from/--to yyyy-MM-dd)
          history           Download 1-minute history (--days N)
          backtest          --strategy I1|R1|I2|I3|all  --from yyyy-MM-dd  --to yyyy-MM-dd
          compare           R1 old rules vs each new rule, on the same days (--from/--to)
          study             download ~2 years of 1-minute history (--days 730) into a research file
          login             Force a fresh Kite login
          instruments       Download today's instruments; show lot sizes and expiries
          check [date]      Recording coverage report
          selftest          Offline checks and a sample alert
        """);
}

/// <summary>Offline checks: tick parser, bar builder, option math, calendar, and an end-to-end R1 alert.</summary>
static class SelfTest
{
    private static int _failures;

    private static void Check(bool ok, string what)
    {
        Console.WriteLine($"  {(ok ? "PASS" : "FAIL")}  {what}");
        if (!ok)
        {
            _failures++;
        }
    }

    public static int Run()
    {
        _failures = 0;
        TickParserChecks();
        BarChecks();
        OptionMathChecks();
        var calendar = CalendarChecks();
        StrategyChecks(calendar);

        Console.WriteLine();
        Console.WriteLine(_failures == 0 ? "All self-tests passed." : $"{_failures} self-test(s) failed.");
        return _failures == 0 ? 0 : 1;
    }

    private static void TickParserChecks()
    {
        Console.WriteLine("Tick parser:");
        // Token 12345602: low byte is 2 (NFO segment) -> prices are in paise (/100).
        uint optionToken = 12345602;
        var full = new byte[184];
        WriteU32(full, 0, optionToken);
        WriteI32(full, 4, 14250);          // LTP 142.50
        WriteI32(full, 16, 1_234_500);     // volume
        WriteI32(full, 48, 987_650);       // OI
        WriteI32(full, 60, 1_794_200_000); // exchange timestamp
        WriteI32(full, 64, 1300);          // best bid qty
        WriteI32(full, 68, 14230);         // best bid 142.30
        WriteI32(full, 124, 975);          // best ask qty
        WriteI32(full, 128, 14250);        // best ask 142.50

        var ltpOnly = new byte[8];
        WriteU32(ltpOnly, 0, 256265);
        WriteI32(ltpOnly, 4, 2_564_020);   // 25,640.20

        var frame = new byte[2 + 2 + full.Length + 2 + ltpOnly.Length];
        BinaryPrimitives.WriteUInt16BigEndian(frame.AsSpan(0), 2);
        BinaryPrimitives.WriteUInt16BigEndian(frame.AsSpan(2), (ushort)full.Length);
        full.CopyTo(frame, 4);
        BinaryPrimitives.WriteUInt16BigEndian(frame.AsSpan(4 + full.Length), (ushort)ltpOnly.Length);
        ltpOnly.CopyTo(frame, 6 + full.Length);

        var received = new DateTime(2026, 11, 11, 4, 18, 10, DateTimeKind.Utc); // 09:48:10 IST
        var ticks = TickParser.Parse(frame, received);
        Check(ticks.Count == 2, "frame with two packets gives two ticks");
        if (ticks.Count == 2)
        {
            var t = ticks[0];
            Check(t.Token == optionToken, "token read");
            Check(Math.Abs(t.LastPrice - 142.50) < 1e-9, "last price 142.50");
            Check(t.Volume == 1_234_500, "volume");
            Check(t.OpenInterest == 987_650, "open interest");
            Check(Math.Abs(t.BestBid - 142.30) < 1e-9 && t.BidQty == 1300, "best bid and quantity");
            Check(Math.Abs(t.BestAsk - 142.50) < 1e-9 && t.AskQty == 975, "best ask and quantity");
            Check(t.ExchangeTimeUtc is not null, "exchange timestamp");
            Check(Math.Abs(ticks[1].LastPrice - 25640.20) < 1e-6, "LTP-only packet (index style price)");
        }
        Check(TickParser.Parse(new byte[] { 0 }, received).Count == 0, "1-byte heartbeat ignored");

        Console.WriteLine("Login helper:");
        Check(KiteLogin.ExtractRequestToken("https://127.0.0.1/?action=login&type=login&status=success&request_token=AbC123xyz") == "AbC123xyz",
            "request_token read from redirect URL");
        Check(KiteLogin.ExtractRequestToken("AbC123xyz") == "AbC123xyz", "bare request_token accepted");
    }

    private static void BarChecks()
    {
        Console.WriteLine("Minute bars:");
        var agg = new MinuteBarAggregator();
        DateTime At(int minute, int second) => new DateTime(2026, 11, 11, 4, minute, second, DateTimeKind.Utc);
        agg.OnTick(new Tick(1, 100, 10, 0, 0, 0, 0, 0, null, At(18, 1)));
        agg.OnTick(new Tick(1, 105, 20, 0, 0, 0, 0, 0, null, At(18, 30)));
        agg.OnTick(new Tick(1, 98, 30, 0, 0, 0, 0, 0, null, At(18, 50)));
        agg.OnTick(new Tick(1, 101, 40, 0, 0, 0, 0, 0, null, At(19, 5)));

        var closed = agg.Drain(Ist.MinuteOf(At(19, 10)), flushAll: false);
        Check(closed.Count == 1, "one finished bar after the minute rolls over");
        if (closed.Count == 1)
        {
            var b = closed[0];
            Check(b.Open == 100 && b.High == 105 && b.Low == 98 && b.Close == 98, "OHLC 100/105/98/98");
            Check(b.Volume == 30 && b.Ticks == 3, "volume and tick count");
            Check(Ist.MinuteKey(b.MinuteIst) == "2026-11-11 09:48", "bar minute in IST (09:48)");
        }

        var rest = agg.Drain(Ist.MinuteOf(At(19, 10)), flushAll: true);
        Check(rest.Count == 1 && rest[0].Open == 101, "open bar flushed at shutdown");
    }

    private static void OptionMathChecks()
    {
        Console.WriteLine("Option math:");
        double years = 7 / 365.0, rate = 0.065;
        double call = OptionMath.Price(true, 25000, 25000, years, rate, 0.13);
        double put = OptionMath.Price(false, 25000, 25000, years, rate, 0.13);
        double parity = call - put - (25000 - 25000 * Math.Exp(-rate * years));
        Check(Math.Abs(parity) < 0.01, $"put-call parity (call {call:0.00}, put {put:0.00})");

        double price = OptionMath.Price(true, 25000, 25200, years, rate, 0.18);
        var iv = OptionMath.ImpliedVol(true, 25000, 25200, years, rate, price);
        Check(iv is double v && Math.Abs(v - 0.18) < 0.001, "implied volatility round trip (18%)");

        double delta = OptionMath.Delta(true, 25000, 25000, years, rate, 0.13);
        Check(delta > 0.5 && delta < 0.56, $"at-the-money call delta just above 0.5 ({delta:0.000})");
        Check(OptionMath.ThetaPerDay(true, 25000, 25000, years, rate, 0.13) < 0, "long call theta is negative");
        Check(Math.Abs(OptionMath.NormCdf(1.96) - 0.975) < 0.0005, "normal distribution");
    }

    private static TradingCalendar CalendarChecks()
    {
        Console.WriteLine("Calendar:");
        var calendar = new TradingCalendar(new HashSet<DateOnly> { new(2026, 11, 10), new(2026, 11, 24), new(2026, 12, 25) });
        Check(calendar.TradingDaysInclusive(new DateOnly(2026, 11, 9), new DateOnly(2026, 11, 23)) == 10,
            "9 to 23 Nov 2026 is 10 trading days (matches your sample alert)");
        Check(calendar.MonthlyExpiries(new DateOnly(2026, 11, 9), DayOfWeek.Tuesday, 1)[0] == new DateOnly(2026, 11, 23),
            "Nov 2026 stock expiry moves to Mon 23 Nov (24 Nov holiday)");
        Check(calendar.WeeklyExpiries(new DateOnly(2026, 11, 9), DayOfWeek.Tuesday, 1)[0] == new DateOnly(2026, 11, 9),
            "this week's NIFTY expiry is Mon 9 Nov (10 Nov holiday)");
        Check(calendar.WeeklyExpiries(new DateOnly(2026, 11, 11), DayOfWeek.Thursday, 1)[0] == new DateOnly(2026, 11, 12),
            "SENSEX weekly expiry Thu 12 Nov");
        return calendar;
    }

    /// <summary>A made-up session: SBIN, six flat past days at 1010-1015, then 3.5x volume today.</summary>
    private static (UnderlyingState Sbin, BacktestView View) MakeSession(TradingCalendar calendar)
    {
        var sbin = new UnderlyingState("SBIN", 1, isIndex: false);
        var past = new List<IReadOnlyList<Candle>>();
        for (int day = 0; day < 6; day++)
        {
            var sessionStart = new DateTime(2026, 11, 2, 9, 15, 0).AddDays(day);
            double px = day == 5 ? 1015 : 1010;
            var candles = new List<Candle>();
            for (int i = 0; i < 375; i++)
            {
                candles.Add(new Candle(sessionStart.AddMinutes(i), px, px + 2, px - 2, px, 1000, 0));
            }
            past.Add(candles);
        }
        sbin.LoadHistory(past, 20);

        var expiry = new DateOnly(2026, 11, 23);
        var contracts = new List<Instrument>();
        for (double k = 980; k <= 1100; k += 10)
        {
            foreach (var type in new[] { "CE", "PE" })
            {
                contracts.Add(new Instrument(0, 0, $"SBIN26NOV{k:0}{type}", "SBIN", 0, expiry, k, 0.05, 750, type, "MODEL", "MODEL"));
            }
        }

        var states = new Dictionary<string, UnderlyingState> { ["SBIN"] = sbin };
        var view = new BacktestView(new DateOnly(2026, 11, 11), states,
            new Dictionary<string, List<Instrument>> { ["SBIN"] = contracts }, null, calendar, 0.065, new BacktestSettings());
        return (sbin, view);
    }

    /// <summary>Feeds minutes 09:15 onwards; price(i) gives the close of minute i. Returns alerts and R1's notes.</summary>
    private static (List<Signal> Signals, List<string> Notes) RunSession(R1EarlyMomentum r1, UnderlyingState sbin, BacktestView view,
        int minutes, Func<int, double> price, double volume = 4500)
    {
        var signals = new List<Signal>();
        var notes = new List<string>();
        var start = new DateTime(2026, 11, 11, 9, 15, 0);
        for (int i = 0; i < minutes; i++)
        {
            var minute = start.AddMinutes(i);
            double px = price(i);
            sbin.OnMinute(minute, px - 0.5, px + 0.2, px - 0.8, px, volume);
            view.NowIst = minute.AddMinutes(1);
            view.UpdateBreadth();
            signals.AddRange(r1.OnMinute(view));
            notes.AddRange(r1.TakeNotes());
        }
        return (signals, notes);
    }

    /// <summary>The R1 rules as they ran up to 11-Nov-2026 (alert each stock as soon as it qualifies).</summary>
    private static R1Settings LegacyR1() => new()
    {
        DecisionTime = "",
        MinPullbackFromExtremePct = 0,
        MaxIvPct = 0,
        ExitBy = "15:00",
        MaxAlertsPerDay = 10,
        BreakevenTriggerPct = 0,
        MinRelativeVolume = 2.5,
        MinBreadthForCalls = 65,
        MaxBreadthForPuts = 35,
        TargetPct = 25,
        StopPct = 18,
        TrailStepPct = 0,
        GradeB = new R1TierSettings { Enabled = false },
        Watch = new R1TierSettings { Enabled = false }
    };

    private static void StrategyChecks(TradingCalendar calendar)
    {
        Console.WriteLine("R1, old rules, on a made-up session (SBIN up ~2.9% by 10:00 on 4.5x volume):");
        var (sbin, view) = MakeSession(calendar);
        Check(sbin.PrevClose == 1015 && sbin.PrevHigh == 1017 && sbin.Profile is not null, "previous close, high and volume profile");

        var (signals, _) = RunSession(new R1EarlyMomentum(LegacyR1()), sbin, view, 46, i => 1015 + 30.0 * (i + 1) / 46);
        Check(signals.Count == 1, "exactly one alert");
        if (signals.Count == 1)
        {
            var s = signals[0];
            var leg = s.Legs[0];
            Check(s.Kind == SignalKind.BuyCall && s.TimeIst.TimeOfDay == new TimeSpan(10, 0, 0), "BUY CALL at 10:00");
            Check(leg.Greeks is { } g && Math.Abs(g.Delta) >= 0.55 && Math.Abs(g.Delta) <= 0.65, "picked option delta is 0.55-0.65");
            Check(s.TradingDaysToExpiry == 9, "9 trading days from 11 to 23 Nov");
            Check(s.BreakevenTriggerPnl is null, "old rules: no stop move");

            // Paper exit: premium jumps 30% -> target.
            var tracker = new PositionTracker();
            tracker.Add(1, s);
            double up = leg.EntryPrice * 1.30;
            var exits = tracker.Evaluate(view.NowIst.AddMinutes(30), _ => new OptionQuote(up, up, up + 0.05, 0, 0), _ => null);
            Check(exits.Count == 1 && exits[0].ExitReason == ExitReasons.Target, "paper position closes at target");
            if (exits.Count == 1)
            {
                var (_, charges, net) = new CostModel(new CostSettings()).Evaluate(s, exits[0].ExitPrices);
                Check(charges > 0 && net < exits[0].PnlPerUnit * s.LotSize, $"costs applied (charges Rs {charges:N0}, net Rs {net:N0} per lot)");
            }
        }

        Console.WriteLine("R1, a stock that only starts moving after 10:15 (flat until 10:15, then up ~2.9% by 10:35):");
        Func<int, double> lateMover = i => i < 60 ? 1016 : 1016 + 29.0 * Math.Min(i - 59, 20) / 20;
        (sbin, view) = MakeSession(calendar);
        var (lateV5, _) = RunSession(new R1EarlyMomentum(new R1Settings { KeepScanningUntil = "" }), sbin, view, 81, lateMover);
        Check(lateV5.Count == 0, "v5 rule (decide once at 10:15): missed");
        (sbin, view) = MakeSession(calendar);
        var (lateV6, lateNotes) = RunSession(new R1EarlyMomentum(new R1Settings()), sbin, view, 81, lateMover);
        Check(lateV6.Count == 1 && lateV6[0].TimeIst.TimeOfDay > new TimeSpan(10, 15, 0) && lateV6[0].TimeIst.TimeOfDay <= new TimeSpan(10, 45, 0),
            $"v6 rule (keep checking until 10:45): alerted{(lateV6.Count == 1 ? $" at {lateV6[0].TimeIst:HH:mm}" : "")}");
        Check(lateNotes.Any(n => n.Contains("checking every minute")) && lateNotes.Any(n => n.Contains("qualified after")), "notes explain the wait and the later alert");

        Console.WriteLine("R1, ranked rules (top 4 at 10:15) with the optional checks on (not at the day high, stop to entry at +12%):");
        var r1Settings = new R1Settings { MinPullbackFromExtremePct = 0.2, BreakevenTriggerPct = 12, TrailStepPct = 0, TargetPct = 25, StopPct = 18 };

        // Still pushing to new highs at 10:15 -> skipped as "right at the day high".
        (sbin, view) = MakeSession(calendar);
        var (atHigh, atHighNotes) = RunSession(new R1EarlyMomentum(r1Settings), sbin, view, 61, i => 1015 + 30.0 * (i + 1) / 61);
        Check(atHigh.Count == 0, "no alert for a stock sitting at its day high");
        Check(atHighNotes.Any(n => n.Contains("right at the day high")), "the reason is printed");

        // Up to 1045 by 10:00, then holding ~0.3% below the high until 10:15 -> one alert at 10:15.
        (sbin, view) = MakeSession(calendar);
        var (ranked, rankedNotes) = RunSession(new R1EarlyMomentum(r1Settings), sbin, view, 61,
            i => i < 45 ? 1015 + 30.0 * (i + 1) / 45 : 1042);
        Check(ranked.Count == 1, "exactly one alert");
        Check(rankedNotes.Any(n => n.Contains("alerted the strongest 1")), "decision note printed");
        if (ranked.Count != 1)
        {
            return;
        }

        var r = ranked[0];
        var rLeg = r.Legs[0];
        Check(r.TimeIst.TimeOfDay == new TimeSpan(10, 15, 0), "alert at 10:15");
        Check(r.ExitBy == new TimeSpan(15, 0, 0), "exit by 15:00");
        Check(r.BreakevenTriggerPnl is double t && Math.Abs(t - r.EntryValue * 0.12) < 0.01, "stop moves at +12%");

        Console.WriteLine("  Sample alert (modelled prices):");
        foreach (var line in AlertPrinter.FormatEntry(1, r, 5000))
        {
            Console.WriteLine("    " + line);
        }

        // +14%: stop moves to entry, position stays open; then back to entry: closed at the moved stop.
        var paper = new PositionTracker();
        paper.Add(2, r);
        var moved = new List<PaperPosition>();
        double plus14 = rLeg.EntryPrice * 1.14;
        var none = paper.Evaluate(view.NowIst.AddMinutes(10), _ => new OptionQuote(plus14, plus14, plus14 + 0.05, 0, 0), _ => null, stopMoved: moved);
        Check(none.Count == 0 && moved.Count == 1 && moved[0].StopMoved, "at +14% the stop moves to entry, trade stays open");
        if (moved.Count == 1)
        {
            foreach (var line in AlertPrinter.FormatStopMove(moved[0], view.NowIst.AddMinutes(10)))
            {
                Console.WriteLine("    " + line);
            }
        }

        double back = rLeg.EntryPrice - 0.05;
        var beExit = paper.Evaluate(view.NowIst.AddMinutes(20), _ => new OptionQuote(back, back, back + 0.05, 0, 0), _ => null);
        Check(beExit.Count == 1 && beExit[0].ExitReason == ExitReasons.Breakeven, "falls back to entry: closed at the moved stop, not at -18%");
        if (beExit.Count == 1)
        {
            foreach (var line in AlertPrinter.FormatExit(beExit[0]))
            {
                Console.WriteLine("    " + line);
            }
        }

        TrailingChecks(calendar);
        GradeChecks(calendar);
    }

    /// <summary>Grade B fires only when no grade-A stock qualifies (here volume 3.8x: below A's 4x, above B's 3.5x).</summary>
    private static void GradeChecks(TradingCalendar calendar)
    {
        Console.WriteLine("R1 grade B (no grade-A stock today; SBIN +3.3% on 3.8x volume):");
        var (sbin, view) = MakeSession(calendar);
        var (signals, notes) = RunSession(new R1EarlyMomentum(new R1Settings()), sbin, view, 70,
            i => 1015 + 33.5 * Math.Min(i + 1, 60) / 60, volume: 3800);
        Check(signals.Count == 1 && signals[0].StrategyId == "R1B", "one grade-B alert");
        Check(notes.Any(n => n.Contains("grade-B")), "note says it is grade B");
        if (signals.Count == 1)
        {
            Check(signals[0].TrailStepPnl is double st && Math.Abs(st - signals[0].EntryValue * 0.08) < 0.01, "grade B trails in 8% steps");
        }
    }

    /// <summary>v8 default exits: stop -22%, then a step trailing stop (at +10% to +4%, at +20% to +14%, ...).</summary>
    private static void TrailingChecks(TradingCalendar calendar)
    {
        Console.WriteLine("R1, v8 default rules (volume 4x, breadth 75%, trailing stop):");
        var (sbin, view) = MakeSession(calendar);
        var (signals, _) = RunSession(new R1EarlyMomentum(new R1Settings()), sbin, view, 61,
            i => i < 45 ? 1015 + 30.0 * (i + 1) / 45 : 1042);
        Check(signals.Count == 1, "one alert");
        if (signals.Count != 1)
        {
            return;
        }

        var s = signals[0];
        double e = s.Legs[0].EntryPrice;
        Check(s.TrailStepPnl is double st && Math.Abs(st - e * 0.10) < 0.01 && Math.Abs(s.StopPnl + e * 0.22) < 0.01, "stop -22%, trailing step 10%");
        foreach (var line in AlertPrinter.FormatEntry(9, s, 5000))
        {
            Console.WriteLine("    " + line);
        }

        var paper = new PositionTracker();
        paper.Add(9, s);
        OptionQuote At(double pct) { double v = e * (1 + pct / 100); return new OptionQuote(v, v, v + 0.05, 0, 0); }

        var moved = new List<PaperPosition>();
        var none = paper.Evaluate(view.NowIst.AddMinutes(5), _ => At(13), _ => null, stopMoved: moved);
        Check(none.Count == 0 && moved.Count == 1 && moved[0].RaisedStopPnl is double r1 && Math.Abs(r1 - e * 0.04) < 0.01,
            "at +13% the stop is raised to +4%");
        if (moved.Count == 1)
        {
            foreach (var line in AlertPrinter.FormatStopMove(moved[0], view.NowIst.AddMinutes(5)))
            {
                Console.WriteLine("    " + line);
            }
        }

        moved.Clear();
        paper.Evaluate(view.NowIst.AddMinutes(10), _ => At(24), _ => null, stopMoved: moved);
        Check(moved.Count == 1 && moved[0].RaisedStopPnl is double r2 && Math.Abs(r2 - e * 0.14) < 0.01, "at +24% the stop is raised to +14%");

        var exit = paper.Evaluate(view.NowIst.AddMinutes(15), _ => At(12), _ => null);
        Check(exit.Count == 1 && exit[0].ExitReason == ExitReasons.Trail && exit[0].PnlPerUnit > 0, "falls back to +12%: closed by the trailing stop with profit");
        if (exit.Count == 1)
        {
            foreach (var line in AlertPrinter.FormatExit(exit[0]))
            {
                Console.WriteLine("    " + line);
            }
        }
    }

    private static void WriteU32(byte[] buffer, int offset, uint value) =>
        BinaryPrimitives.WriteUInt32BigEndian(buffer.AsSpan(offset), value);

    private static void WriteI32(byte[] buffer, int offset, int value) =>
        BinaryPrimitives.WriteInt32BigEndian(buffer.AsSpan(offset), value);
}
