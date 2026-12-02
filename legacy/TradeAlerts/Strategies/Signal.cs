using TradeAlerts.Core;
using TradeAlerts.Market;

namespace TradeAlerts.Strategies;

public enum SignalKind
{
    BuyCall,
    BuyPut,
    BearCallSpread,
    BullPutSpread,
    CallButterfly,
    PutButterfly
}

/// <summary>A price snapshot for one option contract. OiChange is the change since 09:15 (0 if unknown).</summary>
public sealed record OptionQuote(double Ltp, double Bid, double Ask, long Oi, long OiChange)
{
    public double Mid => Bid > 0 && Ask > 0 ? (Bid + Ask) / 2 : Ltp;

    /// <summary>Price you would pay to buy now (ask, or LTP when there is no ask).</summary>
    public double BuyPrice => Ask > 0 ? Ask : Ltp;

    /// <summary>Price you would get selling now (bid, or LTP when there is no bid).</summary>
    public double SellPrice => Bid > 0 ? Bid : Ltp;

    /// <summary>Bid-ask spread as % of the ask; 100 when either side is missing.</summary>
    public double SpreadPct => Bid > 0 && Ask > 0 ? (Ask - Bid) / Ask * 100 : 100;
}

/// <summary>One option leg. Ratio is lots per strategy lot: +1 buy, -1 sell, -2 sell two.</summary>
public sealed record Leg(Instrument Contract, int Ratio, OptionQuote Quote, Greeks? Greeks)
{
    public bool IsLong => Ratio > 0;
    public bool IsCall => Contract.InstrumentType == "CE";

    /// <summary>Entry fill: buy legs at the ask, sell legs at the bid.</summary>
    public double EntryPrice => IsLong ? Quote.BuyPrice : Quote.SellPrice;
}

/// <summary>A trade idea produced by a strategy. Prices and P&L are per unit (per share / index point).</summary>
public sealed class Signal
{
    /// <summary>Display name, e.g. "R1-EARLY-CE".</summary>
    public required string Strategy { get; init; }

    /// <summary>Short id: I1, R1, I2, I3.</summary>
    public required string StrategyId { get; init; }

    /// <summary>One alert per key per day, e.g. "R1|SBIN|CE".</summary>
    public required string DedupeKey { get; init; }

    public required SignalKind Kind { get; init; }
    public required string Underlying { get; init; }
    public required DateTime TimeIst { get; init; }
    public required IReadOnlyList<Leg> Legs { get; init; }

    /// <summary>Close when P&L per unit reaches this (positive).</summary>
    public required double TargetPnl { get; init; }

    /// <summary>Close when P&L per unit falls to this (negative).</summary>
    public required double StopPnl { get; init; }

    public required TimeSpan ExitBy { get; init; }

    /// <summary>When P&L per unit reaches this, the stop is moved up (null = never).</summary>
    public double? BreakevenTriggerPnl { get; init; }

    /// <summary>The stop (P&L per unit) after it is moved: 0 = the entry price.</summary>
    public double BreakevenStopPnl { get; init; }

    /// <summary>
    /// Step trailing stop (null = off): each time the best P&L per unit reaches a whole multiple of this step,
    /// the stop moves to that multiple minus TrailGapPnl. E.g. step 10%, gap 6%: at +10% the stop goes to +4%,
    /// at +20% to +14%, at +30% to +24%.
    /// </summary>
    public double? TrailStepPnl { get; init; }

    public double TrailGapPnl { get; init; }

    /// <summary>Optional underlying level that cancels the idea (e.g. back inside the opening range).</summary>
    public double? InvalidationLevel { get; init; }

    /// <summary>True: exit if the underlying falls below the level. False: exit if it rises above.</summary>
    public bool InvalidateBelow { get; init; }

    public required int LotSize { get; init; }

    /// <summary>Worst planned loss per unit (to the stop for single options, structural max loss for spreads).</summary>
    public required double MaxLossPerUnit { get; init; }

    /// <summary>Facts about the underlying shown on the alert.</summary>
    public required IReadOnlyList<string> UnderlyingFacts { get; init; }

    public int TradingDaysToExpiry { get; init; }

    /// <summary>Net value per unit at entry: positive = debit paid, negative = credit received.</summary>
    public double EntryValue => Legs.Sum(l => l.Ratio * l.EntryPrice);

    public bool IsSingleLeg => Legs.Count == 1;

    public string ActionText => Kind switch
    {
        SignalKind.BuyCall => "BUY CALL",
        SignalKind.BuyPut => "BUY PUT",
        SignalKind.BearCallSpread => "SELL CALL SPREAD",
        SignalKind.BullPutSpread => "SELL PUT SPREAD",
        SignalKind.CallButterfly => "CALL BUTTERFLY",
        SignalKind.PutButterfly => "PUT BUTTERFLY",
        _ => Kind.ToString()
    };
}
