using System.Globalization;
using System.Text;
using System.Text.Json;
using TradeAlerts.Data;
using TradeAlerts.Engine;

namespace TradeAlerts.Backtest;

public sealed record StrategyStats(
    int Trades,
    double WinRatePct,
    double AvgWinRs,
    double AvgLossRs,
    double ExpectancyRs,
    double MeanReturnPct,
    double SdReturnPct,
    double ProfitFactor,
    double TotalNetRs,
    double MaxDrawdownRs,
    double TargetRatePct,
    double StopRatePct)
{
    public static StrategyStats From(IReadOnlyList<BacktestTrade> trades)
    {
        if (trades.Count == 0)
        {
            return new StrategyStats(0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);
        }

        var wins = trades.Where(t => t.NetPerLot > 0).ToList();
        var losses = trades.Where(t => t.NetPerLot <= 0).ToList();
        double grossWin = wins.Sum(t => t.NetPerLot);
        double grossLoss = -losses.Sum(t => t.NetPerLot);
        var returns = trades.Select(t => t.ReturnPct).ToList();
        double mean = returns.Average();
        double sd = returns.Count > 1 ? Math.Sqrt(returns.Sum(r => (r - mean) * (r - mean)) / (returns.Count - 1)) : 0;

        double equity = 0, peak = 0, maxDd = 0;
        foreach (var t in trades.OrderBy(t => t.Date).ThenBy(t => t.EntryTime))
        {
            equity += t.NetPerLot;
            peak = Math.Max(peak, equity);
            maxDd = Math.Max(maxDd, peak - equity);
        }

        return new StrategyStats(
            trades.Count,
            wins.Count * 100.0 / trades.Count,
            wins.Count > 0 ? grossWin / wins.Count : 0,
            losses.Count > 0 ? -grossLoss / losses.Count : 0,
            trades.Average(t => t.NetPerLot),
            mean,
            sd,
            grossLoss > 0 ? grossWin / grossLoss : (grossWin > 0 ? double.PositiveInfinity : 0),
            trades.Sum(t => t.NetPerLot),
            maxDd,
            trades.Count(t => t.ExitReason == ExitReasons.Target) * 100.0 / trades.Count,
            trades.Count(t => t.ExitReason == ExitReasons.Stop) * 100.0 / trades.Count);
    }
}

/// <summary>Saved per strategy after a backtest, used by 'report' to judge live results.</summary>
public sealed record BacktestSummary(string StrategyId, string From, string To, int Trades, double WinRatePct, double MeanReturnPct, double SdReturnPct, double RecordedShare);

public static class BacktestReport
{
    public static void Print(List<BacktestTrade> trades, DateOnly from, DateOnly to, double inSampleShare, Database db, string outputFolder)
    {
        Console.WriteLine();
        Console.WriteLine($"Backtest {from:dd-MMM-yyyy} to {to:dd-MMM-yyyy}: {trades.Count} trades (1 lot each, after costs and slippage)");
        if (trades.Count == 0)
        {
            Console.WriteLine("No trades. Check that history covers the range ('history --days N') and the strategy settings.");
            return;
        }

        var dates = trades.Select(t => t.Date).Distinct().OrderBy(d => d).ToList();
        var cutoff = dates[Math.Clamp((int)(dates.Count * inSampleShare), 0, dates.Count - 1)];

        Console.WriteLine($"In-sample: before {cutoff:dd-MMM-yyyy}; out-of-sample: from {cutoff:dd-MMM-yyyy}.");
        Console.WriteLine();
        Console.WriteLine($"{"Strategy",-8} {"Sample",-7} {"Trades",6} {"Tgt%",6} {"Stop%",6} {"Win%",6} {"AvgWin",9} {"AvgLoss",9} {"Exp/trade",10} {"Ret%",7} {"PF",6} {"Total",11} {"MaxDD",10}");

        foreach (var group in trades.GroupBy(t => t.StrategyId).OrderBy(g => g.Key))
        {
            var all = group.ToList();
            PrintRow(group.Key, "all", StrategyStats.From(all));
            PrintRow("", "in", StrategyStats.From(all.Where(t => t.Date < cutoff).ToList()));
            PrintRow("", "out", StrategyStats.From(all.Where(t => t.Date >= cutoff).ToList()));

            var stats = StrategyStats.From(all);
            double recordedShare = all.Count(t => t.RecordedPrices) * 1.0 / all.Count;
            var summary = new BacktestSummary(group.Key, from.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                to.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture), stats.Trades, stats.WinRatePct, stats.MeanReturnPct,
                stats.SdReturnPct, recordedShare);
            db.SetSetting($"backtest_{group.Key}", JsonSerializer.Serialize(summary));
        }

        Console.WriteLine();
        Console.WriteLine("Tgt% / Stop%: share of trades that ended at the target / at the original stop (the rest: stop at entry, time exit).");
        Console.WriteLine("Exp/trade and totals are rupees per lot. Ret% is per trade on the premium paid (or max loss for spreads).");
        Console.WriteLine("Break-even win rate for +25% / -18% exits is about 42% before costs.");
        Console.WriteLine("Trades on modelled prices are approximate; recorded days (from the Phase 0 recorder) are closer to reality.");

