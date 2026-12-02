using System.Globalization;
using Dapper;
using Microsoft.Data.Sqlite;
using TradeAlerts.Core;
using TradeAlerts.Util;

namespace TradeAlerts.Data;

/// <summary>SQLite storage: settings, daily instrument dumps, subscriptions and 1-minute bars.</summary>
public sealed partial class Database
{
    private const string Schema = """
        PRAGMA journal_mode=WAL;

        CREATE TABLE IF NOT EXISTS settings (
            key         TEXT PRIMARY KEY,
            value       TEXT NOT NULL,
            updated_at  TEXT NOT NULL
        );

        -- Kite reuses instrument tokens after expiry, so each day's dump is stored with its date.
        CREATE TABLE IF NOT EXISTS instruments (
            dump_date        TEXT    NOT NULL,
            instrument_token INTEGER NOT NULL,
            exchange_token   INTEGER,
            tradingsymbol    TEXT    NOT NULL,
            name             TEXT,
            expiry           TEXT,
            strike           REAL,
            tick_size        REAL,
            lot_size         INTEGER,
            instrument_type  TEXT,
            segment          TEXT,
            exchange         TEXT,
            PRIMARY KEY (dump_date, instrument_token)
        );
        CREATE INDEX IF NOT EXISTS ix_instruments_name ON instruments (dump_date, name, segment);

        CREATE TABLE IF NOT EXISTS subscriptions (
            trade_date       TEXT    NOT NULL,
            instrument_token INTEGER NOT NULL,
            role             TEXT    NOT NULL,
            PRIMARY KEY (trade_date, instrument_token)
        );

        CREATE TABLE IF NOT EXISTS minute_bars (
            trade_date       TEXT    NOT NULL,
            minute           TEXT    NOT NULL,
            instrument_token INTEGER NOT NULL,
            open             REAL,
            high             REAL,
            low              REAL,
            close            REAL,
            volume           INTEGER,
            oi               INTEGER,
            bid              REAL,
            ask              REAL,
            bid_qty          INTEGER,
            ask_qty          INTEGER,
            ticks            INTEGER,
            PRIMARY KEY (instrument_token, minute)
        );
        CREATE INDEX IF NOT EXISTS ix_minute_bars_date ON minute_bars (trade_date);

        CREATE TABLE IF NOT EXISTS recorder_runs (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            trade_date   TEXT NOT NULL,
            started_at   TEXT NOT NULL,
            ended_at     TEXT,
            subscribed   INTEGER,
            bars_written INTEGER,
            reconnects   INTEGER
        );
        """;

    private readonly string _connectionString;

    public string FilePath { get; }

    public Database(string path)
    {
        FilePath = Path.GetFullPath(path);
        var dir = Path.GetDirectoryName(FilePath);
        if (!string.IsNullOrEmpty(dir))
        {
            Directory.CreateDirectory(dir);
        }

        _connectionString = new SqliteConnectionStringBuilder
        {
            DataSource = FilePath,
            Mode = SqliteOpenMode.ReadWriteCreate
        }.ToString();

        bool unreliableAdded;
        using (var connection = Open())
        {
            connection.Execute(Schema);
            connection.Execute(HistorySchema);
            connection.Execute(AlertSchema);

            // Columns added in version 4 (existing databases are upgraded in place).
            AddColumnIfMissing(connection, "alerts", "be_trigger", "REAL");
            AddColumnIfMissing(connection, "alerts", "be_stop", "REAL NOT NULL DEFAULT 0");
            AddColumnIfMissing(connection, "alerts", "stop_moved", "INTEGER NOT NULL DEFAULT 0");
            unreliableAdded = AddColumnIfMissing(connection, "alerts", "unreliable", "INTEGER NOT NULL DEFAULT 0");

            // Version 8: step trailing stop.
            AddColumnIfMissing(connection, "alerts", "trail_step", "REAL");
            AddColumnIfMissing(connection, "alerts", "trail_gap", "REAL NOT NULL DEFAULT 0");
            AddColumnIfMissing(connection, "alerts", "stop_now", "REAL");
        }

        if (unreliableAdded)
        {
            int marked = MarkAlertsDuringGaps();
            if (marked > 0)
            {
                Console.WriteLine($"Marked {marked} earlier alert(s) as unreliable: prices were missing while they were open (app paused).");
            }
        }
    }

