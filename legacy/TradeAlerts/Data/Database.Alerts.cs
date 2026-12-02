using System.Globalization;
using System.Text.Json;
using Dapper;
using TradeAlerts.Strategies;
using TradeAlerts.Util;

namespace TradeAlerts.Data;

/// <summary>Journal of every alert and its paper outcome, plus whether you took it.</summary>
public sealed partial class Database
{
    // Columns added later (be_trigger, be_stop, stop_moved, unreliable) are added by the constructor.
    private const string AlertSchema = """
        CREATE TABLE IF NOT EXISTS alerts (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            trade_date         TEXT NOT NULL,
            alert_time         TEXT NOT NULL,
            strategy           TEXT NOT NULL,
            strategy_id        TEXT NOT NULL,
            dedupe_key         TEXT NOT NULL,
            kind               TEXT NOT NULL,
            underlying         TEXT NOT NULL,
            legs_json          TEXT NOT NULL,
            entry_value        REAL NOT NULL,
            target_pnl         REAL NOT NULL,
            stop_pnl           REAL NOT NULL,
            exit_by            TEXT NOT NULL,
            invalidation_level REAL,
            invalidate_below   INTEGER NOT NULL DEFAULT 0,
            lot_size           INTEGER NOT NULL,
            max_loss_per_unit  REAL NOT NULL,
            days_to_expiry     INTEGER NOT NULL DEFAULT 0,
            facts              TEXT,
            alert_text         TEXT,
            status             TEXT NOT NULL DEFAULT 'open',
            exit_time          TEXT,
            exit_value         REAL,
            exit_reason        TEXT,
            pnl_per_unit       REAL,
            net_pnl_per_lot    REAL,
            capital_per_lot    REAL,
            taken              INTEGER
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_alerts_day_key ON alerts (trade_date, dedupe_key);
        """;

    public sealed record LegRecord(long Token, int Ratio, double Price, double Bid, double Ask, double Ltp);

    public sealed class AlertRow
    {
        public long Id { get; set; }
        public string TradeDate { get; set; } = "";
        public string AlertTime { get; set; } = "";
        public string Strategy { get; set; } = "";
        public string StrategyId { get; set; } = "";
        public string DedupeKey { get; set; } = "";
        public string Kind { get; set; } = "";
        public string Underlying { get; set; } = "";
        public string LegsJson { get; set; } = "[]";
        public double EntryValue { get; set; }
        public double TargetPnl { get; set; }
        public double StopPnl { get; set; }
        public string ExitBy { get; set; } = "15:00";
        public double? InvalidationLevel { get; set; }
        public long InvalidateBelow { get; set; }
        public long LotSize { get; set; }
        public double MaxLossPerUnit { get; set; }
        public long DaysToExpiry { get; set; }
        public string? Facts { get; set; }
        public string? AlertText { get; set; }
        public string Status { get; set; } = "open";
        public string? ExitTime { get; set; }
        public double? ExitValue { get; set; }
        public string? ExitReason { get; set; }
        public double? PnlPerUnit { get; set; }
        public double? NetPnlPerLot { get; set; }
        public double? CapitalPerLot { get; set; }
        public long? Taken { get; set; }
        public double? BeTrigger { get; set; }
        public double BeStop { get; set; }
        public long StopMoved { get; set; }
        public double? TrailStep { get; set; }
        public double TrailGap { get; set; }
        public double? StopNow { get; set; }
        public long Unreliable { get; set; }

        public List<LegRecord> Legs() =>
            JsonSerializer.Deserialize<List<LegRecord>>(LegsJson) ?? new List<LegRecord>();
    }

    private const string AlertColumns = """
        id AS Id, trade_date AS TradeDate, alert_time AS AlertTime, strategy AS Strategy, strategy_id AS StrategyId,
        dedupe_key AS DedupeKey, kind AS Kind, underlying AS Underlying, legs_json AS LegsJson, entry_value AS EntryValue,
        target_pnl AS TargetPnl, stop_pnl AS StopPnl, exit_by AS ExitBy, invalidation_level AS InvalidationLevel,
        invalidate_below AS InvalidateBelow, lot_size AS LotSize, max_loss_per_unit AS MaxLossPerUnit,
        days_to_expiry AS DaysToExpiry, facts AS Facts, alert_text AS AlertText, status AS Status, exit_time AS ExitTime,
        exit_value AS ExitValue, exit_reason AS ExitReason, pnl_per_unit AS PnlPerUnit, net_pnl_per_lot AS NetPnlPerLot,
        capital_per_lot AS CapitalPerLot, taken AS Taken, be_trigger AS BeTrigger, be_stop AS BeStop,
        stop_moved AS StopMoved, unreliable AS Unreliable,
        trail_step AS TrailStep, trail_gap AS TrailGap, stop_now AS StopNow
        """;

    public bool AlertExists(DateOnly date, string dedupeKey)
    {
        using var c = Open();
        return c.ExecuteScalar<long>(
            "SELECT COUNT(*) FROM alerts WHERE trade_date = @d AND dedupe_key = @k",
            new { d = Ist.DateKey(date), k = dedupeKey }) > 0;
    }

