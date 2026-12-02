using System.Globalization;
using Dapper;
using TradeAlerts.Core;

namespace TradeAlerts.Data;

/// <summary>Historical 1-minute candles downloaded from Kite (indices, VIX, F&O stock cash prices).</summary>
public sealed partial class Database
{
    private const string HistorySchema = """
        CREATE TABLE IF NOT EXISTS hist_candles (
            instrument_token INTEGER NOT NULL,
            ts               TEXT    NOT NULL,
            open             REAL,
            high             REAL,
            low              REAL,
            close            REAL,
            volume           INTEGER,
            oi               INTEGER,
            PRIMARY KEY (instrument_token, ts)
        );
        CREATE INDEX IF NOT EXISTS ix_hist_candles_ts ON hist_candles (ts);
        """;

    private const string TsFormat = "yyyy-MM-dd HH:mm";

    public static string Ts(DateTime ist) => ist.ToString(TsFormat, CultureInfo.InvariantCulture);

    private static DateTime ParseTs(string ts) =>
        DateTime.ParseExact(ts, TsFormat, CultureInfo.InvariantCulture, DateTimeStyles.None);

    public void InsertCandles(uint token, IReadOnlyCollection<Candle> candles)
    {
        if (candles.Count == 0)
        {
            return;
        }

        using var c = Open();
        using var tx = c.BeginTransaction();
        c.Execute("""
            INSERT OR REPLACE INTO hist_candles (instrument_token, ts, open, high, low, close, volume, oi)
            VALUES (@Token, @Ts, @Open, @High, @Low, @Close, @Volume, @Oi)
            """,
            candles.Select(k => new
            {
                Token = (long)token,
                Ts = Ts(k.TimeIst),
                k.Open,
                k.High,
                k.Low,
                k.Close,
                k.Volume,
                Oi = k.OpenInterest
            }),
            tx);
        tx.Commit();
    }

    public (DateTime? Earliest, DateTime? Latest) CandleRange(uint token)
    {
        using var c = Open();
        var row = c.QueryFirst<(string? Earliest, string? Latest)>(
            "SELECT MIN(ts), MAX(ts) FROM hist_candles WHERE instrument_token = @t",
            new { t = (long)token });
        return (row.Earliest is null ? null : ParseTs(row.Earliest),
                row.Latest is null ? null : ParseTs(row.Latest));
    }

    /// <summary>Candles for one token between two IST times (inclusive).</summary>
    public List<Candle> LoadCandles(uint token, DateTime fromIst, DateTime toIst)
    {
        using var c = Open();
        return c.Query<CandleRow>("""
                SELECT ts AS Ts, open AS Open, high AS High, low AS Low, close AS Close, volume AS Volume, oi AS Oi
                FROM hist_candles
                WHERE instrument_token = @t AND ts >= @from AND ts <= @to
                ORDER BY ts
                """,
                new { t = (long)token, from = Ts(fromIst), to = Ts(toIst) })
            .Select(r => r.ToCandle())
            .ToList();
    }

    /// <summary>All candles of one session, grouped by token.</summary>
    public Dictionary<uint, List<Candle>> LoadSession(DateOnly date)
    {
        var from = Ts(date.ToDateTime(new TimeOnly(0, 0)));
        var to = Ts(date.ToDateTime(new TimeOnly(23, 59)));
        using var c = Open();
        var rows = c.Query<CandleRowWithToken>("""
            SELECT instrument_token AS Token, ts AS Ts, open AS Open, high AS High, low AS Low, close AS Close,
                   volume AS Volume, oi AS Oi
            FROM hist_candles
            WHERE ts >= @from AND ts <= @to
            ORDER BY ts
            """, new { from, to });

        var result = new Dictionary<uint, List<Candle>>();
        foreach (var r in rows)
        {
            var token = (uint)r.Token;
            if (!result.TryGetValue(token, out var list))
            {
                list = new List<Candle>();
                result[token] = list;
            }
            list.Add(r.ToCandle());
        }
        return result;
    }