        Directory.CreateDirectory(outputFolder);
        var path = Path.Combine(outputFolder, $"backtest_{DateTime.Now:yyyyMMdd_HHmmss}.csv");
        WriteCsv(trades, path);
        Console.WriteLine($"Trade list: {path}");
    }

    private static void PrintRow(string strategy, string sample, StrategyStats s)
    {
        if (s.Trades == 0)
        {
            Console.WriteLine($"{strategy,-8} {sample,-7} {0,6}");
            return;
        }
        string pf = double.IsPositiveInfinity(s.ProfitFactor) ? "inf" : s.ProfitFactor.ToString("0.00", CultureInfo.InvariantCulture);
        Console.WriteLine(
            $"{strategy,-8} {sample,-7} {s.Trades,6} {s.TargetRatePct,6:0.0} {s.StopRatePct,6:0.0} {s.WinRatePct,6:0.0} {s.AvgWinRs,9:N0} {s.AvgLossRs,9:N0} {s.ExpectancyRs,10:N0} " +
            $"{s.MeanReturnPct,7:0.0} {pf,6} {s.TotalNetRs,11:N0} {s.MaxDrawdownRs,10:N0}");
    }

    private static void WriteCsv(List<BacktestTrade> trades, string path)
    {
        var sb = new StringBuilder();
        sb.AppendLine("date,strategy,underlying,contract,entry_time,exit_time,exit_reason,entry_value,exit_value,pnl_per_unit,lot_size,gross_per_lot,charges_per_lot,net_per_lot,capital_per_lot,return_pct,recorded_prices");
        foreach (var t in trades.OrderBy(t => t.Date).ThenBy(t => t.EntryTime))
        {
            sb.AppendLine(string.Join(",",
                t.Date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                t.Strategy,
                t.Underlying,
                Quote(t.Contract),
                t.EntryTime,
                t.ExitTime,
                Quote(t.ExitReason),
                F(t.EntryValue),
                F(t.ExitValue),
                F(t.PnlPerUnit),
                t.LotSize.ToString(CultureInfo.InvariantCulture),
                F(t.GrossPerLot),
                F(t.ChargesPerLot),
                F(t.NetPerLot),
                F(t.CapitalPerLot),
                F(t.ReturnPct),
                t.RecordedPrices ? "1" : "0"));
        }
        File.WriteAllText(path, sb.ToString());
    }

    private static string F(double v) => v.ToString("0.##", CultureInfo.InvariantCulture);

    private static string Quote(string s) => "\"" + s.Replace("\"", "\"\"") + "\"";
}

/// <summary>Phase 3 report: live (paper) alert outcomes against the last backtest.</summary>
public static class LiveReport
{
    public static void Print(Database db, DateOnly from, DateOnly to)
    {
        var alerts = db.AlertsBetween(from, to);
        Console.WriteLine($"Live alerts {from:dd-MMM-yyyy} to {to:dd-MMM-yyyy}: {alerts.Count}");
        if (alerts.Count == 0)
        {
            return;
        }

        Console.WriteLine($"{"Strategy",-8} {"Alerts",6} {"Counted",7} {"Taken",6} {"Tgt%",6} {"Stop%",6} {"Win%",6} {"Ret%",7} {"Net Rs/lot",11}   Backtest check");
        int unreliableTotal = 0;
        foreach (var group in alerts.GroupBy(a => a.StrategyId).OrderBy(g => g.Key))
        {
            var closed = group.Where(a => a.Status == "closed" && a.NetPnlPerLot is not null).ToList();
            var counted = closed.Where(a => a.Unreliable == 0).ToList();
            unreliableTotal += closed.Count - counted.Count;
            int taken = group.Count(a => a.Taken == 1);
            double Share(Func<Database.AlertRow, bool> test) => counted.Count > 0 ? counted.Count(test) * 100.0 / counted.Count : 0;
            double targetRate = Share(a => a.ExitReason == ExitReasons.Target);
            double stopRate = Share(a => a.ExitReason == ExitReasons.Stop);
            double winRate = Share(a => a.NetPnlPerLot > 0);
            var returns = counted
                .Where(a => a.CapitalPerLot is > 0)
                .Select(a => a.NetPnlPerLot!.Value / a.CapitalPerLot!.Value * 100)
                .ToList();
            double meanReturn = returns.Count > 0 ? returns.Average() : 0;
            double totalNet = counted.Sum(a => a.NetPnlPerLot ?? 0);

            Console.WriteLine(
                $"{group.Key,-8} {group.Count(),6} {counted.Count,7} {taken,6} {targetRate,6:0.0} {stopRate,6:0.0} {winRate,6:0.0} {meanReturn,7:0.0} {totalNet,11:N0}   {Compare(db, group.Key, returns)}");
        }

        Console.WriteLine();
        Console.WriteLine("Ret% and Net are paper results per lot after estimated costs, for every alert (taken or not).");
        if (unreliableTotal > 0)
        {
            Console.WriteLine($"{unreliableTotal} alert(s) left out (\"Counted\" excludes them): the app was paused while they were open.");
        }
        Console.WriteLine("Phase 3 gate: 4 weeks and 40+ alerts per strategy, with live Ret% inside the backtest band.");
    }

    private static string Compare(Database db, string strategyId, List<double> liveReturns)
    {
        var json = db.GetSetting($"backtest_{strategyId}");
        if (json is null)
        {
            return "no backtest saved yet (run 'backtest')";
        }

        var bt = JsonSerializer.Deserialize<BacktestSummary>(json);
        if (bt is null || bt.Trades == 0)
        {
            return "backtest had no trades";
        }

        int n = liveReturns.Count;
        if (n < 10)
        {
            return $"backtest mean {bt.MeanReturnPct:0.0}%; need {10 - n} more closed alerts to compare";
        }

        double band = 2 * bt.SdReturnPct / Math.Sqrt(n);
        double live = liveReturns.Average();
        bool inside = Math.Abs(live - bt.MeanReturnPct) <= band;
        return $"backtest {bt.MeanReturnPct:0.0}% +/- {band:0.0} -> {(inside ? "INSIDE band" : "OUTSIDE band")}";
    }
}
