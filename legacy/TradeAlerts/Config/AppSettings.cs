using System.Globalization;
using Microsoft.Extensions.Configuration;

namespace TradeAlerts.Config;

public sealed class AppSettings
{
    public KiteSettings Kite { get; set; } = new();
    public StorageSettings Storage { get; set; } = new();
    public RecorderSettings Recorder { get; set; } = new();
    public MarketSettings Market { get; set; } = new();
    public HistorySettings History { get; set; } = new();
    public StrategySettings Strategies { get; set; } = new();
    public AlertSettings Alerts { get; set; } = new();
    public CostSettings Costs { get; set; } = new();
    public BacktestSettings Backtest { get; set; } = new();
    public AutoSettings Auto { get; set; } = new();

    public static AppSettings Load(IConfiguration configuration)
    {
        var settings = new AppSettings();
        configuration.Bind(settings);
        return settings;
    }
}

public static class Hm
{
    /// <summary>Parses "HH:mm" into a time of day.</summary>
    public static TimeSpan Parse(string value) =>
        TimeSpan.ParseExact(value, @"hh\:mm", CultureInfo.InvariantCulture);
}

public sealed class KiteSettings
{
    public string ApiKey { get; set; } = "";
    public string ApiSecret { get; set; } = "";

    /// <summary>
    /// Port the app listens on for Kite's login redirect. Set your Kite app's Redirect URL to
    /// http://127.0.0.1:{LoginPort}/kite and the login is picked up without pasting anything.
    /// </summary>
    public int LoginPort { get; set; } = 5005;
}

/// <summary>Automatic mode (the default when the app starts with no command).</summary>
public sealed class AutoSettings
{
    /// <summary>When to ask for the Kite login and prepare on trading days (IST).</summary>
    public string PrepareAt { get; set; } = "08:30";
    public int FirstRunHistoryDays { get; set; } = 150;
    public int BacktestEveryDays { get; set; } = 7;
    public int BacktestDays { get; set; } = 90;
    public int ReportDays { get; set; } = 20;

    /// <summary>Stops Windows from sleeping while the app runs (the screen can still turn off).</summary>
    public bool KeepPcAwake { get; set; } = true;
}

public sealed class StorageSettings
{
    /// <summary>Empty = Documents\TradeAlerts\tradealerts.db. A relative path is taken inside Documents\TradeAlerts.</summary>
    public string DatabasePath { get; set; } = "";
}

public sealed class RecorderSettings
{
    public int IndexStrikesEachSide { get; set; } = 10;
    public int IndexExpiries { get; set; } = 2;
    public int StockStrikesEachSide { get; set; } = 3;
    public int StockNextExpiryWithinDays { get; set; } = 7;
    public int RecenterMinutes { get; set; } = 5;
    public string SessionStart { get; set; } = "09:14";
    public string SessionEnd { get; set; } = "15:31";

    public TimeSpan SessionStartTime => Hm.Parse(SessionStart);
    public TimeSpan SessionEndTime => Hm.Parse(SessionEnd);
}

public sealed class MarketSettings
{
    public List<string> Holidays { get; set; } = new();

    public HashSet<DateOnly> HolidayDates()
    {
        var set = new HashSet<DateOnly>();
        foreach (var h in Holidays)
        {
            if (DateOnly.TryParseExact(h, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var d))
            {
                set.Add(d);
            }
        }
        return set;
    }

    public bool IsTradingDay(DateOnly date) =>
        date.DayOfWeek is not (DayOfWeek.Saturday or DayOfWeek.Sunday) && !HolidayDates().Contains(date);
}

public sealed class HistorySettings
{
    /// <summary>Calendar days of 1-minute history kept up to date for live trading (volume profile, previous day).</summary>
    public int LiveLookbackDays { get; set; } = 40;

    /// <summary>Past sessions averaged for "volume vs usual for this time".</summary>
    public int VolumeProfileDays { get; set; } = 20;
}

public sealed class StrategySettings
{
    public double RiskFreeRate { get; set; } = 0.065;
    public I1Settings I1 { get; set; } = new();
    public R1Settings R1 { get; set; } = new();
    public IXSettings IX { get; set; } = new();
    public I2Settings I2 { get; set; } = new();
    public I3Settings I3 { get; set; } = new();
}

public sealed class I1Settings
{
    /// <summary>Off from v10: replaced by IX (every-day index alerts, expiry days included).</summary>
    public bool Enabled { get; set; } = false;
    public string EntryStart { get; set; } = "09:30";
    public string EntryEnd { get; set; } = "11:30";
    public double MinDelta { get; set; } = 0.55;
    public double MaxDelta { get; set; } = 0.65;
    public double MaxSpreadPct { get; set; } = 1.0;
    public double TargetPct { get; set; } = 25;
    public double StopPct { get; set; } = 18;
    public string ExitBy { get; set; } = "15:00";
    public double MaxVixJumpPct { get; set; } = 5;
    public bool RequireOiConfirmation { get; set; } = true;
    public int OiStrikesEachSide { get; set; } = 3;

