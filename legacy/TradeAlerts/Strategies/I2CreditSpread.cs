using TradeAlerts.Config;

namespace TradeAlerts.Strategies;

/// <summary>
/// I2: defined-risk credit spread on NIFTY / SENSEX in a range-bound session (price inside the opening
/// range, close to VWAP, VIX steady). Sells the ATM option and buys a wing about 0.8% away, in the
/// nearest expiry after today. Side follows VWAP: at/above VWAP sell a put spread, below sell a call spread.
/// </summary>
public sealed class I2CreditSpread : IStrategy
{
    private static readonly string[] Indices = { "NIFTY", "SENSEX" };

    private readonly I2Settings _s;
    private readonly TimeSpan _start;
    private readonly TimeSpan _end;
    private readonly TimeSpan _exitBy;
    private readonly HashSet<string> _fired = new();
    private DateOnly _day;

    public I2CreditSpread(I2Settings settings)
    {
        _s = settings;
        _start = Hm.Parse(settings.EntryStart);
        _end = Hm.Parse(settings.EntryEnd);
        _exitBy = Hm.Parse(settings.ExitBy);
    }

    public string Id => "I2";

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

        var vix = m.Vix;
        double vixMove = vix is { HasData: true } && vix.Open > 0 ? (vix.Last / vix.Open - 1) * 100 : 0;
        if (Math.Abs(vixMove) > _s.MaxVixMovePct)
        {
            yield break;
        }

        foreach (var name in Indices)
        {
            string key = $"I2|{name}";
            if (_fired.Contains(key))
            {
                continue;
            }

            var s = m.Underlying(name);
            if (s is null || !s.OpeningRangeComplete || s.Vwap <= 0)
            {
                continue;
            }

            bool insideRange = s.Last <= s.OpeningRangeHigh && s.Last >= s.OpeningRangeLow;
            double vwapDistancePct = Math.Abs(s.Last - s.Vwap) / s.Vwap * 100;
            if (!insideRange || vwapDistancePct > _s.MaxDistanceFromVwapPct)
            {
                continue;
            }

            var contracts = m.Contracts(name);
            var expiries = OptionPicker.Expiries(contracts, m.Date.AddDays(1));
            if (expiries.Count == 0)
            {
                continue;
            }
            var expiry = expiries[0];
            double step = OptionPicker.StrikeStep(contracts, expiry);
            if (step <= 0)
            {
                continue;
            }

            double atm = Math.Round(s.Last / step) * step;
            double wing = Math.Max(step, Math.Round(s.Last * _s.WingPct / 100 / step) * step);
            bool bullPut = s.Last >= s.Vwap;
            bool isCall = !bullPut;

            var shortLeg = OptionPicker.LegAt(m, name, expiry, atm, isCall, -1, s.Last, _s.MaxSpreadPct);
            var longLeg = OptionPicker.LegAt(m, name, expiry, bullPut ? atm - wing : atm + wing, isCall, 1, s.Last, _s.MaxSpreadPct);
            if (shortLeg is null || longLeg is null)
            {
                continue;
            }

            double credit = shortLeg.EntryPrice - longLeg.EntryPrice;
            if (credit <= 0)
            {
                continue;
            }

            var facts = new List<string>
            {
                $"{name}  LTP {s.Last:N2}",
                $"inside 15-min range {s.OpeningRangeLow:N2} - {s.OpeningRangeHigh:N2}",
                $"VWAP {s.Vwap:N2} ({vwapDistancePct:0.00}% away)"
            };
            if (vix is { HasData: true })
            {
                facts.Add($"VIX {vix.Last:0.00} ({vixMove:+0.0;-0.0}%)");
            }

            _fired.Add(key);
            yield return new Signal
            {
                Strategy = $"I2-CREDIT-{(isCall ? "CE" : "PE")}",
                StrategyId = Id,
                DedupeKey = key,
                Kind = bullPut ? SignalKind.BullPutSpread : SignalKind.BearCallSpread,
                Underlying = name,
                TimeIst = m.NowIst,
                Legs = new[] { shortLeg, longLeg },
                TargetPnl = credit * _s.TakeProfitPctOfCredit / 100,
                StopPnl = -credit * _s.StopLossPctOfCredit / 100,
                ExitBy = _exitBy,
                InvalidationLevel = bullPut ? s.OpeningRangeLow : s.OpeningRangeHigh,
                InvalidateBelow = bullPut,
                LotSize = shortLeg.Contract.LotSize,
                MaxLossPerUnit = wing - credit,
                UnderlyingFacts = facts,
                TradingDaysToExpiry = m.Calendar.TradingDaysInclusive(m.Date, expiry)
            };
        }
    }
}
