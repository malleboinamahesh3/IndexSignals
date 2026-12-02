using TradeAlerts.Config;

namespace TradeAlerts.Strategies;

/// <summary>
/// I3: expiry-day broken-wing butterfly on NIFTY (Tuesday) or SENSEX (Thursday) when the index is calm
/// near VWAP. Buy 1 one wing inside, sell 2 at the money, buy 1 two wings outside.
/// Calls when at/above VWAP, puts when below. Max loss is fixed at entry.
/// </summary>
public sealed class I3ExpiryButterfly : IStrategy
{
    private static readonly string[] Indices = { "NIFTY", "SENSEX" };

    private readonly I3Settings _s;
    private readonly TimeSpan _start;
    private readonly TimeSpan _end;
    private readonly TimeSpan _exitBy;
    private readonly HashSet<string> _fired = new();
    private DateOnly _day;

    public I3ExpiryButterfly(I3Settings settings)
    {
        _s = settings;
        _start = Hm.Parse(settings.EntryStart);
        _end = Hm.Parse(settings.EntryEnd);
        _exitBy = Hm.Parse(settings.ExitBy);
    }

    public string Id => "I3";

    public IEnumerable<Signal> OnMinute(IMarketView m)
    {
        if (!_s.Enabled)
        {
            yield break;
        }
        if (m.Date != _day)
        {
            _day = m.Date;
            _fired.Clear();
        }

        var time = m.NowIst.TimeOfDay;
        if (time < _start || time > _end)
        {
            yield break;
        }

        foreach (var name in Indices)
        {
            string key = $"I3|{name}";
            if (_fired.Contains(key))
            {
                continue;
            }

            var contracts = m.Contracts(name);
            var expiries = OptionPicker.Expiries(contracts, m.Date);
            if (expiries.Count == 0 || expiries[0] != m.Date)
            {
                continue; // only on that index's expiry day
            }

            var s = m.Underlying(name);
            if (s is null || !s.HasData || s.Vwap <= 0)
            {
                continue;
            }

            double vwapDistancePct = Math.Abs(s.Last - s.Vwap) / s.Vwap * 100;
            if (vwapDistancePct > _s.MaxDistanceFromVwapPct)
            {
                continue;
            }

            var expiry = expiries[0];
            double step = OptionPicker.StrikeStep(contracts, expiry);
            if (step <= 0)
            {
                continue;
            }

            double center = Math.Round(s.Last / step) * step;
            double configuredWing = name == "NIFTY" ? _s.NiftyWing : _s.SensexWing;
            double wing = Math.Max(step, Math.Round(configuredWing / step) * step);
            bool calls = s.Last >= s.Vwap;

            double inner = calls ? center - wing : center + wing;
            double outer = calls ? center + 2 * wing : center - 2 * wing;

            var innerLeg = OptionPicker.LegAt(m, name, expiry, inner, calls, 1, s.Last, _s.MaxSpreadPct);
            var bodyLeg = OptionPicker.LegAt(m, name, expiry, center, calls, -2, s.Last, _s.MaxSpreadPct);
            var outerLeg = OptionPicker.LegAt(m, name, expiry, outer, calls, 1, s.Last, _s.MaxSpreadPct);
            if (innerLeg is null || bodyLeg is null || outerLeg is null)
            {
                continue;
            }

            var legs = new[] { innerLeg, bodyLeg, outerLeg };
            double entry = legs.Sum(l => l.Ratio * l.EntryPrice);

            // Payoff is 0 beyond the inner wing and -wing beyond the outer wing, so the worst case is wing + entry.
            double maxLoss = Math.Max(0.05, wing + entry);
            double basis = Math.Max(Math.Abs(entry), 0.05 * wing);

            var facts = new List<string>
            {
                $"{name}  LTP {s.Last:N2}",
                $"expiry day, VWAP {s.Vwap:N2} ({vwapDistancePct:0.00}% away)",
                $"day range {s.Low:N2} - {s.High:N2}"
            };

            _fired.Add(key);
            yield return new Signal
            {
                Strategy = $"I3-BWB-{(calls ? "CE" : "PE")}",
                StrategyId = Id,
                DedupeKey = key,
                Kind = calls ? SignalKind.CallButterfly : SignalKind.PutButterfly,
                Underlying = name,
                TimeIst = m.NowIst,
                Legs = legs,
                TargetPnl = _s.TargetMultipleOfDebit * basis,
                StopPnl = -maxLoss,
                ExitBy = _exitBy,
                LotSize = bodyLeg.Contract.LotSize,
                MaxLossPerUnit = maxLoss,
                UnderlyingFacts = facts,
                TradingDaysToExpiry = 1
            };
        }
    }
}
