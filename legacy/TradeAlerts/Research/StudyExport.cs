using System.Globalization;
using System.IO.Compression;
using System.Text;
using TradeAlerts.App;
using TradeAlerts.Core;
using TradeAlerts.Data;
using TradeAlerts.Kite;
using TradeAlerts.Recorder;
using TradeAlerts.Util;

namespace TradeAlerts.Research;

/// <summary>
/// 'study': downloads up to ~2 years of 1-minute history for every F&O stock and the indices straight from Kite
/// and writes a compact research file - it does not add anything to the database, so it needs little disk.
///
/// For each stock-day where the stock moved at least 1.5% with 1.5x usual volume at some minute between 10:00
/// and 11:00, the whole day's 1-minute path is written (as % of yesterday's close), with the relative volume
/// from 10:00 to 11:00. Index days are always written. Market breadth per minute (10:00-11:00), lot sizes and
/// the app's live alerts are written too. Everything is zipped into reports\study_*.zip for analysis.
/// </summary>
public static class StudyExport
{
    private const int MaxDaysPerRequest = 55;
    private const int MinutesPerDay = 375;   // 09:15 .. 15:29
    private const int WindowStart = 45;      // 10:00
    private const int WindowEnd = 105;       // 11:00
    private const int ProfileDays = 20;

    public static async Task<int> RunAsync(KiteRestClient rest, Database db, UniversePlan plan, IReadOnlyList<Instrument> instruments,
        DateOnly lastSession, int calendarDays, CancellationToken ct)
    {
        var stamp = DateTime.Now.ToString("yyyyMMdd_HHmm", CultureInfo.InvariantCulture);
        var folder = Path.Combine(DataLocation.Reports, $"study_{stamp}");
        Directory.CreateDirectory(folder);

        var items = Workflows.HistoryItems(plan);
        var from = lastSession.AddDays(-calendarDays).ToDateTime(new TimeOnly(9, 15));
        var to = lastSession.ToDateTime(new TimeOnly(15, 30));
        int requestsPer = (int)Math.Ceiling(calendarDays / (double)MaxDaysPerRequest);
        AppLog.Show($"Study: {items.Count} instruments, {calendarDays} calendar days ({from:dd-MMM-yyyy} to {to:dd-MMM-yyyy}).");
        AppLog.Show($"About {items.Count * requestsPer:N0} downloads at ~3 per second: roughly {items.Count * requestsPer * 0.45 / 60:0} minutes. Nothing is saved to the database.");

        // breadth[date][minute] = (advancing, total) for stocks
        var breadth = new Dictionary<DateOnly, int[,]>();
        long rows = 0, stockDays = 0;
        int done = 0;

        await using (var paths = new StreamWriter(Path.Combine(folder, "paths.csv"), false, new UTF8Encoding(false)))
        {
            await paths.WriteLineAsync("date,symbol,is_index,prev_close,prev_high,prev_low,prev_range_pct,atr20_pct,gap_pct,rv_1000_1100,close_pct,high_pct,low_pct");

            foreach (var (token, label) in items)
            {
                ct.ThrowIfCancellationRequested();
                bool isIndex = label is "NIFTY 50" or "SENSEX" or "INDIA VIX";
                var candles = await DownloadAsync(rest, token, label, from, to, ct);
                var days = ToDays(candles);
                if (days.Count == 0)
                {
                    done++;
                    continue;
                }

                var dates = days.Keys.OrderBy(d => d).ToList();
                var trueRanges = new List<double>();
                for (int i = 1; i < dates.Count; i++)
                {
                    var prev = days[dates[i - 1]];
                    var day = days[dates[i]];
                    if (prev.Close <= 0)
                    {
                        continue;
                    }

                    double prevRangePct = (prev.High - prev.Low) / prev.Close * 100;
                    trueRanges.Add(prevRangePct);
                    double atr = trueRanges.Count >= 5 ? trueRanges.Skip(Math.Max(0, trueRanges.Count - 20)).Average() : double.NaN;
                    double gap = (day.Open - prev.Close) / prev.Close * 100;
                    if (Math.Abs(gap) > 20)
                    {
                        continue; // split/bonus or bad data
                    }

                    // Relative volume 10:00-11:00 against the average cumulative volume of the previous 20 days.
                    var rv = new double[WindowEnd - WindowStart + 1];
                    int profileCount = 0;
                    var avgCum = new double[MinutesPerDay];
                    for (int k = Math.Max(0, i - ProfileDays); k < i; k++)
                    {
                        var cum = days[dates[k]].CumVolume;
                        for (int t = 0; t < MinutesPerDay; t++)
                        {
                            avgCum[t] += cum[t];
                        }
                        profileCount++;
                    }

                    bool interesting = isIndex;
                    for (int t = WindowStart; t <= WindowEnd; t++)
                    {
                        double usual = profileCount > 0 ? avgCum[t] / profileCount : 0;
                        rv[t - WindowStart] = usual > 0 ? day.CumVolume[t] / usual : double.NaN;
                        double change = (day.Closes[t] - prev.Close) / prev.Close * 100;

                        if (!isIndex)
                        {
                            if (!breadth.TryGetValue(dates[i], out var b))
                            {
                                b = new int[WindowEnd - WindowStart + 1, 2];
                                breadth[dates[i]] = b;
                            }
                            if (day.Closes[t] > 0)
                            {
                                b[t - WindowStart, 1]++;
                                if (change > 0)
                                {
                                    b[t - WindowStart, 0]++;
                                }
                            }
                            if (Math.Abs(change) >= 1.5 && rv[t - WindowStart] >= 1.5 && profileCount >= 10)
                            {
                                interesting = true;
                            }
                        }
                    }

                    stockDays++;
                    if (!interesting)
                    {
                        continue;
                    }

                    var line = new StringBuilder(8000);
                    line.Append(dates[i].ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)).Append(',')
                        .Append(Q(label)).Append(',').Append(isIndex ? '1' : '0').Append(',')
                        .Append(F(prev.Close)).Append(',').Append(F(prev.High)).Append(',').Append(F(prev.Low)).Append(',')
                        .Append(F(prevRangePct)).Append(',').Append(F(atr)).Append(',').Append(F(gap)).Append(',')
                        .Append(Join(rv, 2)).Append(',')
                        .Append(Join(Pct(day.Closes, prev.Close), 3)).Append(',')
                        .Append(Join(Pct(day.Highs, prev.Close), 3)).Append(',')
                        .Append(Join(Pct(day.Lows, prev.Close), 3));
                    await paths.WriteLineAsync(line.ToString());
                    rows++;
                }

                done++;
                if (done % 20 == 0 || done == items.Count)
                {
                    AppLog.Show($"  {done}/{items.Count} instruments, {rows:N0} stock-days kept of {stockDays:N0}...");
                }
            }
        }

