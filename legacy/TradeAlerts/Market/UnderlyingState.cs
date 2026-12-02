using TradeAlerts.Core;

namespace TradeAlerts.Market;

public static class SessionClock
{
    public static readonly TimeSpan Open = new(9, 15, 0);
    public static readonly TimeSpan Close = new(15, 30, 0);
    public const int Minutes = 375;

    /// <summary>0 for the 09:15 minute, 374 for 15:29.</summary>
    public static int MinuteIndex(DateTime ist) => (int)Math.Floor((ist.TimeOfDay - Open).TotalMinutes);

    public static bool InSession(DateTime minuteIst) =>
        minuteIst.TimeOfDay >= Open && minuteIst.TimeOfDay < Close;
}

/// <summary>Average cumulative volume at each minute of the session, from past days.</summary>
public sealed class VolumeProfile
{
    private readonly double[] _averageCumulative;

    private VolumeProfile(double[] averageCumulative)
    {
        _averageCumulative = averageCumulative;
    }

    public double? AverageCumulativeAt(int minuteIndex) =>
        minuteIndex >= 0 && minuteIndex < _averageCumulative.Length && _averageCumulative[minuteIndex] > 0
            ? _averageCumulative[minuteIndex]
            : null;

    /// <summary>Builds the profile from several past sessions of 1-minute candles. Needs at least 5 days.</summary>
    public static VolumeProfile? Build(IReadOnlyList<IReadOnlyList<Candle>> sessions)
    {
        var usable = sessions.Where(s => s.Count > 0).ToList();
        if (usable.Count < 5)
        {
            return null;
        }

        var sum = new double[SessionClock.Minutes];
        foreach (var session in usable)
        {
            var perMinute = new double[SessionClock.Minutes];
            foreach (var candle in session)
            {
                int i = SessionClock.MinuteIndex(candle.TimeIst);
                if (i >= 0 && i < SessionClock.Minutes)
                {
                    perMinute[i] += candle.Volume;
                }
            }

            double running = 0;
            for (int i = 0; i < SessionClock.Minutes; i++)
            {
                running += perMinute[i];
                sum[i] += running;
            }
        }

        for (int i = 0; i < sum.Length; i++)
        {
            sum[i] /= usable.Count;
        }
        return new VolumeProfile(sum);
    }
}

/// <summary>Intraday state of one underlying (index, VIX or stock), updated once per closed minute.</summary>
public sealed class UnderlyingState
{
    private double _priceVolumeSum;
    private double _weightSum;

    public UnderlyingState(string name, uint token, bool isIndex)
    {
        Name = name;
        Token = token;
        IsIndex = isIndex;
    }

    public string Name { get; }
    public uint Token { get; }
    public bool IsIndex { get; }

    // Previous session.
    public double PrevClose { get; set; }
    public double PrevHigh { get; set; }
    public double PrevLow { get; set; }
    public VolumeProfile? Profile { get; set; }

    /// <summary>Annualised volatility of daily closes over recent sessions (0 if unknown).</summary>
    public double RealizedVol { get; set; }

    // Today.
    public bool HasData { get; private set; }
    public double Open { get; private set; }
    public double High { get; private set; }
    public double Low { get; private set; }
    public double Last { get; private set; }
    public long CumulativeVolume { get; private set; }
    public double OpeningRangeHigh { get; private set; }
    public double OpeningRangeLow { get; private set; }
    public bool OpeningRangeComplete { get; private set; }
    public DateTime LastMinute { get; private set; }

    /// <summary>Close of the last completed 1-minute candle (not moved by live ticks).</summary>
    public double LastClose { get; private set; }

    /// <summary>Volume-weighted average price; for indices (no volume) the session's average typical price.</summary>
    public double Vwap => _weightSum > 0 ? _priceVolumeSum / _weightSum : Last;

    public double ChangePct => PrevClose > 0 && Last > 0 ? (Last / PrevClose - 1) * 100 : 0;

    /// <summary>Today's volume so far divided by the usual volume by this minute.</summary>
    public double? RelativeVolume
    {
        get
        {
            if (Profile is null || !HasData)
            {
                return null;
            }
            var average = Profile.AverageCumulativeAt(SessionClock.MinuteIndex(LastMinute));
            return average is double avg && avg > 0 ? CumulativeVolume / avg : null;
        }
    }

    /// <summary>Feeds one closed 1-minute bar. Bars outside 09:15-15:29 are ignored.</summary>
    public void OnMinute(DateTime minuteIst, double open, double high, double low, double close, long minuteVolume)
    {
        if (!SessionClock.InSession(minuteIst) || close <= 0)
        {
            return;
        }

        if (!HasData)
        {
            HasData = true;
            Open = open > 0 ? open : close;
            High = high;
            Low = low > 0 ? low : close;
        }

        if (high > High) High = high;
        if (low > 0 && low < Low) Low = low;
        Last = close;
        LastClose = close;
        LastMinute = minuteIst;

        long volume = Math.Max(0, minuteVolume);
        CumulativeVolume += volume;

        double typical = (high + low + close) / 3.0;
        double weight = IsIndex ? 1.0 : volume;
        _priceVolumeSum += typical * weight;
        _weightSum += weight;

        var time = minuteIst.TimeOfDay;
        if (time < new TimeSpan(9, 30, 0))
        {
            OpeningRangeHigh = OpeningRangeHigh == 0 ? high : Math.Max(OpeningRangeHigh, high);
            OpeningRangeLow = OpeningRangeLow == 0 ? low : Math.Min(OpeningRangeLow, low);
        }
        if (time >= new TimeSpan(9, 29, 0) && OpeningRangeHigh > 0)
        {
            OpeningRangeComplete = true;
        }
    }

    /// <summary>Latest price between minute bars (live only), used for exits.</summary>
    public void UpdateLast(double price)
    {
        if (price > 0 && HasData)
        {
            Last = price;
        }
    }

    /// <summary>Sets previous-session values, volume profile and realised volatility from past sessions.</summary>
    public void LoadHistory(IReadOnlyList<IReadOnlyList<Candle>> pastSessionsOldestFirst, int profileDays)
    {
        var sessions = pastSessionsOldestFirst.Where(s => s.Count > 0).ToList();
        if (sessions.Count == 0)
        {
            return;
        }

        var previous = sessions[^1];
        PrevClose = previous[^1].Close;
        PrevHigh = previous.Max(c => c.High);
        PrevLow = previous.Min(c => c.Low);

        if (!IsIndex)
        {
            Profile = VolumeProfile.Build(sessions.TakeLast(profileDays).ToList());
        }

        var closes = sessions.TakeLast(21).Select(s => s[^1].Close).Where(c => c > 0).ToList();
        if (closes.Count >= 6)
        {
            var returns = new List<double>();
            for (int i = 1; i < closes.Count; i++)
            {
                returns.Add(Math.Log(closes[i] / closes[i - 1]));
            }
            double mean = returns.Average();
            double variance = returns.Sum(r => (r - mean) * (r - mean)) / (returns.Count - 1);
            RealizedVol = Math.Sqrt(variance) * Math.Sqrt(252);
        }
    }
}
