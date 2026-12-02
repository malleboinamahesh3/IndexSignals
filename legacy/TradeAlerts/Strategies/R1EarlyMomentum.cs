using TradeAlerts.Config;
using TradeAlerts.Market;

namespace TradeAlerts.Strategies;

/// <summary>
/// R1: early-session stock momentum (R1-EARLY-CE / PE).
///
/// A stock "shows momentum" when it is up (down) at least MinChangePct, beyond yesterday's high (low), trading at
/// MinRelativeVolume x its usual volume for the time, still within MaxDistanceFromDayExtremePct of the day's high
/// (low), and market breadth agrees.
///
/// With DecisionTime set (default 10:15) R1 decides once a day: it ranks the stocks showing momentum by relative
/// volume (strongest participation first) and alerts only the top MaxAlertsPerDay that also pass the quality
/// checks: not bought right at the day's high (MinPullbackFromExtremePct), option IV not above MaxIvPct, and
/// optionally not already too extended (MaxChangePct). With DecisionTime empty it alerts every qualifying stock
/// as soon as it appears between ScanStart and ScanEnd (the rules used up to 11-Nov-2026).
///
/// With KeepScanningUntil set (default 10:45) R1 keeps checking every minute after the decision and alerts
/// stocks that qualify later, strongest first, until MaxAlertsPerDay is reached.
/// </summary>
public sealed class R1EarlyMomentum : IStrategy
{
    private sealed record Candidate(UnderlyingState Stock, bool IsCall, double RelVolume, double DistancePct);

    private readonly R1Settings _s;
    private readonly TimeSpan _start;
    private readonly TimeSpan _end;
    private readonly TimeSpan _exitBy;
    private readonly TimeSpan? _decision;
    private readonly TimeSpan? _keepScanningUntil;
    private readonly HashSet<string> _fired = new();
    private readonly List<string> _notes = new();
    private DateOnly _day;
    private int _countToday;
    private bool _decided;

    public R1EarlyMomentum(R1Settings settings)
    {
        _s = settings;
        _start = Hm.Parse(settings.ScanStart);
        _end = Hm.Parse(settings.ScanEnd);
        _exitBy = Hm.Parse(settings.ExitBy);
        _decision = string.IsNullOrWhiteSpace(settings.DecisionTime) ? null : Hm.Parse(settings.DecisionTime);
        _keepScanningUntil = string.IsNullOrWhiteSpace(settings.KeepScanningUntil) ? null : Hm.Parse(settings.KeepScanningUntil);
    }

