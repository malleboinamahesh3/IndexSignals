using TradeAlerts.Config;

namespace TradeAlerts.Strategies;

/// <summary>
/// I1: NIFTY / SENSEX break of the 15-minute opening range, confirmed by VWAP side, option-chain OI
/// (when available) and a calm VIX. Buys a 0.55-0.65 delta option in the nearest weekly expiry
/// (the next one on expiry day). With ExpiryDayOnly (default) an index is only alerted on its own expiry day.
/// Every 15 minutes it notes why it did not alert, if it did not.
/// </summary>
public sealed class I1OpeningRangeBreakout : IStrategy
{
    private static readonly string[] Indices = { "NIFTY", "SENSEX" };

    private readonly I1Settings _s;
    private readonly TimeSpan _start;
    private readonly TimeSpan _end;
    private readonly TimeSpan _exitBy;
    private readonly HashSet<string> _fired = new();
    private readonly List<string> _notes = new();
    private DateOnly _day;

    public I1OpeningRangeBreakout(I1Settings settings)
    {
        _s = settings;
        _start = Hm.Parse(settings.EntryStart);
        _end = Hm.Parse(settings.EntryEnd);
        _exitBy = Hm.Parse(settings.ExitBy);
    }

    public string Id => "I1";

    public IReadOnlyList<string> TakeNotes()
    {
        var copy = _notes.ToList();
        _notes.Clear();
        return copy;
    }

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
        bool explain = time.Minutes % 15 == 0;

        foreach (var name in Indices)
        {
            if (_s.ExpiryDayOnly && !IsExpiryDay(m, name))
            {
                continue; // not this index's expiry day: no I1 alerts and no notes
            }

            var (signal, reason) = TryIndex(m, name);
            if (signal is not null)
            {
                _fired.Add(signal.DedupeKey);
                yield return signal;
            }
            else if (explain && reason is not null)
            {
                _notes.Add($"I1 {name}: no alert - {reason}");
            }
        }
    }

    /// <summary>True when the index's nearest expiry is today (holiday shifts included, from the contract list).</summary>
    private static bool IsExpiryDay(IMarketView m, string name)
    {
        var expiries = OptionPicker.Expiries(m.Contracts(name), m.Date);
        return expiries.Count > 0 && expiries[0] == m.Date;
    }

    private (Signal? Signal, string? Reason) TryIndex(IMarketView m, string name)
    {
        var s = m.Underlying(name);
        if (s is null || !s.HasData)
        {
            return (null, "no price data yet");
        }
        if (!s.OpeningRangeComplete)
        {
            return (null, "opening range (09:15-09:30) not complete");
        }

        var vix = m.Vix;
        double vixChange = vix is { HasData: true } && vix.Open > 0 ? (vix.Last / vix.Open - 1) * 100 : 0;
        if (vixChange > _s.MaxVixJumpPct)
        {
            return (null, $"India VIX up {vixChange:0.0}% today (limit {_s.MaxVixJumpPct:0.#}%)");
        }

        bool aboveRange = s.Last > s.OpeningRangeHigh;
        bool belowRange = s.Last < s.OpeningRangeLow;
        if (!aboveRange && !belowRange)
        {
            return (null, $"{s.Last:N2} is still inside the opening range {s.OpeningRangeLow:N2} - {s.OpeningRangeHigh:N2}");
        }

        bool isCall = aboveRange;
        if (isCall && s.Last <= s.Vwap)
        {
            return (null, $"above the opening range but below VWAP {s.Vwap:N2}");
        }
        if (!isCall && s.Last >= s.Vwap)
        {
            return (null, $"below the opening range but above VWAP {s.Vwap:N2}");
        }

        string side = isCall ? "CE" : "PE";
        string key = $"I1|{name}|{side}";
        if (_fired.Contains(key))
        {
            return (null, $"{(isCall ? "call" : "put")} already alerted today");
        }

        var expiries = OptionPicker.Expiries(m.Contracts(name), m.Date);
        if (expiries.Count == 0)
        {
            return (null, "no option contracts loaded");
        }
        var expiry = expiries[0] == m.Date && expiries.Count > 1 ? expiries[1] : expiries[0];

        string oiText = "OI: not checked";
        if (_s.RequireOiConfirmation && m.HasOpenInterest)
        {
            var (callAdded, putAdded) = OptionPicker.OiChangeNearSpot(m, name, expiries[0], s.Last, _s.OiStrikesEachSide);
            bool agrees = isCall ? putAdded >= callAdded : callAdded >= putAdded;
            if (!agrees)
            {
                return (null, isCall
                    ? $"broke above the range, but option OI does not confirm (calls added {callAdded:N0} > puts {putAdded:N0})"
                    : $"broke below the range, but option OI does not confirm (puts added {putAdded:N0} > calls {callAdded:N0})");
            }
            oiText = isCall
                ? $"OI: puts +{putAdded:N0} vs calls +{callAdded:N0} (put writing)"
                : $"OI: calls +{callAdded:N0} vs puts +{putAdded:N0} (call writing)";
        }

        var leg = OptionPicker.PickByDelta(m, name, expiry, isCall, s.Last, _s.MinDelta, _s.MaxDelta, _s.MaxSpreadPct);
        if (leg is null)
        {
            return (null, $"no option with delta {_s.MinDelta:0.00}-{_s.MaxDelta:0.00} and spread under {_s.MaxSpreadPct:0.#}%");
        }

        var facts = new List<string>
        {
            $"{name}  LTP {s.Last:N2}",
            isCall ? $"above 15-min range high {s.OpeningRangeHigh:N2}" : $"below 15-min range low {s.OpeningRangeLow:N2}",
            $"{(isCall ? "above" : "below")} VWAP {s.Vwap:N2}",
            oiText
        };
        if (vix is { HasData: true })
        {
            facts.Add($"VIX {vix.Last:0.00} ({vixChange:+0.0;-0.0}%)");
        }
        facts.Add($"breadth {m.BreadthPct:0}%");

        // Exit if a 1-minute candle closes back inside the range by more than the buffer.
        double buffer = Math.Max(0, _s.InvalidationBufferPct) / 100;
        double invalidation = isCall ? s.OpeningRangeHigh * (1 - buffer) : s.OpeningRangeLow * (1 + buffer);

        var signal = OptionPicker.LongOptionSignal(
            $"I1-ORB-{side}", Id, key, name, m, leg, _s.TargetPct, _s.StopPct, _exitBy, facts,
            invalidationLevel: invalidation,
            invalidateBelow: isCall,
            breakevenTriggerPct: _s.BreakevenTriggerPct,
            breakevenStopPct: _s.BreakevenStopPct);
        return (signal, null);
    }
}
