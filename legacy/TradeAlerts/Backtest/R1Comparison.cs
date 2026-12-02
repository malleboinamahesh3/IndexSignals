using System.Globalization;
using System.Text.Json;
using TradeAlerts.Config;
using TradeAlerts.Data;
using TradeAlerts.Engine;
using TradeAlerts.Market;
using TradeAlerts.Recorder;

namespace TradeAlerts.Backtest;

/// <summary>
/// Backtests R1 under several rule sets on the same days: the old rules, the v5 rules, then the v6 default and
/// one change at a time from it. Then the same for I1 (index buy alerts). Shows whether a change really improves
/// results across the whole period or only fitted a few days.
/// </summary>
public static class R1Comparison
{
    private sealed record Variant(string Name, Action<AppSettings> Apply);

    private sealed record Row(Variant Variant, List<BacktestTrade> Trades, int Days, int RecordedDays);

    public static void Run(AppSettings settings, Database db, TradingCalendar calendar, UniversePlan plan, DateOnly from, DateOnly to)
    {
        var r1 = R1Variants();
        var i1 = I1Variants();
        Console.WriteLine($"Rule comparison, {from:dd-MMM-yyyy} to {to:dd-MMM-yyyy}: {r1.Count + i1.Count} backtests on the same days (about 30-40 minutes)...");

        int n = 0, total = r1.Count + i1.Count;
        var r1Rows = RunAll(r1, "R1", settings, db, calendar, plan, from, to, ref n, total);
        var i1Rows = RunAll(i1, "IX", settings, db, calendar, plan, from, to, ref n, total);

        Console.WriteLine();
        Console.WriteLine("===== R1: stock options =====");
        Print(r1Rows, from, to, settings.Backtest.InSampleShare);
        Console.WriteLine();
        Console.WriteLine("===== IX: NIFTY / SENSEX option buying (every day) =====");
        Print(i1Rows, from, to, settings.Backtest.InSampleShare);
        PrintHelp(from, to, settings.Backtest.InSampleShare);
    }

    private static List<Row> RunAll(List<Variant> variants, string strategy, AppSettings settings, Database db, TradingCalendar calendar,
        UniversePlan plan, DateOnly from, DateOnly to, ref int n, int total)
    {
        var rows = new List<Row>();
        foreach (var variant in variants)
        {
            n++;
            Console.WriteLine($"  {n}/{total}  {strategy}  {variant.Name}");
            var copy = Clone(settings);
            variant.Apply(copy);
            copy.Strategies.R1.Enabled = true;
            copy.Strategies.IX.Enabled = true;

            var engine = new BacktestEngine(copy, db, plan, calendar) { Verbose = false };
            var trades = engine.Run(from, to, strategy);
            rows.Add(new Row(variant, trades, engine.SimulatedDays, engine.RecordedDays));
        }
        return rows;
    }

    private static List<Variant> R1Variants()
    {
        // E is the v8 default (chosen from the 2-year study). Rows after it change one thing in E.
        Action<R1Settings> a = Old;
        Action<R1Settings> b = s => { a(s); s.DecisionTime = "10:15"; s.MaxAlertsPerDay = 4; s.KeepScanningUntil = "10:45"; s.MaxSpreadPct = 1.5; s.MinRelativeVolume = 3.0; };
        Action<R1Settings> c = s => { b(s); s.TargetPct = 60; s.StopPct = 22; s.TrailStepPct = 10; s.TrailGapPct = 6; };
        Action<R1Settings> d = s => { b(s); s.MinRelativeVolume = 4.0; s.MinBreadthForCalls = 75; s.MaxBreadthForPuts = 25; };
        Action<R1Settings> e = s => { d(s); s.TargetPct = 60; s.StopPct = 22; s.TrailStepPct = 10; s.TrailGapPct = 6; };

        Variant V(string name, Action<R1Settings> apply) => new(name, x => apply(x.Strategies.R1));
        return new List<Variant>
        {
            V("A  Old rules (what ran on 11-Nov)", a),
            V("B  v6/v7: top 4, volume 3x, +25%/-18%", b),
            V("C  B + trailing stop (10% steps)", c),
            V("D  B + volume 4x, breadth 75%", d),
            V("E  D + trailing stop (v8 default)", e),
            V("F  E but only the top 2", s => { e(s); s.MaxAlertsPerDay = 2; }),
            V("G  E but volume 3x", s => { e(s); s.MinRelativeVolume = 3.0; }),
            V("H  E but breadth 65%", s => { e(s); s.MinBreadthForCalls = 65; s.MaxBreadthForPuts = 35; }),
            V("I  E but stop -18%", s => { e(s); s.StopPct = 18; }),
            V("J  E but trailing gap 8%", s => { e(s); s.TrailGapPct = 8; }),
            V("K  E but checking only until 10:30", s => { e(s); s.KeepScanningUntil = "10:30"; }),
            V("M  E + grade B on days without A (v9)", s => { e(s); s.GradeB.Enabled = true; }),
            V("N  M + watch pick (all alerts)", s => { e(s); s.GradeB.Enabled = true; s.Watch.Enabled = true; }),
            V("L  Your current settings (appsettings.json)", _ => { })
        };
    }

