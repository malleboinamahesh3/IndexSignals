using TradeAlerts.Strategies;

namespace TradeAlerts.Execution;

/// <summary>
/// Phase 5 hook (not active). Automatic order placement would plug in here, but only after:
/// a whitelisted static IP registered with Zerodha, an exchange Algo-ID for the strategy through the
/// broker, a kill switch, and Phase 3 paper results inside the backtest band. Until then the app only
/// prints alerts and you place orders yourself in Kite.
/// </summary>
public interface IOrderRouter
{
    Task<string> PlaceAsync(Signal signal, CancellationToken ct);
}

/// <summary>The only router in this build: refuses to place anything.</summary>
public sealed class AlertOnlyRouter : IOrderRouter
{
    public Task<string> PlaceAsync(Signal signal, CancellationToken ct) =>
        throw new NotSupportedException("This build is alerts-only. Place orders yourself in Kite.");
}