    private static bool AddColumnIfMissing(SqliteConnection connection, string table, string column, string definition)
    {
        var columns = connection.Query<string>($"SELECT name FROM pragma_table_info('{table}')");
        if (columns.Contains(column, StringComparer.OrdinalIgnoreCase))
        {
            return false;
        }
        connection.Execute($"ALTER TABLE {table} ADD COLUMN {column} {definition}");
        return true;
    }

    /// <summary>Token of an index (e.g. "NIFTY 50") from that day's instrument list, or the latest one saved.</summary>
    public uint? IndexToken(DateOnly date, string tradingSymbol)
    {
        using var c = Open();
        var token = c.ExecuteScalar<long?>(
            "SELECT instrument_token FROM instruments WHERE dump_date = @d AND tradingsymbol = @s LIMIT 1",
            new { d = Ist.DateKey(date), s = tradingSymbol });
        token ??= c.ExecuteScalar<long?>(
            "SELECT instrument_token FROM instruments WHERE tradingsymbol = @s ORDER BY dump_date DESC LIMIT 1",
            new { s = tradingSymbol });
        return token is long t ? (uint)t : null;
    }

    /// <summary>Runs of missing session minutes (at least minMinutes long) for one instrument on a recorded day.</summary>
    public List<(string From, string To, int Minutes)> GapRanges(DateOnly date, uint token, int minMinutes = 3)
    {
        var ranges = new List<(string From, string To, int Minutes)>();
        var missing = MissingMinutes(date, token);
        if (missing.Count == 0 || missing.Count >= 375)
        {
            return ranges; // complete, or not recorded at all
        }

        var minutes = missing
            .Select(t => int.Parse(t[..2], CultureInfo.InvariantCulture) * 60 + int.Parse(t[3..5], CultureInfo.InvariantCulture))
            .OrderBy(x => x)
            .ToList();

        void AddRun(int first, int last)
        {
            int length = last - first + 1;
            if (length >= minMinutes)
            {
                ranges.Add(($"{first / 60:00}:{first % 60:00}", $"{last / 60:00}:{last % 60:00}", length));
            }
        }

        int runStart = minutes[0], previous = minutes[0];
        for (int i = 1; i < minutes.Count; i++)
        {
            if (minutes[i] == previous + 1)
            {
                previous = minutes[i];
                continue;
            }
            AddRun(runStart, previous);
            runStart = previous = minutes[i];
        }
        AddRun(runStart, previous);
        return ranges;
    }

    public SqliteConnection Open()
    {
        var connection = new SqliteConnection(_connectionString);
        connection.Open();
        connection.Execute("PRAGMA busy_timeout=5000;");
        return connection;
    }

    // ---------- settings ----------

    public string? GetSetting(string key)
    {
        using var c = Open();
        return c.QueryFirstOrDefault<string>("SELECT value FROM settings WHERE key = @key", new { key });
    }

