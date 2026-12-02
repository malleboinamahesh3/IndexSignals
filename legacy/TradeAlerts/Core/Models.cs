namespace TradeAlerts.Core;

/// <summary>One row of Kite's instrument dump.</summary>
public sealed record Instrument(
    uint InstrumentToken,
    long ExchangeToken,
    string TradingSymbol,
    string Name,
    double LastPrice,
    DateOnly? Expiry,
    double Strike,
    double TickSize,
    int LotSize,
    string InstrumentType,
    string Segment,
    string Exchange)
{
    public bool IsOption => InstrumentType is "CE" or "PE";
    public bool IsFuture => InstrumentType == "FUT";
}

/// <summary>One parsed tick from the Kite WebSocket.</summary>
public readonly record struct Tick(
    uint Token,
    double LastPrice,
    long Volume,
    long OpenInterest,
    double BestBid,
    double BestAsk,
    long BidQty,
    long AskQty,
    DateTime? ExchangeTimeUtc,
    DateTime ReceivedUtc);

/// <summary>A 1-minute bar built from ticks. MinuteIst is the bar's start minute in IST.</summary>
public sealed record MinuteBar(
    uint Token,
    DateTime MinuteIst,
    double Open,
    double High,
    double Low,
    double Close,
    long Volume,
    long OpenInterest,
    double Bid,
    double Ask,
    long BidQty,
    long AskQty,
    int Ticks);

/// <summary>A historical candle from Kite. TimeIst is the candle's start time in IST.</summary>
public sealed record Candle(
    DateTime TimeIst,
    double Open,
    double High,
    double Low,
    double Close,
    long Volume,
    long OpenInterest);

public enum SubscriptionRole
{
    Index,
    IndexFuture,
    IndexOption,
    StockUnderlying,
    StockOption
}