    /// <summary>Distinct session dates that have candles for a token, in a date range.</summary>
    public List<DateOnly> SessionDates(uint token, DateOnly from, DateOnly to)
    {
        using var c = Open();
        return c.Query<string>("""
                SELECT DISTINCT substr(ts, 1, 10) FROM hist_candles
                WHERE instrument_token = @t AND ts >= @from AND ts <= @to
                ORDER BY 1
                """,
                new
                {
                    t = (long)token,
                    from = Ts(from.ToDateTime(new TimeOnly(0, 0))),
                    to = Ts(to.ToDateTime(new TimeOnly(23, 59)))
                })
            .Select(s => DateOnly.ParseExact(s, "yyyy-MM-dd", CultureInfo.InvariantCulture))
            .ToList();
    }

    private class CandleRow
    {
        public string Ts { get; set; } = "";
        public double Open { get; set; }
        public double High { get; set; }
        public double Low { get; set; }
        public double Close { get; set; }
        public long Volume { get; set; }
        public long Oi { get; set; }

        public Candle ToCandle() => new(ParseTs(Ts), Open, High, Low, Close, Volume, Oi);
    }

    private sealed class CandleRowWithToken : CandleRow
    {
        public long Token { get; set; }
    }

    /// <summary>Recorded option bar (from the Phase 0 recorder) for one token and minute, if any.</summary>
    public MinuteBar? LoadRecordedBar(uint token, DateTime minuteIst)
    {
        using var c = Open();
        var row = c.QueryFirstOrDefault<RecordedBarRow>("""
            SELECT open AS Open, high AS High, low AS Low, close AS Close, volume AS Volume, oi AS Oi,
                   bid AS Bid, ask AS Ask, bid_qty AS BidQty, ask_qty AS AskQty, ticks AS Ticks
            FROM minute_bars WHERE instrument_token = @t AND minute = @m
            """, new { t = (long)token, m = Ts(minuteIst) });
        return row is null
            ? null
            : new MinuteBar(token, minuteIst, row.Open, row.High, row.Low, row.Close, row.Volume, row.Oi,
                row.Bid, row.Ask, row.BidQty, row.AskQty, (int)row.Ticks);
    }

    /// <summary>All recorded option bars of one session: token -> minute -> bar.</summary>
    public Dictionary<uint, Dictionary<DateTime, MinuteBar>> LoadRecordedSession(DateOnly date)
    {
        using var c = Open();
        var rows = c.Query<RecordedBarRowWithKey>("""
            SELECT instrument_token AS Token, minute AS Minute, open AS Open, high AS High, low AS Low, close AS Close,
                   volume AS Volume, oi AS Oi, bid AS Bid, ask AS Ask, bid_qty AS BidQty, ask_qty AS AskQty, ticks AS Ticks
            FROM minute_bars WHERE trade_date = @d
            """, new { d = date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture) });

        var result = new Dictionary<uint, Dictionary<DateTime, MinuteBar>>();
        foreach (var r in rows)
        {
            var token = (uint)r.Token;
            var minute = ParseTs(r.Minute);
            if (!result.TryGetValue(token, out var byMinute))
            {
                byMinute = new Dictionary<DateTime, MinuteBar>();
                result[token] = byMinute;
            }
            byMinute[minute] = new MinuteBar(token, minute, r.Open, r.High, r.Low, r.Close, r.Volume, r.Oi,
                r.Bid, r.Ask, r.BidQty, r.AskQty, (int)r.Ticks);
        }
        return result;
    }

    private class RecordedBarRow
    {
        public double Open { get; set; }
        public double High { get; set; }
        public double Low { get; set; }
        public double Close { get; set; }
        public long Volume { get; set; }
        public long Oi { get; set; }
        public double Bid { get; set; }
        public double Ask { get; set; }
        public long BidQty { get; set; }
        public long AskQty { get; set; }
        public long Ticks { get; set; }
    }

    private sealed class RecordedBarRowWithKey : RecordedBarRow
    {
        public long Token { get; set; }
        public string Minute { get; set; } = "";
    }
}
