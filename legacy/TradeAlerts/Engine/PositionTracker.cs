using TradeAlerts.Core;
using TradeAlerts.Strategies;

namespace TradeAlerts.Engine;

/// <summary>An alert followed as if it had been taken (paper), until target, stop, invalidation or time.</summary>
public sealed class PaperPosition
{
    public PaperPosition(long alertId, Signal signal)
    {
        AlertId = alertId;
        Signal = signal;
    }

    public long AlertId { get; }
    public Signal Signal { get; }
    public bool IsClosed { get; private set; }
    public DateTime ExitTimeIst { get; private set; }
    public double ExitValue { get; private set; }
    public string ExitReason { get; private set; } = "";
    public double PnlPerUnit { get; private set; }

    /// <summary>Value per unit at the last check (exit-side prices).</summary>
    public double LastValue { get; private set; }

    /// <summary>True once the stop has been moved up after the trade went into profit.</summary>
    public bool StopMoved { get; private set; }

    /// <summary>True when prices were missing while the position was open (PC asleep, app paused).</summary>
    public bool Unreliable { get; private set; }

    /// <summary>A stop raised by the trailing rule (P&L per unit), if any.</summary>
    public double? RaisedStopPnl { get; private set; }

    /// <summary>The stop in force now, as P&L per unit.</summary>
    public double CurrentStopPnl => RaisedStopPnl ?? (StopMoved ? Signal.BreakevenStopPnl : Signal.StopPnl);

    /// <summary>Exit prices per leg (same order as Signal.Legs), for cost calculation.</summary>
    public IReadOnlyList<double> ExitPrices { get; private set; } = Array.Empty<double>();

    public void MoveStop() => StopMoved = true;

    /// <summary>Raises the stop to this P&L per unit (trailing stop).</summary>
    public void RaiseStop(double stopPnl)
    {
        StopMoved = true;
        RaisedStopPnl = stopPnl;
    }

    public void MarkUnreliable() => Unreliable = true;

    /// <summary>Highest P&L per unit seen while open (how far the trade went in your favour).</summary>
    public double BestPnl { get; private set; } = double.NegativeInfinity;

    public void SetLastValue(double value)
    {
        LastValue = value;
        BestPnl = Math.Max(BestPnl, value - Signal.EntryValue);
    }

    public void Close(DateTime timeIst, double value, IReadOnlyList<double> exitPrices, string reason)
    {
        IsClosed = true;
        ExitTimeIst = timeIst;
        ExitValue = value;
        LastValue = value;
        ExitPrices = exitPrices;
        ExitReason = reason;
        PnlPerUnit = value - Signal.EntryValue;
    }
}

public static class ExitReasons
{
    public const string Target = "target hit";
    public const string Stop = "stop hit";
    public const string Breakeven = "breakeven stop";
    public const string Trail = "trailing stop (profit locked)";
}

public sealed class PositionTracker
{
    private readonly List<PaperPosition> _open = new();

    public IReadOnlyList<PaperPosition> Open => _open;

    public PaperPosition Add(long alertId, Signal signal)
    {
        var position = new PaperPosition(alertId, signal);
        _open.Add(position);
        return position;
    }

    /// <summary>
    /// Checks every open position. Values use exit-side prices: long legs at the bid, short legs at the ask.
    /// Returns positions closed in this call; positions whose stop was moved up are added to stopMoved.
    /// </summary>
    public List<PaperPosition> Evaluate(DateTime nowIst, Func<Instrument, OptionQuote?> quoteOf, Func<string, double?> underlyingPrice,
        bool forceClose = false, List<PaperPosition>? stopMoved = null)
    {
        var closed = new List<PaperPosition>();
        foreach (var p in _open.ToList())
        {
            var s = p.Signal;
            var prices = new List<double>();
            bool complete = true;
            foreach (var leg in s.Legs)
            {
                var q = quoteOf(leg.Contract);
                if (q is null || q.Ltp <= 0)
                {
                    complete = false;
                    break;
                }
                prices.Add(leg.IsLong ? q.SellPrice : q.BuyPrice);
            }

            bool timeUp = forceClose || nowIst.TimeOfDay >= s.ExitBy;
            if (!complete)
            {
                if (timeUp && forceClose)
                {
                    // No price at the end of the day: close at entry (flat) so it is not left open.
                    p.Close(nowIst, s.EntryValue, s.Legs.Select(l => l.EntryPrice).ToList(), "closed without a price (no quote)");
                    _open.Remove(p);
                    closed.Add(p);
                }
                continue;
            }

            double value = 0;
            for (int i = 0; i < s.Legs.Count; i++)
            {
                value += s.Legs[i].Ratio * prices[i];
            }
            double pnl = value - s.EntryValue;
            p.SetLastValue(value);

            if (!p.StopMoved && s.BreakevenTriggerPnl is double trigger && pnl >= trigger && pnl < s.TargetPnl)
            {
                p.MoveStop();
                stopMoved?.Add(p);
            }

            if (s.TrailStepPnl is double step && step > 0 && p.BestPnl >= step && pnl < s.TargetPnl)
            {
                double level = Math.Floor(p.BestPnl / step + 1e-9) * step - s.TrailGapPnl;
                if (level > p.CurrentStopPnl + 1e-9)
                {
                    p.RaiseStop(level);
                    if (stopMoved is not null && !stopMoved.Contains(p))
                    {
                        stopMoved.Add(p);
                    }
                }
            }

            string? reason = null;
            if (pnl >= s.TargetPnl)
            {
                reason = ExitReasons.Target;
            }
            else if (pnl <= p.CurrentStopPnl)
            {
                reason = p.RaisedStopPnl is not null ? ExitReasons.Trail
                    : p.StopMoved ? ExitReasons.Breakeven : ExitReasons.Stop;
            }
            else if (s.InvalidationLevel is double level && underlyingPrice(s.Underlying) is double spot &&
                     (s.InvalidateBelow ? spot < level : spot > level))
            {
                reason = $"{s.Underlying} 1-min close {spot:N2} back {(s.InvalidateBelow ? "below" : "above")} {level:N2}";
            }
            else if (timeUp)
            {
                reason = forceClose ? "end of session" : $"time exit ({s.ExitBy:hh\\:mm})";
            }

            if (reason is not null)
            {
                p.Close(nowIst, value, prices, reason);
                _open.Remove(p);
                closed.Add(p);
            }
        }
        return closed;
    }
}