    public long InsertAlert(Signal s, string alertText, double capitalPerLot)
    {
        var legs = s.Legs.Select(l => new LegRecord(l.Contract.InstrumentToken, l.Ratio, l.EntryPrice, l.Quote.Bid, l.Quote.Ask, l.Quote.Ltp)).ToList();
        using var c = Open();
        return c.ExecuteScalar<long>("""
            INSERT INTO alerts (trade_date, alert_time, strategy, strategy_id, dedupe_key, kind, underlying, legs_json,
                                entry_value, target_pnl, stop_pnl, exit_by, invalidation_level, invalidate_below, lot_size,
                                max_loss_per_unit, days_to_expiry, facts, alert_text, status, capital_per_lot, be_trigger, be_stop, trail_step, trail_gap)
            VALUES (@TradeDate, @AlertTime, @Strategy, @StrategyId, @DedupeKey, @Kind, @Underlying, @LegsJson,
                    @EntryValue, @TargetPnl, @StopPnl, @ExitBy, @InvalidationLevel, @InvalidateBelow, @LotSize,
                    @MaxLossPerUnit, @DaysToExpiry, @Facts, @AlertText, 'open', @CapitalPerLot, @BeTrigger, @BeStop, @TrailStep, @TrailGap);
            SELECT last_insert_rowid();
            """,
            new
            {
                TradeDate = s.TimeIst.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                AlertTime = s.TimeIst.ToString("HH:mm:ss", CultureInfo.InvariantCulture),
                s.Strategy,
                s.StrategyId,
                s.DedupeKey,
                Kind = s.Kind.ToString(),
                s.Underlying,
                LegsJson = JsonSerializer.Serialize(legs),
                s.EntryValue,
                s.TargetPnl,
                s.StopPnl,
                ExitBy = s.ExitBy.ToString(@"hh\:mm", CultureInfo.InvariantCulture),
                s.InvalidationLevel,
                InvalidateBelow = s.InvalidateBelow ? 1 : 0,
                s.LotSize,
                s.MaxLossPerUnit,
                DaysToExpiry = s.TradingDaysToExpiry,
                Facts = string.Join(" | ", s.UnderlyingFacts),
                AlertText = alertText,
                CapitalPerLot = capitalPerLot,
                BeTrigger = s.BreakevenTriggerPnl,
                BeStop = s.BreakevenStopPnl,
                TrailStep = s.TrailStepPnl,
                TrailGap = s.TrailGapPnl
            });
    }

    public void MarkStopMoved(long id, double? stopNow = null)
    {
        using var c = Open();
        c.Execute("UPDATE alerts SET stop_moved = 1, stop_now = COALESCE(@stopNow, stop_now) WHERE id = @id", new { id, stopNow });
    }

    public void CloseAlert(long id, DateTime exitTimeIst, double exitValue, string reason, double pnlPerUnit, double netPnlPerLot, bool unreliable)
    {
        using var c = Open();
        c.Execute("""
            UPDATE alerts SET status = 'closed', exit_time = @t, exit_value = @v, exit_reason = @r,
                              pnl_per_unit = @p, net_pnl_per_lot = @n, unreliable = CASE WHEN @u = 1 THEN 1 ELSE unreliable END
            WHERE id = @id
            """,
            new
            {
                id,
                t = exitTimeIst.ToString("HH:mm:ss", CultureInfo.InvariantCulture),
                v = exitValue,
                r = reason,
                p = pnlPerUnit,
                n = netPnlPerLot,
                u = unreliable ? 1 : 0
            });
    }

    public List<AlertRow> Alerts(DateOnly date)
    {
        using var c = Open();
        return c.Query<AlertRow>($"SELECT {AlertColumns} FROM alerts WHERE trade_date = @d ORDER BY id",
            new { d = Ist.DateKey(date) }).ToList();
    }

    public List<AlertRow> AlertsBetween(DateOnly from, DateOnly to)
    {
        using var c = Open();
        return c.Query<AlertRow>($"SELECT {AlertColumns} FROM alerts WHERE trade_date >= @f AND trade_date <= @t ORDER BY id",
            new { f = Ist.DateKey(from), t = Ist.DateKey(to) }).ToList();
    }

    public bool MarkAlert(long id, bool taken)
    {
        using var c = Open();
        return c.Execute("UPDATE alerts SET taken = @taken WHERE id = @id", new { id, taken = taken ? 1 : 0 }) > 0;
    }

    /// <summary>
    /// Marks closed alerts as unreliable when the recorder has 3 or more missing NIFTY minutes between their
    /// entry and exit (the app was paused, e.g. laptop asleep). Run once when upgrading an older database.
    /// </summary>
    public int MarkAlertsDuringGaps()
    {
        List<(long Id, string TradeDate, string AlertTime, string? ExitTime)> rows;
        using (var c = Open())
        {
            rows = c.Query<(long Id, string TradeDate, string AlertTime, string? ExitTime)>(
                "SELECT id, trade_date, alert_time, exit_time FROM alerts WHERE status = 'closed' AND exit_time IS NOT NULL").ToList();
        }

        int marked = 0;
        foreach (var day in rows.GroupBy(r => r.TradeDate))
        {
            if (!DateOnly.TryParseExact(day.Key, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var date))
            {
                continue;
            }
            var token = IndexToken(date, "NIFTY 50");
            if (token is null)
            {
                continue;
            }

            var missing = MissingMinutes(date, token.Value);
            if (missing.Count >= 375)
            {
                continue; // that day was not recorded
            }
            var missingSet = missing.ToHashSet(StringComparer.Ordinal);

            foreach (var a in day)
            {
                if (a.ExitTime is null || a.AlertTime.Length < 5 || a.ExitTime.Length < 5)
                {
                    continue;
                }
                string from = a.AlertTime[..5], to = a.ExitTime[..5];
                int gapMinutes = missingSet.Count(m => string.CompareOrdinal(m, from) >= 0 && string.CompareOrdinal(m, to) < 0);
                if (gapMinutes >= 3)
                {
                    using var c = Open();
                    c.Execute("UPDATE alerts SET unreliable = 1 WHERE id = @id", new { id = a.Id });
                    marked++;
                }
            }
        }
        return marked;
    }
}
