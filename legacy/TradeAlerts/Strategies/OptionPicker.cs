using TradeAlerts.Core;
using TradeAlerts.Market;

namespace TradeAlerts.Strategies;

public static class OptionPicker
{
    /// <summary>Sorted distinct expiries on or after a date.</summary>
    public static List<DateOnly> Expiries(IReadOnlyList<Instrument> contracts, DateOnly from) =>
        contracts.Where(c => c.Expiry is not null && c.Expiry.Value >= from)
            .Select(c => c.Expiry!.Value)
            .Distinct()
            .OrderBy(e => e)
            .ToList();

    /// <summary>Smallest gap between strikes of one expiry (e.g. 50 for NIFTY).</summary>
    public static double StrikeStep(IReadOnlyList<Instrument> contracts, DateOnly expiry)
    {
        var strikes = contracts.Where(c => c.Expiry == expiry).Select(c => c.Strike).Distinct().OrderBy(s => s).ToList();
        double step = double.MaxValue;
        for (int i = 1; i < strikes.Count; i++)
        {
            double gap = strikes[i] - strikes[i - 1];
            if (gap > 0.0001 && gap < step)
            {
                step = gap;
            }
        }
        return step == double.MaxValue ? 0 : step;
    }

    public static Instrument? Find(IReadOnlyList<Instrument> contracts, DateOnly expiry, double strike, bool isCall)
    {
        string type = isCall ? "CE" : "PE";
        return contracts.FirstOrDefault(c => c.Expiry == expiry && c.InstrumentType == type && Math.Abs(c.Strike - strike) < 0.001);
    }

    public static Greeks? GreeksFor(IMarketView market, Instrument contract, OptionQuote quote, double spot)
    {
        if (contract.Expiry is not DateOnly expiry || quote.Mid <= 0)
        {
            return null;
        }
        double years = OptionMath.YearsToExpiry(market.NowIst, expiry);
        return OptionMath.Compute(contract.InstrumentType == "CE", spot, contract.Strike, years, market.RiskFreeRate, quote.Mid);
    }

    /// <summary>
    /// The CE or PE in one expiry whose |delta| is inside [minDelta, maxDelta] and closest to the middle,
    /// with an acceptable spread. Null if none qualifies.
    /// </summary>
    public static Leg? PickByDelta(IMarketView market, string name, DateOnly expiry, bool isCall, double spot,
        double minDelta, double maxDelta, double maxSpreadPct)
    {
        string type = isCall ? "CE" : "PE";
        double targetDelta = (minDelta + maxDelta) / 2;
        Leg? best = null;
        double bestDistance = double.MaxValue;

        foreach (var contract in market.Contracts(name))
        {
            if (contract.Expiry != expiry || contract.InstrumentType != type)
            {
                continue;
            }

            var quote = market.Quote(contract);
            if (quote is null || quote.Ltp <= 0 || quote.SpreadPct > maxSpreadPct)
            {
                continue;
            }

            var greeks = GreeksFor(market, contract, quote, spot);
            if (greeks is null)
            {
                continue;
            }

            double absDelta = Math.Abs(greeks.Delta);
            if (absDelta < minDelta || absDelta > maxDelta)
            {
                continue;
            }

            double distance = Math.Abs(absDelta - targetDelta);
            if (distance < bestDistance)
            {
                bestDistance = distance;
                best = new Leg(contract, 1, quote, greeks);
            }
        }
        return best;
    }

    /// <summary>A quoted leg at an exact strike, or null if missing or too wide.</summary>
    public static Leg? LegAt(IMarketView market, string name, DateOnly expiry, double strike, bool isCall, int ratio,
        double spot, double maxSpreadPct)
    {
        var contract = Find(market.Contracts(name), expiry, strike, isCall);
        if (contract is null)
        {
            return null;
        }
        var quote = market.Quote(contract);
        if (quote is null || quote.Ltp <= 0 || quote.SpreadPct > maxSpreadPct)
        {
            return null;
        }
        return new Leg(contract, ratio, quote, GreeksFor(market, contract, quote, spot));
    }

    /// <summary>Signal for buying one option with % target and stop on the premium (I1 and R1).</summary>
    public static Signal LongOptionSignal(
        string strategy, string strategyId, string dedupeKey, string underlying, IMarketView market, Leg leg,
        double targetPct, double stopPct, TimeSpan exitBy, IReadOnlyList<string> facts,
        double? invalidationLevel = null, bool invalidateBelow = false,
        double breakevenTriggerPct = 0, double breakevenStopPct = 0,
        double trailStepPct = 0, double trailGapPct = 0)
    {
        double entry = leg.EntryPrice;
        double target = entry * (1 + targetPct / 100);
        double stop = entry * (1 - stopPct / 100);
        var expiry = leg.Contract.Expiry ?? market.Date;

        return new Signal
        {
            Strategy = strategy,
            StrategyId = strategyId,
            DedupeKey = dedupeKey,
            Kind = leg.IsCall ? SignalKind.BuyCall : SignalKind.BuyPut,
            Underlying = underlying,
            TimeIst = market.NowIst,
            Legs = new[] { leg },
            TargetPnl = target - entry,
            StopPnl = stop - entry,
            ExitBy = exitBy,
            BreakevenTriggerPnl = breakevenTriggerPct > 0 && breakevenTriggerPct < targetPct ? entry * breakevenTriggerPct / 100 : null,
            BreakevenStopPnl = entry * Math.Max(0, breakevenStopPct) / 100,
            TrailStepPnl = trailStepPct > 0 ? entry * trailStepPct / 100 : null,
            TrailGapPnl = entry * Math.Max(0, trailGapPct) / 100,
            InvalidationLevel = invalidationLevel,
            InvalidateBelow = invalidateBelow,
            LotSize = leg.Contract.LotSize,
            MaxLossPerUnit = entry - stop,
            UnderlyingFacts = facts,
            TradingDaysToExpiry = market.Calendar.TradingDaysInclusive(market.Date, expiry)
        };
    }

    /// <summary>Open interest added on calls and on puts within N strikes of the spot, nearest expiry.</summary>
    public static (long CallAdded, long PutAdded) OiChangeNearSpot(IMarketView market, string name, DateOnly expiry, double spot, int strikesEachSide)
    {
        var strikes = market.Contracts(name)
            .Where(c => c.Expiry == expiry)
            .Select(c => c.Strike)
            .Distinct()
            .OrderBy(s => Math.Abs(s - spot))
            .Take(strikesEachSide * 2 + 1)
            .ToHashSet();

        long calls = 0, puts = 0;
        foreach (var contract in market.Contracts(name))
        {
            if (contract.Expiry != expiry || !strikes.Contains(contract.Strike))
            {
                continue;
            }
            var quote = market.Quote(contract);
            if (quote is null)
            {
                continue;
            }
            if (contract.InstrumentType == "CE") calls += quote.OiChange;
            else if (contract.InstrumentType == "PE") puts += quote.OiChange;
        }
        return (calls, puts);
    }
}
