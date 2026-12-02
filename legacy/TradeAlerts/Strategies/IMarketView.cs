using TradeAlerts.Core;
using TradeAlerts.Market;

namespace TradeAlerts.Strategies;

/// <summary>
/// What a strategy can see at the close of a minute. Implemented by the live engine and by the backtester,
/// so the same strategy code runs in both.
/// </summary>
public interface IMarketView
{
    /// <summary>The moment of evaluation: the end of the minute just closed (IST).</summary>
    DateTime NowIst { get; }

    DateOnly Date { get; }

    UnderlyingState? Underlying(string name);

    IEnumerable<UnderlyingState> Stocks { get; }

    /// <summary>Share of F&O stocks trading above yesterday's close, in %.</summary>
    double BreadthPct { get; }

    UnderlyingState? Vix { get; }

    /// <summary>Option contracts available for an underlying ("NIFTY", "SENSEX", "SBIN" ...).</summary>
    IReadOnlyList<Instrument> Contracts(string name);

    OptionQuote? Quote(Instrument contract);

    /// <summary>False in backtests without recorded option data (no open interest history).</summary>
    bool HasOpenInterest { get; }

    TradingCalendar Calendar { get; }

    double RiskFreeRate { get; }
}

public interface IStrategy
{
    string Id { get; }

    /// <summary>Called once per closed minute. Must not return the same idea twice in one day.</summary>
    IEnumerable<Signal> OnMinute(IMarketView market);

    /// <summary>Short explanations collected since the last call (why an alert was or was not given).</summary>
    IReadOnlyList<string> TakeNotes() => Array.Empty<string>();
}