    public void SetSetting(string key, string value)
    {
        using var c = Open();
        c.Execute("""
            INSERT INTO settings (key, value, updated_at) VALUES (@key, @value, @at)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            new { key, value, at = DateTime.UtcNow.ToString("o", CultureInfo.InvariantCulture) });
    }

    // ---------- instruments ----------

    public int CountInstruments(DateOnly date)
    {
        using var c = Open();
        return c.ExecuteScalar<int>("SELECT COUNT(*) FROM instruments WHERE dump_date = @d", new { d = Ist.DateKey(date) });
    }

    public DateOnly? LatestInstrumentDate()
    {
        using var c = Open();
        var value = c.ExecuteScalar<string?>("SELECT MAX(dump_date) FROM instruments");
        return value is null
            ? null
            : DateOnly.ParseExact(value, "yyyy-MM-dd", CultureInfo.InvariantCulture);
    }

    public void SaveInstruments(DateOnly date, IReadOnlyCollection<Instrument> instruments)
    {
        var d = Ist.DateKey(date);
        using var c = Open();
        using var tx = c.BeginTransaction();
        c.Execute("DELETE FROM instruments WHERE dump_date = @d", new { d }, tx);
        c.Execute("""
            INSERT INTO instruments (dump_date, instrument_token, exchange_token, tradingsymbol, name, expiry,
                                     strike, tick_size, lot_size, instrument_type, segment, exchange)
            VALUES (@DumpDate, @Token, @ExchangeToken, @Symbol, @Name, @Expiry,
                    @Strike, @TickSize, @LotSize, @Type, @Segment, @Exchange)
            """,
            instruments.Select(i => new
            {
                DumpDate = d,
                Token = (long)i.InstrumentToken,
                ExchangeToken = i.ExchangeToken,
                Symbol = i.TradingSymbol,
                Name = i.Name,
                Expiry = i.Expiry?.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                Strike = i.Strike,
                TickSize = i.TickSize,
                LotSize = i.LotSize,
                Type = i.InstrumentType,
                Segment = i.Segment,
                Exchange = i.Exchange
            }),
            tx);
        tx.Commit();
    }

    public List<Instrument> LoadInstruments(DateOnly date)
    {
        using var c = Open();
        var rows = c.Query<InstrumentRow>("""
            SELECT instrument_token AS InstrumentToken, exchange_token AS ExchangeToken, tradingsymbol AS TradingSymbol,
                   name AS Name, expiry AS Expiry, strike AS Strike, tick_size AS TickSize, lot_size AS LotSize,
                   instrument_type AS InstrumentType, segment AS Segment, exchange AS Exchange
            FROM instruments WHERE dump_date = @d
            """, new { d = Ist.DateKey(date) });

        return rows.Select(r => new Instrument(
            (uint)r.InstrumentToken,
            r.ExchangeToken,
            r.TradingSymbol ?? "",
            r.Name ?? "",
            0,
            DateOnly.TryParseExact(r.Expiry, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var e) ? e : null,
            r.Strike,
            r.TickSize,
            (int)r.LotSize,
            r.InstrumentType ?? "",
            r.Segment ?? "",
            r.Exchange ?? "")).ToList();
    }

    private sealed class InstrumentRow
    {
        public long InstrumentToken { get; set; }
        public long ExchangeToken { get; set; }
        public string? TradingSymbol { get; set; }
        public string? Name { get; set; }
        public string? Expiry { get; set; }
        public double Strike { get; set; }
        public double TickSize { get; set; }
        public long LotSize { get; set; }
        public string? InstrumentType { get; set; }
        public string? Segment { get; set; }
        public string? Exchange { get; set; }
    }

    // ---------- subscriptions and bars ----------

    public void SaveSubscriptions(DateOnly date, IEnumerable<(uint Token, SubscriptionRole Role)> items)
    {
        var d = Ist.DateKey(date);
        using var c = Open();
        using var tx = c.BeginTransaction();
        c.Execute(
            "INSERT OR IGNORE INTO subscriptions (trade_date, instrument_token, role) VALUES (@d, @Token, @Role)",
            items.Select(x => new { d, Token = (long)x.Token, Role = x.Role.ToString() }),
            tx);
        tx.Commit();
    }

    public int InsertBars(IReadOnlyCollection<MinuteBar> bars)
    {
        if (bars.Count == 0)
        {
            return 0;
        }

        using var c = Open();
        using var tx = c.BeginTransaction();
        c.Execute("""
            INSERT OR REPLACE INTO minute_bars (trade_date, minute, instrument_token, open, high, low, close,
                                                volume, oi, bid, ask, bid_qty, ask_qty, ticks)
            VALUES (@TradeDate, @Minute, @Token, @Open, @High, @Low, @Close,
                    @Volume, @Oi, @Bid, @Ask, @BidQty, @AskQty, @Ticks)
            """,
            bars.Select(b => new
            {
                TradeDate = b.MinuteIst.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                Minute = Ist.MinuteKey(b.MinuteIst),
                Token = (long)b.Token,
                b.Open,
                b.High,
                b.Low,
                b.Close,
                b.Volume,
                Oi = b.OpenInterest,
                b.Bid,
                b.Ask,
                b.BidQty,
                b.AskQty,
                b.Ticks
            }),
            tx);
        tx.Commit();
        return bars.Count;
    }

    public long StartRun(DateOnly date)
    {
        using var c = Open();
        return c.ExecuteScalar<long>(
            "INSERT INTO recorder_runs (trade_date, started_at) VALUES (@d, @at); SELECT last_insert_rowid();",
            new { d = Ist.DateKey(date), at = Ist.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture) });
    }

    public void EndRun(long id, int subscribed, long barsWritten, long reconnects)
    {
        using var c = Open();
        c.Execute(
            "UPDATE recorder_runs SET ended_at = @at, subscribed = @subscribed, bars_written = @barsWritten, reconnects = @reconnects WHERE id = @id",
            new
            {
                id,
                at = Ist.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture),
                subscribed,
                barsWritten,
                reconnects
            });
    }

    // ---------- coverage report ----------

    public sealed class CoverageRow
    {
        public string Role { get; set; } = "";
        public long Subscribed { get; set; }
        public long WithData { get; set; }
        public double AvgMinutes { get; set; }
        public long FullSession { get; set; }
    }

    public List<CoverageRow> Coverage(DateOnly date, int fullSessionMinutes)
    {
        using var c = Open();
        return c.Query<CoverageRow>("""
            SELECT s.role AS Role,
                   COUNT(*) AS Subscribed,
                   SUM(CASE WHEN COALESCE(b.n, 0) > 0 THEN 1 ELSE 0 END) AS WithData,
                   AVG(COALESCE(b.n, 0) * 1.0) AS AvgMinutes,
                   SUM(CASE WHEN COALESCE(b.n, 0) >= @full THEN 1 ELSE 0 END) AS FullSession
            FROM subscriptions s
            LEFT JOIN (SELECT instrument_token, COUNT(*) AS n
                       FROM minute_bars WHERE trade_date = @d GROUP BY instrument_token) b
              ON b.instrument_token = s.instrument_token
            WHERE s.trade_date = @d
            GROUP BY s.role
            ORDER BY s.role
            """, new { d = Ist.DateKey(date), full = fullSessionMinutes }).ToList();
    }

    public (string? First, string? Last, long Bars) BarSpan(DateOnly date)
    {
        using var c = Open();
        var row = c.QueryFirst<(string? First, string? Last, long Bars)>(
            "SELECT MIN(minute), MAX(minute), COUNT(*) FROM minute_bars WHERE trade_date = @d",
            new { d = Ist.DateKey(date) });
        return row;
    }

    /// <summary>Session minutes (09:15 to 15:29) with no bar for the given token.</summary>
    public List<string> MissingMinutes(DateOnly date, uint token)
    {
        using var c = Open();
        var have = c.Query<string>(
                "SELECT minute FROM minute_bars WHERE trade_date = @d AND instrument_token = @t",
                new { d = Ist.DateKey(date), t = (long)token })
            .ToHashSet(StringComparer.Ordinal);

        var missing = new List<string>();
        var start = date.ToDateTime(new TimeOnly(9, 15));
        for (int m = 0; m < 375; m++)
        {
            var key = Ist.MinuteKey(start.AddMinutes(m));
            if (!have.Contains(key))
            {
                missing.Add(key[11..]);
            }
        }
        return missing;
    }
}