    private static List<Variant> I1Variants()
    {
        // IX (from v10): every-day NIFTY / SENSEX alerts.
        Variant V(string name, Action<IXSettings> apply) => new(name, x => apply(x.Strategies.IX));
        return new List<Variant>
        {
            V("A  IX default: breadth (NIFTY+SENSEX) + ORB (NIFTY)", _ => { }),
            V("B  Breadth signal only", s => s.OrbEnabled = false),
            V("C  NIFTY range breakout only", s => s.BreadthEnabled = false),
            V("D  A but breadth 70% / 30%", s => { s.MinBreadthForCalls = 70; s.MaxBreadthForPuts = 30; }),
            V("E  A but index move 0.3%", s => s.MinMovePct = 0.3),
            V("F  A + range breakout on SENSEX too", s => s.OrbIndices = "NIFTY,SENSEX"),
            V("G  A but stop -20%", s => s.StopPct = 20)
        };
    }

    /// <summary>The R1 rules as they ran up to 11-Nov-2026.</summary>
    private static void Old(R1Settings s)
    {
        s.DecisionTime = "";
        s.KeepScanningUntil = "";
        s.ScanStart = "10:00";
        s.ScanEnd = "10:30";
        s.MinChangePct = 2.5;
        s.MinRelativeVolume = 2.5;
        s.MaxDistanceFromDayExtremePct = 0.5;
        s.MinPullbackFromExtremePct = 0;
        s.MaxChangePct = 0;
        s.MaxIvPct = 0;
        s.MinBreadthForCalls = 65;
        s.MaxBreadthForPuts = 35;
        s.MinDelta = 0.55;
        s.MaxDelta = 0.65;
        s.MaxSpreadPct = 1.0;
        s.TargetPct = 25;
        s.StopPct = 18;
        s.ExitBy = "15:00";
        s.NextMonthIfTradingDaysLeft = 5;
        s.MaxAlertsPerDay = 10;
        s.BreakevenTriggerPct = 0;
        s.BreakevenStopPct = 0;
        s.TrailStepPct = 0;
        s.TrailGapPct = 0;
        s.GradeB.Enabled = false;
        s.Watch.Enabled = false;
    }

    private static AppSettings Clone(AppSettings settings)
    {
        var options = new JsonSerializerOptions { IgnoreReadOnlyProperties = true };
        var json = JsonSerializer.Serialize(settings, options);
        return JsonSerializer.Deserialize<AppSettings>(json, options) ?? new AppSettings();
    }