        await WriteBreadthAsync(Path.Combine(folder, "breadth.csv"), breadth);
        await WriteLotsAsync(Path.Combine(folder, "lots.csv"), plan, instruments);
        await WriteAlertsAsync(Path.Combine(folder, "alerts.csv"), db);

        var zip = folder + ".zip";
        if (File.Exists(zip))
        {
            File.Delete(zip);
        }
        ZipFile.CreateFromDirectory(folder, zip, CompressionLevel.Optimal, includeBaseDirectory: false);
        Directory.Delete(folder, recursive: true);
        var mb = new FileInfo(zip).Length / 1048576.0;
        AppLog.Show($"Study file ready: {zip} ({mb:N0} MB). Send it to me (or tell me, and I'll read it from your folder).");
        return 0;
    }

    private sealed class DayData
    {
        public double[] Closes { get; } = new double[MinutesPerDay];
        public double[] Highs { get; } = new double[MinutesPerDay];
        public double[] Lows { get; } = new double[MinutesPerDay];
        public double[] CumVolume { get; } = new double[MinutesPerDay];
        public double Open { get; set; }
        public double Close { get; set; }
        public double High { get; set; }
        public double Low { get; set; }
    }

    private static async Task<List<Candle>> DownloadAsync(KiteRestClient rest, uint token, string label, DateTime from, DateTime to, CancellationToken ct)
    {
        var all = new List<Candle>();
        for (var start = from; start < to; start = start.AddDays(MaxDaysPerRequest))
        {
            var end = start.AddDays(MaxDaysPerRequest);
            if (end > to)
            {
                end = to;
            }

            for (int attempt = 1; ; attempt++)
            {
                try
                {
                    all.AddRange(await rest.GetHistoricalAsync(token, "minute", start, end, ct));
                    break;
                }
                catch (KiteApiException ex) when (!ex.IsTokenError && attempt < 3)
                {
                    AppLog.Info($"  {label}: {ex.Message} (retrying)");
                    await Task.Delay(2000, ct);
                }
                catch (KiteApiException ex) when (!ex.IsTokenError)
                {
                    AppLog.Info($"  {label}: {ex.Message} (skipped {start:dd-MMM-yy})");
                    break;
                }
                catch (HttpRequestException ex) when (attempt < 5)
                {
                    AppLog.Warn($"  {label}: network problem ({ex.Message}); retrying in 10 s");
                    await Task.Delay(10000, ct);
                }
            }
            await Task.Delay(350, ct);
        }
        return all;
    }

    /// <summary>Groups candles into 375-minute days, filling missing minutes with the previous close.</summary>
    private static Dictionary<DateOnly, DayData> ToDays(List<Candle> candles)
    {
        var result = new Dictionary<DateOnly, DayData>();
        foreach (var group in candles.GroupBy(c => DateOnly.FromDateTime(c.TimeIst)))
        {
            var list = group.OrderBy(c => c.TimeIst).ToList();
            if (list.Count < 300)
            {
                continue; // half day or missing data
            }

            var day = new DayData { Open = list[0].Open, High = list.Max(c => c.High), Low = list.Min(c => c.Low), Close = list[^1].Close };
            var byMinute = new Candle?[MinutesPerDay];
            foreach (var c in list)
            {
                int t = (int)(c.TimeIst.TimeOfDay - new TimeSpan(9, 15, 0)).TotalMinutes;
                if (t >= 0 && t < MinutesPerDay)
                {
                    byMinute[t] = c;
                }
            }

            double lastClose = list[0].Open;
            double cum = 0;
            for (int t = 0; t < MinutesPerDay; t++)
            {
                var c = byMinute[t];
                if (c is not null)
                {
                    lastClose = c.Close;
                    cum += c.Volume;
                    day.Highs[t] = c.High;
                    day.Lows[t] = c.Low;
                }
                else
                {
                    day.Highs[t] = lastClose;
                    day.Lows[t] = lastClose;
                }
                day.Closes[t] = lastClose;
                day.CumVolume[t] = cum;
            }
            day.Close = lastClose;
            result[group.Key] = day;
        }
        return result;
    }

    private static async Task WriteBreadthAsync(string path, Dictionary<DateOnly, int[,]> breadth)
    {
        var sb = new StringBuilder("date,minute,advancing,total\n");
        foreach (var (date, b) in breadth.OrderBy(kv => kv.Key))
        {
            for (int t = 0; t <= WindowEnd - WindowStart; t++)
            {
                var time = new TimeSpan(9, 15, 0).Add(TimeSpan.FromMinutes(WindowStart + t));
                sb.Append(date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)).Append(',')
                  .Append(time.ToString(@"hh\:mm", CultureInfo.InvariantCulture)).Append(',')
                  .Append(b[t, 0]).Append(',').Append(b[t, 1]).Append('\n');
            }
        }
        await File.WriteAllTextAsync(path, sb.ToString());
    }

    private static async Task WriteLotsAsync(string path, UniversePlan plan, IReadOnlyList<Instrument> instruments)
    {
        var sb = new StringBuilder("symbol,lot_size,strike_step,spot\n");
        var options = instruments.Where(i => i.IsOption).GroupBy(i => i.Name).ToDictionary(g => g.Key, g => g.ToList());
        foreach (var name in plan.StockUnderlyings.Keys.Concat(new[] { "NIFTY", "SENSEX" }).Distinct())
        {
            if (!options.TryGetValue(name, out var list) || list.Count == 0)
            {
                continue;
            }
            var nearest = list.Where(o => o.Expiry is not null).GroupBy(o => o.Expiry).OrderBy(g => g.Key).First().ToList();
            var strikes = nearest.Select(o => o.Strike).Distinct().OrderBy(s => s).ToList();
            double step = strikes.Count > 1 ? strikes.Zip(strikes.Skip(1), (a, b) => b - a).Where(d => d > 0).DefaultIfEmpty(0).Min() : 0;
            double spot = plan.StockUnderlyings.TryGetValue(name, out var eq) ? eq.LastPrice : 0;
            sb.Append(Q(name)).Append(',').Append(nearest[0].LotSize).Append(',').Append(F(step)).Append(',').Append(F(spot)).Append('\n');
        }
        await File.WriteAllTextAsync(path, sb.ToString());
    }

    private static async Task WriteAlertsAsync(string path, Database db)
    {
        var alerts = db.AlertsBetween(new DateOnly(2026, 1, 1), Ist.Today);
        var sb = new StringBuilder("id,date,time,strategy,underlying,kind,entry_value,target_pnl,stop_pnl,exit_time,exit_value,exit_reason,net_per_lot,capital_per_lot,unreliable,taken,legs,facts\n");
        foreach (var a in alerts)
        {
            sb.Append(a.Id).Append(',').Append(a.TradeDate).Append(',').Append(a.AlertTime).Append(',').Append(a.StrategyId).Append(',')
              .Append(Q(a.Underlying)).Append(',').Append(a.Kind).Append(',').Append(F(a.EntryValue)).Append(',')
              .Append(F(a.TargetPnl)).Append(',').Append(F(a.StopPnl)).Append(',').Append(a.ExitTime ?? "").Append(',')
              .Append(a.ExitValue is double ev ? F(ev) : "").Append(',').Append(Q(a.ExitReason ?? "")).Append(',')
              .Append(a.NetPnlPerLot is double n ? F(n) : "").Append(',').Append(a.CapitalPerLot is double cp ? F(cp) : "").Append(',')
              .Append(a.Unreliable).Append(',').Append(a.Taken?.ToString(CultureInfo.InvariantCulture) ?? "").Append(',')
              .Append(Q(a.LegsJson)).Append(',').Append(Q(a.Facts ?? "")).Append('\n');
        }
        await File.WriteAllTextAsync(path, sb.ToString());
    }

    private static double[] Pct(double[] values, double baseValue) => values.Select(v => (v - baseValue) / baseValue * 100).ToArray();

    private static string Join(double[] values, int decimals)
    {
        var format = "0." + new string('#', decimals);
        return string.Join(";", values.Select(v => double.IsNaN(v) || double.IsInfinity(v) ? "" : v.ToString(format, CultureInfo.InvariantCulture)));
    }

    private static string F(double v) =>
        double.IsNaN(v) || double.IsInfinity(v) ? "" : v.ToString("0.####", CultureInfo.InvariantCulture);

    private static string Q(string s) => "\"" + s.Replace("\"", "\"\"").Replace("\r", " ").Replace("\n", " ") + "\"";
}
