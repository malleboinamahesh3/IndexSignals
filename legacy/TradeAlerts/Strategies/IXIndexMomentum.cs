using System.Globalization;
using TradeAlerts.Config;
using TradeAlerts.Market;

namespace TradeAlerts.Strategies;

/// <summary>
/// IX: every-day NIFTY / SENSEX option buying, from the 2-year study (Dec-2024 to Nov-2026).
///
/// IX-BREADTH (NIFTY and SENSEX): between 10:00 and 10:15, when at least 65% of F&O stocks are up and the index
/// is up at least 0.2% from its 09:15 close, buy a call (35% / -0.2% for a put). Study: ~69% (NIFTY) and ~72%
/// (SENSEX) of these made money, in both halves of the period.
///
/// IX-ORB (NIFTY): after the first 30 minutes, a 1-minute close 0.1% (of yesterday's close) beyond the 09:15-09:44
/// range, until 13:00. Exit if a 1-minute candle closes 0.25% back inside the range. Study: ~64% made money.
///
/// Both: nearest weekly expiry, option delta 0.50-0.65, stop -25%, step trailing stop (at +10% to +4%, at +20% to
/// +14%, ...), out by 15:00. At most one alert per index per signal type a day.
/// </summary>
public sealed class IXIndexMomentum : IStrategy
{
    private readonly IXSettings _s;
    private readonly TimeSpan _exitBy;
    private readonly List<string> _notes = new();
    private readonly HashSet<string> _fired = new();
    private readonly Dictionary<string, double> _firstClose = new();
    private readonly Dictionary<string, (double High, double Low)> _range = new();
    private DateOnly _day;

    public IXIndexMomentum(IXSettings settings)
    {
        _s = settings;
        _exitBy = Hm.Parse(settings.ExitBy);
    }

    public string Id => "IX";

    public IReadOnlyList<string> TakeNotes()
    {
        var copy = _notes.ToList();
        _notes.Clear();
        return copy;
    }