    /// <summary>Only alert NIFTY on NIFTY's expiry day and SENSEX on SENSEX's expiry day.</summary>
    public bool ExpiryDayOnly { get; set; } = true;

    /// <summary>
    /// The "back inside the range" exit needs a 1-minute candle to close this % inside the range edge
    /// (0 = any close back inside). Stops the exits within 1-2 minutes seen up to 17-Nov.
    /// </summary>
    public double InvalidationBufferPct { get; set; } = 0.2;

    /// <summary>Move the stop up once the premium is this % in profit. 0 = off.</summary>
    public double BreakevenTriggerPct { get; set; } = 0;

    /// <summary>Where the stop moves to, % above entry (0 = the entry price).</summary>
    public double BreakevenStopPct { get; set; } = 0;
}

public sealed class R1Settings
{
    public bool Enabled { get; set; } = true;

    /// <summary>
    /// Time of the single daily decision (IST). At that minute the stocks showing momentum are ranked by
    /// relative volume and only the strongest MaxAlertsPerDay are alerted. Empty = alert each stock as soon as
    /// it qualifies between ScanStart and ScanEnd (the rules used up to 11-Nov-2026).
    /// </summary>
    public string DecisionTime { get; set; } = "10:15";

    /// <summary>
    /// After the 10:15 decision, keep checking every minute until this time and alert stocks that qualify
    /// later, while fewer than MaxAlertsPerDay have been alerted. Empty = decide once only (v5 rule).
    /// </summary>
    public string KeepScanningUntil { get; set; } = "10:45";
    public string ScanStart { get; set; } = "10:00";
    public string ScanEnd { get; set; } = "10:30";
    public double MinChangePct { get; set; } = 2.5;
    public double MinRelativeVolume { get; set; } = 4.0;
    public double MaxDistanceFromDayExtremePct { get; set; } = 0.5;

    /// <summary>Skip a stock still sitting right at its day high (low): it must be at least this % below it. 0 = off.</summary>
    public double MinPullbackFromExtremePct { get; set; } = 0;

    /// <summary>Skip stocks already up (down) more than this %. 0 = off.</summary>
    public double MaxChangePct { get; set; } = 0;

    /// <summary>Skip when the chosen option's implied volatility is above this %. 0 = off.</summary>
    public double MaxIvPct { get; set; } = 0;
    public double MinBreadthForCalls { get; set; } = 75;
    public double MaxBreadthForPuts { get; set; } = 25;
    public double MinDelta { get; set; } = 0.55;
    public double MaxDelta { get; set; } = 0.65;
    public double MaxSpreadPct { get; set; } = 1.5;
    public double TargetPct { get; set; } = 60;
    public double StopPct { get; set; } = 22;
    public string ExitBy { get; set; } = "15:00";
    public int NextMonthIfTradingDaysLeft { get; set; } = 5;
    public int MaxAlertsPerDay { get; set; } = 4;

    /// <summary>Move the stop up once the premium is this % in profit. 0 = off (the backtest has not shown it helps yet).</summary>
    public double BreakevenTriggerPct { get; set; } = 0;

    /// <summary>Where the stop moves to, % above entry (0 = the entry price).</summary>
    public double BreakevenStopPct { get; set; } = 0;

    /// <summary>
    /// Step trailing stop on the premium: every time the trade reaches another +TrailStepPct, the stop moves to
    /// that level minus TrailGapPct (at +10% to +4%, at +20% to +14%, ...). 0 = off. Chosen from the 2-year study
    /// (Dec-2024 to Nov-2026): with the filters above it won ~67% of alerts in both halves of the period.
    /// </summary>
    public double TrailStepPct { get; set; } = 10;
    public double TrailGapPct { get; set; } = 6;

    /// <summary>
    /// Grade B: on a day with no grade-A alert yet, one "strong single" stock between From and Until.
    /// 2-year study: about 66% of these made money (both halves of the period), on roughly half of the
    /// days without a grade-A alert.
    /// </summary>
    public R1TierSettings GradeB { get; set; } = new();

    /// <summary>
    /// Watch pick: on a day with no grade-A or grade-B alert by 11:00, the best remaining mover, clearly marked
    /// WATCH ONLY. 2-year study: about 54% made money but they lost on average - for watching/paper, not trading.
    /// </summary>
    public R1TierSettings Watch { get; set; } = new()
    {
        From = "11:00",
        Until = "11:15",
        MinChangePct = 2.0,
        MinRelativeVolume = 2.0,
        MinBreadthForCalls = 50,
        MaxBreadthForPuts = 50,
        MaxDistanceFromDayExtremePct = 1.0
    };
}

