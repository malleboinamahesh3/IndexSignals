using TradeAlerts.Config;

namespace TradeAlerts.Strategies;

public static class StrategyFactory
{
    public static readonly string[] AllIds = { "I1", "R1", "IX", "I2", "I3" };

    /// <summary>Fresh strategy instances (each keeps its own per-day state). Filter by id, or "all".</summary>
    public static List<IStrategy> Create(StrategySettings settings, string filter = "all")
    {
        var all = new List<IStrategy>
        {
            new I1OpeningRangeBreakout(settings.I1),
            new R1EarlyMomentum(settings.R1),
            new IXIndexMomentum(settings.IX),
            new I2CreditSpread(settings.I2),
            new I3ExpiryButterfly(settings.I3)
        };

        if (string.Equals(filter, "all", StringComparison.OrdinalIgnoreCase))
        {
            return all;
        }

        var wanted = filter.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
            .ToHashSet(StringComparer.OrdinalIgnoreCase);
        return all.Where(s => wanted.Contains(s.Id)).ToList();
    }
}