    private static void Print(List<Row> rows, DateOnly from, DateOnly to, double inSampleShare)
    {
        var cutoff = from.AddDays((int)((to.DayNumber - from.DayNumber) * inSampleShare));
        int days = rows.Count > 0 ? rows[0].Days : 0;
        int recordedDays = rows.Count > 0 ? rows[0].RecordedDays : 0;

        Console.WriteLine();
        Console.WriteLine($"{days} trading days ({recordedDays} with real recorded option prices, the rest modelled). 1 lot per alert, after costs.");
        Console.WriteLine();
        Console.WriteLine($"{"Rule set",-46} {"Alerts",6} {"/day",5} {"Tgt%",5} {"Stop%",6} {"Locked%",8} {"Other%",6} {"Win%",5} {"Avg Rs",8} {"Total Rs",10} {"MaxDD Rs",9} {"Win% early|late",15} {"Hit+12%",7}");

        foreach (var row in rows)
        {
            var t = row.Trades;
            int count = t.Count;
            double Pct(Func<BacktestTrade, bool> test) => count == 0 ? 0 : t.Count(test) * 100.0 / count;
            double WinPct(IEnumerable<BacktestTrade> set)
            {
                var list = set.ToList();
                return list.Count == 0 ? double.NaN : list.Count(x => x.NetPerLot > 0) * 100.0 / list.Count;
            }

            var stats = StrategyStats.From(t);
            double target = Pct(x => x.ExitReason == ExitReasons.Target);
            double stop = Pct(x => x.ExitReason == ExitReasons.Stop);
            double atEntry = Pct(x => x.ExitReason == ExitReasons.Breakeven || x.ExitReason == ExitReasons.Trail);
            double other = Math.Max(0, 100 - target - stop - atEntry);
            double perDay = row.Days > 0 ? count / (double)row.Days : 0;
            string early = Format(WinPct(t.Where(x => x.Date < cutoff)));
            string late = Format(WinPct(t.Where(x => x.Date >= cutoff)));

            Console.WriteLine(
                $"{row.Variant.Name,-46} {count,6} {perDay,5:0.0} {target,5:0} {stop,6:0} {atEntry,8:0} {other,6:0} {stats.WinRatePct,5:0} " +
                $"{stats.ExpectancyRs,8:N0} {stats.TotalNetRs,10:N0} {stats.MaxDrawdownRs,9:N0} {early + " | " + late,15} {Pct(x => x.BestGainPct >= 12),7:0}");
        }

        // Days with real recorded option prices (11-Nov onwards) are shown separately: they are the most reliable.
        var recordedRows = rows.Where(r => r.Trades.Any(x => x.RecordedPrices)).ToList();
        if (recordedRows.Count > 0)
        {
            Console.WriteLine();
            Console.WriteLine("Only the days with real recorded option prices:");
            Console.WriteLine($"{"Rule set",-46} {"Alerts",6} {"Targets",7} {"Stops",6} {"Locked",7} {"Other",5} {"Total Rs",10}");
            foreach (var row in rows)
            {
                var real = row.Trades.Where(x => x.RecordedPrices).ToList();
                Console.WriteLine(
                    $"{row.Variant.Name,-46} {real.Count,6} {real.Count(x => x.ExitReason == ExitReasons.Target),7} " +
                    $"{real.Count(x => x.ExitReason == ExitReasons.Stop),6} {real.Count(x => x.ExitReason == ExitReasons.Breakeven || x.ExitReason == ExitReasons.Trail),7} " +
                    $"{real.Count(x => x.ExitReason != ExitReasons.Target && x.ExitReason != ExitReasons.Stop && x.ExitReason != ExitReasons.Breakeven && x.ExitReason != ExitReasons.Trail),5} " +
                    $"{real.Sum(x => x.NetPerLot),10:N0}");
            }
        }

    }

    private static void PrintHelp(DateOnly from, DateOnly to, double inSampleShare)
    {
        var cutoff = from.AddDays((int)((to.DayNumber - from.DayNumber) * inSampleShare));
        Console.WriteLine();
        Console.WriteLine("How to read it:");
        Console.WriteLine("  Tgt% / Stop% / Locked% / Other%: how the alerts ended - target, original stop, raised stop (entry or trailing),");
        Console.WriteLine("  or other (time exit; for I1 also the index closing back inside its opening range).");
        Console.WriteLine("  Hit+12%: alerts whose premium was up 12% or more at some point before the exit.");
        Console.WriteLine("  Win% counts alerts that made money after costs. Avg and Total are rupees per lot after costs and slippage.");
        Console.WriteLine($"  Win% early | late: the first 70% of days (before {cutoff:dd-MMM}) and the last 30%. A change that only helps in one");
        Console.WriteLine("  part is probably luck. Prefer the rule set that is better in BOTH parts and has the higher Total.");
        Console.WriteLine("  Modelled option prices are approximate: on those days the IV check uses the stock's recent volatility.");
    }

    private static string Format(double value) =>
        double.IsNaN(value) ? "-" : value.ToString("0", CultureInfo.InvariantCulture);
}