    public string Id => "R1";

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
            _countToday = 0;
            _decided = false;
            _extraFired = false;
        }

        foreach (var signal in GradeA(m))
        {
            yield return signal;
        }

        // Grade B, then the watch pick: only on a day without a grade-A alert, at most one of them a day.
        if (_countToday == 0 && !_extraFired)
        {
            var extra = TryTier(m, _s.GradeB, "B", "R1B", $"R1-B-STRONG",
                "Grade B - strong single setup (2-year study: about 66% of these made money)");
            extra ??= TryTier(m, _s.Watch, "WATCH", "R1W", $"R1-WATCH",
                "WATCH ONLY - no proven edge (2-year study: ~54% made money but lost on average). Paper-track or tiny size");
            if (extra is not null)
            {
                _extraFired = true;
                yield return extra;
            }
        }
    }

    private bool _extraFired;

    /// <summary>One alert for an extra grade, if a stock qualifies under its rules now.</summary>
    private Signal? TryTier(IMarketView m, R1TierSettings t, string grade, string strategyId, string label, string gradeText)
    {
        var time = m.NowIst.TimeOfDay;
        if (!t.Enabled || time < Hm.Parse(t.From) || time > Hm.Parse(t.Until))
        {
            return null;
        }

        var candidates = ScanRule(m, t.MinChangePct, t.MinRelativeVolume, t.MinBreadthForCalls, t.MaxBreadthForPuts, t.MaxDistanceFromDayExtremePct);
        foreach (var c in candidates.OrderByDescending(c => c.RelVolume))
        {
            var s = c.Stock;
            string side = c.IsCall ? "CE" : "PE";
            string key = $"R1|{s.Name}|{side}";
            if (_fired.Contains(key))
            {
                continue;
            }

            var expiries = OptionPicker.Expiries(m.Contracts(s.Name), m.Date);
            if (expiries.Count == 0)
            {
                continue;
            }
            var expiry = expiries[0];
            if (expiries.Count > 1 && m.Calendar.TradingDaysInclusive(m.Date, expiry) <= _s.NextMonthIfTradingDaysLeft)
            {
                expiry = expiries[1];
            }

            var leg = OptionPicker.PickByDelta(m, s.Name, expiry, c.IsCall, s.Last, _s.MinDelta, _s.MaxDelta, _s.MaxSpreadPct);
            if (leg is null)
            {
                continue;
            }

            var facts = new List<string>
            {
                $"{s.Name}  LTP {s.Last:N2}",
                $"{(c.IsCall ? "up" : "down")} {s.ChangePct:+0.0;-0.0}% by {m.NowIst:HH:mm}",
                c.IsCall ? $"above yesterday's high {s.PrevHigh:0.00}" : $"below yesterday's low {s.PrevLow:0.00}",
                $"volume {c.RelVolume:0.0}x usual for this time",
                $"breadth {m.BreadthPct:0}%",
                gradeText
            };

            _fired.Add(key);
            var clock = m.NowIst.ToString("HH:mm", System.Globalization.CultureInfo.InvariantCulture);
            _notes.Add($"R1 {clock}: no grade-A setup today; {(grade == "B" ? "grade-B" : "watch-only")} alert: {s.Name} {c.RelVolume:0.0}x.");
            return OptionPicker.LongOptionSignal(
                $"{label}-{side}", strategyId, $"{key}|{grade}", s.Name, m, leg, t.TargetPct, t.StopPct, _exitBy, facts,
                trailStepPct: t.TrailStepPct, trailGapPct: t.TrailGapPct);
        }
        return null;
    }

    /// <summary>Grade A: the main R1 rules (ranked at the decision time, then every minute until KeepScanningUntil).</summary>
    private IEnumerable<Signal> GradeA(IMarketView m)
    {
        var time = m.NowIst.TimeOfDay;
        bool firstDecision = false;
        if (_decision is TimeSpan decisionTime)
        {
            // The decision: the first closed minute at or after the decision time. After it, either stop (decide
            // once) or keep checking every minute until KeepScanningUntil for stocks that qualify later.
            var windowEnd = _keepScanningUntil is TimeSpan until && until > _end ? until : _end;
            if (time < decisionTime || time > windowEnd)
            {
                yield break;
            }
            if (_decided && _keepScanningUntil is null)
            {
                yield break;
            }
            firstDecision = !_decided;
            _decided = true;
        }
        else if (time < _start || time > _end)
        {
            yield break;
        }

        if (_countToday >= _s.MaxAlertsPerDay)
        {
            yield break;
        }

        var (qualified, skipped) = Scan(m);
        int showingMomentum = qualified.Count + skipped.Count;
        var picked = new List<string>();

        foreach (var c in qualified.OrderByDescending(c => c.RelVolume))
        {
            var s = c.Stock;
            string side = c.IsCall ? "CE" : "PE";
            string key = $"R1|{s.Name}|{side}";
            if (_fired.Contains(key))
            {
                continue;
            }

            if (_countToday >= _s.MaxAlertsPerDay)
            {
                skipped.Add($"{s.Name} ({c.RelVolume:0.0}x volume, not in the top {_s.MaxAlertsPerDay})");
                continue;
            }

            var expiries = OptionPicker.Expiries(m.Contracts(s.Name), m.Date);
            if (expiries.Count == 0)
            {
                skipped.Add($"{s.Name} (no option contracts)");
                continue;
            }
            var expiry = expiries[0];
            if (expiries.Count > 1 && m.Calendar.TradingDaysInclusive(m.Date, expiry) <= _s.NextMonthIfTradingDaysLeft)
            {
                expiry = expiries[1];
            }

            var leg = OptionPicker.PickByDelta(m, s.Name, expiry, c.IsCall, s.Last, _s.MinDelta, _s.MaxDelta, _s.MaxSpreadPct);
            if (leg is null)
            {
                skipped.Add($"{s.Name} (no option with delta {_s.MinDelta:0.00}-{_s.MaxDelta:0.00} and spread under {_s.MaxSpreadPct:0.#}%)");
                continue;
            }

            if (_s.MaxIvPct > 0 && leg.Greeks is { } greeks && greeks.Iv * 100 > _s.MaxIvPct)
            {
                skipped.Add($"{s.Name} (option IV {greeks.Iv * 100:0}%, above {_s.MaxIvPct:0}%)");
                continue;
            }

            var facts = new List<string>
            {
                $"{s.Name}  LTP {s.Last:N2}",
                $"{(c.IsCall ? "up" : "down")} {s.ChangePct:+0.0;-0.0}% by {m.NowIst:HH:mm}",
                c.IsCall ? $"above yesterday's high {s.PrevHigh:0.00}" : $"below yesterday's low {s.PrevLow:0.00}",
                $"volume {c.RelVolume:0.0}x usual for this time",
                c.IsCall ? $"day high {s.High:0.00} ({c.DistancePct:0.00}% below)" : $"day low {s.Low:0.00} ({c.DistancePct:0.00}% above)",
                $"breadth {m.BreadthPct:0}%"
            };
            if (_decision is not null)
            {
                facts.Add($"rank {_countToday + 1} of {qualified.Count}");
            }

            _fired.Add(key);
            _countToday++;
            picked.Add($"{s.Name} {c.RelVolume:0.0}x");
            yield return OptionPicker.LongOptionSignal(
                $"R1-EARLY-{side}", Id, key, s.Name, m, leg, _s.TargetPct, _s.StopPct, _exitBy, facts,
                breakevenTriggerPct: _s.BreakevenTriggerPct, breakevenStopPct: _s.BreakevenStopPct,
                trailStepPct: _s.TrailStepPct, trailGapPct: _s.TrailGapPct);
        }

        if (_decision is not null && !firstDecision)
        {
            // Later minutes: only say something when a later mover was alerted.
            if (picked.Count > 0)
            {
                var at = m.NowIst.ToString("HH:mm", System.Globalization.CultureInfo.InvariantCulture);
                _notes.Add($"R1 {at}: qualified after the {_s.DecisionTime} decision and alerted: {string.Join(", ", picked)} ({_countToday} of {_s.MaxAlertsPerDay} today).");
            }
        }
        else if (_decision is not null)
        {
            var clock = m.NowIst.ToString("HH:mm", System.Globalization.CultureInfo.InvariantCulture);
            _notes.Add(picked.Count > 0
                ? $"R1 {clock}: {showingMomentum} stock(s) showed momentum; alerted the strongest {picked.Count}: {string.Join(", ", picked)}."
                : $"R1 {clock}: {showingMomentum} stock(s) showed momentum, none passed all checks" +
                  (_keepScanningUntil is TimeSpan scanUntil ? $" yet - checking every minute until {scanUntil:hh\\:mm}." : " - no R1 alert today."));
            if (picked.Count > 0 && picked.Count < _s.MaxAlertsPerDay && _keepScanningUntil is TimeSpan more)
            {
                _notes.Add($"   Still checking every minute until {more:hh\\:mm} for up to {_s.MaxAlertsPerDay - picked.Count} more.");
            }
            if (skipped.Count > 0)
            {
                var shown = string.Join("; ", skipped.Take(8));
                _notes.Add($"   Not alerted: {shown}{(skipped.Count > 8 ? $"; and {skipped.Count - 8} more" : "")}.");
            }
        }
    }

    /// <summary>Stocks passing the basic momentum rules with the given thresholds (used by the extra grades).</summary>
    private static List<Candidate> ScanRule(IMarketView m, double minChange, double minRv, double minBreadthCalls, double maxBreadthPuts, double maxDistance)
    {
        double breadth = m.BreadthPct;
        var result = new List<Candidate>();
        foreach (var s in m.Stocks)
        {
            if (!s.HasData || s.PrevClose <= 0 || s.PrevHigh <= 0 || s.High <= 0 || s.Low <= 0)
            {
                continue;
            }
            if (s.RelativeVolume is not double rv || rv < minRv)
            {
                continue;
            }
            bool up = s.ChangePct >= minChange && s.Last > s.PrevHigh && breadth >= minBreadthCalls;
            bool down = s.ChangePct <= -minChange && s.Last < s.PrevLow && breadth <= maxBreadthPuts;
            if (!up && !down)
            {
                continue;
            }
            double distance = up ? (s.High - s.Last) / s.High * 100 : (s.Last - s.Low) / s.Low * 100;
            if (distance <= maxDistance)
            {
                result.Add(new Candidate(s, up, rv, distance));
            }
        }
        return result;
    }

    /// <summary>Stocks showing momentum: those passing every check, and those stopped by a quality check (with why).</summary>
    private (List<Candidate> Qualified, List<string> Skipped) Scan(IMarketView m)
    {
        double breadth = m.BreadthPct;
        var qualified = new List<Candidate>();
        var skipped = new List<string>();

        foreach (var s in m.Stocks)
        {
            if (!s.HasData || s.PrevClose <= 0 || s.PrevHigh <= 0 || s.High <= 0 || s.Low <= 0)
            {
                continue;
            }
            if (s.RelativeVolume is not double rv || rv < _s.MinRelativeVolume)
            {
                continue;
            }

            bool up = s.ChangePct >= _s.MinChangePct && s.Last > s.PrevHigh && breadth >= _s.MinBreadthForCalls;
            bool down = s.ChangePct <= -_s.MinChangePct && s.Last < s.PrevLow && breadth <= _s.MaxBreadthForPuts;
            if (!up && !down)
            {
                continue;
            }

            double distance = up ? (s.High - s.Last) / s.High * 100 : (s.Last - s.Low) / s.Low * 100;
            if (distance > _s.MaxDistanceFromDayExtremePct)
            {
                continue; // already fading away from the day's high (low)
            }

            if (_s.MinPullbackFromExtremePct > 0 && distance < _s.MinPullbackFromExtremePct)
            {
                skipped.Add($"{s.Name} (right at the day {(up ? "high" : "low")}, {distance:0.00}% away; needs {_s.MinPullbackFromExtremePct:0.0#}%)");
                continue;
            }

            if (_s.MaxChangePct > 0 && Math.Abs(s.ChangePct) > _s.MaxChangePct)
            {
                skipped.Add($"{s.Name} (already {s.ChangePct:+0.0;-0.0}%, limit {_s.MaxChangePct:0.0}%)");
                continue;
            }

            qualified.Add(new Candidate(s, up, rv, distance));
        }

        return (qualified, skipped);
    }
}
