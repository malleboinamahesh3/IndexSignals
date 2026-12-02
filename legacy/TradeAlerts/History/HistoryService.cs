using TradeAlerts.Data;
using TradeAlerts.Kite;

namespace TradeAlerts.History;

/// <summary>Keeps 1-minute history in SQLite for the given instruments, downloading only what is missing.</summary>
public sealed class HistoryService
{
    private const int MaxDaysPerRequest = 55; // Kite allows 60 days of minute data per call
    private readonly Database _db;
    private readonly KiteRestClient _rest;

    public HistoryService(Database db, KiteRestClient rest)
    {
        _db = db;
        _rest = rest;
    }

    /// <param name="lastCompletedSession">The most recent finished trading day (data is wanted up to its close).</param>
    public async Task EnsureMinuteHistoryAsync(IReadOnlyList<(uint Token, string Label)> items, int calendarDays,
        DateOnly lastCompletedSession, CancellationToken ct)
    {
        var wantedFrom = lastCompletedSession.AddDays(-calendarDays).ToDateTime(new TimeOnly(9, 15));
        var wantedTo = lastCompletedSession.ToDateTime(new TimeOnly(15, 30));
        if (wantedFrom >= wantedTo)
        {
            return;
        }

        Console.WriteLine($"Checking 1-minute price history for {items.Count} instruments ({calendarDays} days)...");
        int requests = 0, done = 0;
        long saved = 0;

        foreach (var (token, label) in items)
        {
            ct.ThrowIfCancellationRequested();
            var (earliest, latest) = _db.CandleRange(token);
            var ranges = new List<(DateTime From, DateTime To)>();

            if (earliest is null || latest is null)
            {
                ranges.Add((wantedFrom, wantedTo));
            }
            else
            {
                if (earliest.Value > wantedFrom.AddDays(3))
                {
                    ranges.Add((wantedFrom, earliest.Value.AddMinutes(-1)));
                }
                if (DateOnly.FromDateTime(latest.Value) < lastCompletedSession)
                {
                    ranges.Add((latest.Value.AddMinutes(1), wantedTo));
                }
            }

            foreach (var (from, to) in ranges)
            {
                for (var start = from; start < to; start = start.AddDays(MaxDaysPerRequest))
                {
                    var end = start.AddDays(MaxDaysPerRequest);
                    if (end > to)
                    {
                        end = to;
                    }

                    try
                    {
                        var candles = await _rest.GetHistoricalAsync(token, "minute", start, end, ct);
                        _db.InsertCandles(token, candles);
                        saved += candles.Count;
                    }
                    catch (KiteApiException ex) when (!ex.IsTokenError)
                    {
                        Console.WriteLine($"  {label}: {ex.Message}");
                    }

                    requests++;
                    await Task.Delay(350, ct); // stay under ~3 historical requests per second
                }
            }

            done++;
            if (requests > 0 && done % 50 == 0 && done < items.Count)
            {
                Console.WriteLine($"  {done}/{items.Count} checked, {requests} downloads, {saved:N0} candles saved...");
            }
        }

        Console.WriteLine(requests == 0
            ? "  History already up to date."
            : $"  History updated: {requests} downloads, {saved:N0} candles saved.");
    }
}