    private static IEnumerable<string> Names(string list) =>
        list.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);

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
            _firstClose.Clear();
            _range.Clear();
        }

        var time = m.NowIst.TimeOfDay;
        var rangeEnd = new TimeSpan(9, 15, 0).Add(TimeSpan.FromMinutes(_s.OrbRangeMinutes));

        foreach (var name in Names(_s.BreadthIndices).Concat(Names(_s.OrbIndices)).Distinct())
        {
            var s = m.Underlying(name);
            if (s is null || !s.HasData || s.PrevClose <= 0)
            {
                continue;
            }

            // The 09:15 close (first evaluation after the first minute) and the opening range, built minute by minute.
            if (!_firstClose.ContainsKey(name) && time <= new TimeSpan(9, 17, 0))
            {
                _firstClose[name] = s.Last;
            }
            // At the end of the range minutes the day's high and low are the opening range. Only taken within
            // 5 minutes, so a late start does not use a wrong range.
            if (!_range.ContainsKey(name) && time >= rangeEnd && time <= rangeEnd.Add(TimeSpan.FromMinutes(5)))
            {
                _range[name] = (s.High, s.Low);
            }
        }

        if (_s.BreadthEnabled && time >= Hm.Parse(_s.BreadthFrom) && time <= Hm.Parse(_s.BreadthUntil))
        {
            foreach (var name in Names(_s.BreadthIndices))
            {
                var signal = TryBreadth(m, name);
                if (signal is not null)
                {
                    yield return signal;
                }
            }
        }

        if (_s.OrbEnabled && time >= rangeEnd && time <= Hm.Parse(_s.OrbUntil))
        {
            foreach (var name in Names(_s.OrbIndices))
            {
                var signal = TryOrb(m, name);
                if (signal is not null)
                {
                    yield return signal;
                }
            }
        }
    }

    private Signal? TryBreadth(IMarketView m, string name)
    {
        string keyBase = $"IX-BREADTH|{name}";
        if (_fired.Contains(keyBase))
        {
            return null;
        }
        var s = m.Underlying(name);
        if (s is null || !s.HasData || !_firstClose.TryGetValue(name, out var first) || s.PrevClose <= 0)
        {
            return null;
        }

        double movePct = (s.Last - first) / s.PrevClose * 100;
        double breadth = m.BreadthPct;
        bool call = breadth >= _s.MinBreadthForCalls && movePct >= _s.MinMovePct;
        bool put = breadth <= _s.MaxBreadthForPuts && movePct <= -_s.MinMovePct;
        if (!call && !put)
        {
            return null;
        }

        var facts = new List<string>
        {
            $"{name} {s.Last:N2}",
            $"{movePct:+0.00;-0.00}% since 09:15 ({s.ChangePct:+0.00;-0.00}% on the day)",
            $"breadth {breadth:0}% of F&O stocks up",
            "2-year study: about 70% of these alerts made money"
        };
        var signal = Build(m, name, call, $"IX-BREADTH-{(call ? "CE" : "PE")}", keyBase, facts, null);
        if (signal is not null)
        {
            _fired.Add(keyBase);
        }
        return signal;
    }

    private Signal? TryOrb(IMarketView m, string name)
    {
        string keyBase = $"IX-ORB|{name}";
        if (_fired.Contains(keyBase) || !_range.TryGetValue(name, out var range))
        {
            return null;
        }
        var s = m.Underlying(name);
        if (s is null || !s.HasData || s.PrevClose <= 0)
        {
            return null;
        }

        double buffer = s.PrevClose * _s.OrbBreakPct / 100;
        double inside = s.PrevClose * _s.OrbInsidePct / 100;
        bool call = s.Last > range.High + buffer;
        bool put = s.Last < range.Low - buffer;
        if (!call && !put)
        {
            return null;
        }

        double invalidation = call ? range.High - inside : range.Low + inside;
        var facts = new List<string>
        {
            $"{name} {s.Last:N2}",
            $"broke the 09:15-{new TimeSpan(9, 15, 0).Add(TimeSpan.FromMinutes(_s.OrbRangeMinutes - 1)):hh\\:mm} range {range.Low:N2} - {range.High:N2}",
            $"breadth {m.BreadthPct:0}%",
            "2-year study: about 64% of these alerts made money"
        };
        var signal = Build(m, name, call, $"IX-ORB-{(call ? "CE" : "PE")}", keyBase, facts, invalidation);
        if (signal is not null)
        {
            _fired.Add(keyBase);
        }
        return signal;
    }

    private Signal? Build(IMarketView m, string name, bool call, string label, string key, List<string> facts, double? invalidation)
    {
        var s = m.Underlying(name)!;
        var expiries = OptionPicker.Expiries(m.Contracts(name), m.Date);
        if (expiries.Count == 0)
        {
            _notes.Add($"{label} {name}: no option contracts loaded.");
            return null;
        }

        var leg = OptionPicker.PickByDelta(m, name, expiries[0], call, s.Last, _s.MinDelta, _s.MaxDelta, _s.MaxSpreadPct);
        if (leg is null && expiries.Count > 1)
        {
            leg = OptionPicker.PickByDelta(m, name, expiries[1], call, s.Last, _s.MinDelta, _s.MaxDelta, _s.MaxSpreadPct);
        }
        if (leg is null)
        {
            _notes.Add($"{label} {name}: signal, but no option with delta {_s.MinDelta:0.00}-{_s.MaxDelta:0.00} and spread under {_s.MaxSpreadPct:0.#}%.");
            return null;
        }

        var clock = m.NowIst.ToString("HH:mm", CultureInfo.InvariantCulture);
        _notes.Add($"IX {clock}: {label} {name}.");
        return OptionPicker.LongOptionSignal(
            label, Id, key, name, m, leg, _s.TargetPct, _s.StopPct, _exitBy, facts,
            invalidationLevel: invalidation, invalidateBelow: call,
            trailStepPct: _s.TrailStepPct, trailGapPct: _s.TrailGapPct);
    }
}
