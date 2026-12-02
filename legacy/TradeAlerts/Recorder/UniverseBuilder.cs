using TradeAlerts.Config;
using TradeAlerts.Core;

namespace TradeAlerts.Recorder;

/// <summary>What the recorder can subscribe to today, before strikes are picked around the spot price.</summary>
public sealed class UniversePlan
{
    public required Instrument NiftyIndex { get; init; }
    public required Instrument SensexIndex { get; init; }
    public Instrument? Vix { get; init; }
    public Instrument? NiftyFuture { get; init; }

    /// <summary>NSE equity instrument per F&O stock name (e.g. "SBIN").</summary>
    public required Dictionary<string, Instrument> StockUnderlyings { get; init; }

    /// <summary>Option contracts in the chosen expiries, keyed by underlying name ("NIFTY", "SENSEX", "SBIN" ...).</summary>
    public required Dictionary<string, List<Instrument>> OptionsByName { get; init; }

    public static bool IsIndexName(string name) => name is "NIFTY" or "SENSEX";

    /// <summary>The token whose price is the spot for an underlying name.</summary>
    public uint? SpotToken(string name) => name switch
    {
        "NIFTY" => NiftyIndex.InstrumentToken,
        "SENSEX" => SensexIndex.InstrumentToken,
        _ => StockUnderlyings.TryGetValue(name, out var eq) ? eq.InstrumentToken : null
    };
}

public static class UniverseBuilder
{
    /// <summary>NSE index derivatives that are not stock options.</summary>
    private static readonly HashSet<string> NseIndexNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"
    };

    public static UniversePlan Build(IReadOnlyList<Instrument> all, DateOnly today, RecorderSettings rs)
    {
        var nifty = all.FirstOrDefault(i => i.Exchange == "NSE" && i.Segment == "INDICES" && i.TradingSymbol == "NIFTY 50")
            ?? throw new InvalidOperationException("NIFTY 50 index not found in today's NSE instrument dump.");
        var sensex = all.FirstOrDefault(i => i.Exchange == "BSE" && i.Segment == "INDICES" && i.TradingSymbol == "SENSEX")
            ?? throw new InvalidOperationException("SENSEX index not found in today's BSE instrument dump.");

        var vix = all.FirstOrDefault(i => i.Exchange == "NSE" && i.Segment == "INDICES" && i.TradingSymbol == "INDIA VIX");

        var niftyFuture = all
            .Where(i => i.Segment == "NFO-FUT" && i.Name == "NIFTY" && i.Expiry >= today)
            .OrderBy(i => i.Expiry)
            .FirstOrDefault();

        var nfoOptions = all.Where(i => i.Segment == "NFO-OPT" && i.Expiry >= today).ToList();
        var bfoSensexOptions = all.Where(i => i.Segment == "BFO-OPT" && i.Name == "SENSEX" && i.Expiry >= today).ToList();

        var optionsByName = new Dictionary<string, List<Instrument>>(StringComparer.Ordinal)
        {
            ["NIFTY"] = TakeExpiries(nfoOptions.Where(i => i.Name == "NIFTY"), rs.IndexExpiries),
            ["SENSEX"] = TakeExpiries(bfoSensexOptions, rs.IndexExpiries)
        };

        var equities = all
            .Where(i => i.Exchange == "NSE" && i.InstrumentType == "EQ" && i.Segment == "NSE")
            .GroupBy(i => i.TradingSymbol, StringComparer.Ordinal)
            .ToDictionary(g => g.Key, g => g.First(), StringComparer.Ordinal);

        var stockUnderlyings = new Dictionary<string, Instrument>(StringComparer.Ordinal);
        foreach (var group in nfoOptions.Where(i => !NseIndexNames.Contains(i.Name)).GroupBy(i => i.Name, StringComparer.Ordinal))
        {
            if (!equities.TryGetValue(group.Key, out var equity))
            {
                continue; // no matching NSE cash instrument
            }

            var expiries = group.Select(i => i.Expiry!.Value).Distinct().OrderBy(e => e).ToList();
            int take = expiries.Count > 1 && expiries[0].DayNumber - today.DayNumber <= rs.StockNextExpiryWithinDays ? 2 : 1;
            var chosen = expiries.Take(take).ToHashSet();

            stockUnderlyings[group.Key] = equity;
            optionsByName[group.Key] = group.Where(i => chosen.Contains(i.Expiry!.Value)).ToList();
        }

        return new UniversePlan
        {
            NiftyIndex = nifty,
            SensexIndex = sensex,
            Vix = vix,
            NiftyFuture = niftyFuture,
            StockUnderlyings = stockUnderlyings,
            OptionsByName = optionsByName
        };
    }

    private static List<Instrument> TakeExpiries(IEnumerable<Instrument> contracts, int count)
    {
        var list = contracts.ToList();
        var chosen = list.Select(i => i.Expiry!.Value).Distinct().OrderBy(e => e).Take(count).ToHashSet();
        return list.Where(i => chosen.Contains(i.Expiry!.Value)).ToList();
    }

    /// <summary>CE and PE contracts within N strikes either side of the at-the-money strike, per expiry.</summary>
    public static IEnumerable<Instrument> SelectAroundSpot(IEnumerable<Instrument> contracts, double spot, int strikesEachSide)
    {
        foreach (var expiryGroup in contracts.GroupBy(c => c.Expiry))
        {
            var strikes = expiryGroup.Select(c => c.Strike).Distinct().OrderBy(s => s).ToList();
            if (strikes.Count == 0)
            {
                continue;
            }

            int atm = 0;
            double best = double.MaxValue;
            for (int k = 0; k < strikes.Count; k++)
            {
                double distance = Math.Abs(strikes[k] - spot);
                if (distance < best)
                {
                    best = distance;
                    atm = k;
                }
            }

            int lo = Math.Max(0, atm - strikesEachSide);
            int hi = Math.Min(strikes.Count - 1, atm + strikesEachSide);
            var wanted = strikes.GetRange(lo, hi - lo + 1).ToHashSet();

            foreach (var contract in expiryGroup)
            {
                if (wanted.Contains(contract.Strike))
                {
                    yield return contract;
                }
            }
        }
    }
}