/// <summary>Rules for one extra R1 alert grade (one alert a day at most).</summary>
public sealed class R1TierSettings
{
    public bool Enabled { get; set; } = true;
    public string From { get; set; } = "10:15";
    public string Until { get; set; } = "11:00";
    public double MinChangePct { get; set; } = 3.0;
    public double MinRelativeVolume { get; set; } = 3.5;
    public double MinBreadthForCalls { get; set; } = 60;
    public double MaxBreadthForPuts { get; set; } = 40;
    public double MaxDistanceFromDayExtremePct { get; set; } = 0.5;
    public double TargetPct { get; set; } = 60;
    public double StopPct { get; set; } = 22;
    public double TrailStepPct { get; set; } = 8;
    public double TrailGapPct { get; set; } = 5;
}

/// <summary>IX: every-day NIFTY / SENSEX option buying (breadth thrust and 30-minute range breakout).</summary>
public sealed class IXSettings
{
    public bool Enabled { get; set; } = true;

    public bool BreadthEnabled { get; set; } = true;
    public string BreadthIndices { get; set; } = "NIFTY,SENSEX";
    public string BreadthFrom { get; set; } = "10:01";
    public string BreadthUntil { get; set; } = "10:16";
    public double MinBreadthForCalls { get; set; } = 65;
    public double MaxBreadthForPuts { get; set; } = 35;

    /// <summary>Index move since the 09:15 close, % of yesterday's close.</summary>
    public double MinMovePct { get; set; } = 0.2;

    /// <summary>The breakout is NIFTY only: for SENSEX it lost money in the study.</summary>
    public bool OrbEnabled { get; set; } = true;
    public string OrbIndices { get; set; } = "NIFTY";
    public int OrbRangeMinutes { get; set; } = 30;
    public string OrbUntil { get; set; } = "13:00";
    public double OrbBreakPct { get; set; } = 0.1;
    public double OrbInsidePct { get; set; } = 0.25;

    public double MinDelta { get; set; } = 0.50;
    public double MaxDelta { get; set; } = 0.65;
    public double MaxSpreadPct { get; set; } = 1.0;
    public double TargetPct { get; set; } = 80;
    public double StopPct { get; set; } = 25;
    public double TrailStepPct { get; set; } = 10;
    public double TrailGapPct { get; set; } = 6;
    public string ExitBy { get; set; } = "15:00";
}

public sealed class I2Settings
{
    /// <summary>Off: this strategy sells options (credit spread).</summary>
    public bool Enabled { get; set; } = false;
    public string EntryStart { get; set; } = "10:00";
    public string EntryEnd { get; set; } = "13:00";
    public double MaxVixMovePct { get; set; } = 3;
    public double MaxDistanceFromVwapPct { get; set; } = 0.3;
    public double WingPct { get; set; } = 0.8;
    public double MaxSpreadPct { get; set; } = 2.0;
    public double TakeProfitPctOfCredit { get; set; } = 50;
    public double StopLossPctOfCredit { get; set; } = 100;
    public string ExitBy { get; set; } = "15:10";
}

public sealed class I3Settings
{
    /// <summary>Off: the butterfly has sold legs.</summary>
    public bool Enabled { get; set; } = false;
    public string EntryStart { get; set; } = "11:00";
    public string EntryEnd { get; set; } = "13:30";
    public double MaxDistanceFromVwapPct { get; set; } = 0.3;
    public double NiftyWing { get; set; } = 100;
    public double SensexWing { get; set; } = 300;
    public double TargetMultipleOfDebit { get; set; } = 2;
    public double MaxSpreadPct { get; set; } = 3.0;
    public string ExitBy { get; set; } = "15:00";
}

public sealed class AlertSettings
{
    /// <summary>Adds a "your call" note when 1 lot risks more than this many rupees. 0 turns the note off.</summary>
    public double RiskNoteThreshold { get; set; } = 5000;
    public bool Beep { get; set; } = true;
}

/// <summary>Charges per option leg. Check current rates with Zerodha's brokerage calculator; they change.</summary>
public sealed class CostSettings
{
    public double BrokeragePerOrder { get; set; } = 20;
    public double SttSellPct { get; set; } = 0.1;
    public double ExchangePct { get; set; } = 0.03503;
    public double SebiPct { get; set; } = 0.0001;
    public double StampBuyPct { get; set; } = 0.003;
    public double GstPct { get; set; } = 18;
    public double SlippagePct { get; set; } = 0.5;
}

public sealed class BacktestSettings
{
    /// <summary>Bid-ask spread assumed for modelled option prices, % of price.</summary>
    public double ModelSpreadPct { get; set; } = 1.0;
    public double StockIvMultiplier { get; set; } = 1.2;
    public double MinStockIvPct { get; set; } = 15;
    public double MaxStockIvPct { get; set; } = 80;
    public double DefaultIndexIvPct { get; set; } = 13;
    public double InSampleShare { get; set; } = 0.7;
    /// <summary>Expiry weekdays changed in Sept 2025; earlier dates would use the wrong expiries.</summary>
    public string EarliestDate { get; set; } = "2025-09-01";
}
