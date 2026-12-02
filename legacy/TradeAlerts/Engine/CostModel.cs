using TradeAlerts.Config;
using TradeAlerts.Strategies;

namespace TradeAlerts.Engine;

/// <summary>Round-trip charges and slippage for an options position, in rupees per strategy lot.</summary>
public sealed class CostModel
{
    private readonly CostSettings _c;

    public CostModel(CostSettings settings)
    {
        _c = settings;
    }

    /// <summary>
    /// Net P&L per lot after slippage and charges. Entry and exit prices are per leg, same order as the legs.
    /// </summary>
    public (double Gross, double Charges, double Net) Evaluate(Signal s, IReadOnlyList<double> exitPrices)
    {
        double gross = 0;
        double charges = 0;
        double slip = _c.SlippagePct / 100;

        for (int i = 0; i < s.Legs.Count; i++)
        {
            var leg = s.Legs[i];
            double qty = Math.Abs(leg.Ratio) * s.LotSize;
            double entry = leg.EntryPrice;
            double exit = i < exitPrices.Count ? exitPrices[i] : entry;

            // Long: buy at entry, sell at exit. Short: sell at entry, buy at exit. Slippage makes each fill worse.
            double buyPrice = leg.IsLong ? entry * (1 + slip) : exit * (1 + slip);
            double sellPrice = leg.IsLong ? exit * (1 - slip) : entry * (1 - slip);
            gross += (sellPrice - buyPrice) * qty;

            double buyTurnover = buyPrice * qty;
            double sellTurnover = sellPrice * qty;
            double brokerage = 2 * _c.BrokeragePerOrder;
            double exchange = (buyTurnover + sellTurnover) * _c.ExchangePct / 100;
            double sebi = (buyTurnover + sellTurnover) * _c.SebiPct / 100;
            double stt = sellTurnover * _c.SttSellPct / 100;
            double stamp = buyTurnover * _c.StampBuyPct / 100;
            double gst = (brokerage + exchange + sebi) * _c.GstPct / 100;
            charges += brokerage + exchange + sebi + stt + stamp + gst;
        }

        return (gross, charges, gross - charges);
    }

    /// <summary>Capital at risk per lot used for % returns: premium paid for single options, max loss otherwise.</summary>
    public static double CapitalPerLot(Signal s) =>
        s.IsSingleLeg ? s.EntryValue * s.LotSize : Math.Max(s.MaxLossPerUnit, 0.05) * s.LotSize;
}
