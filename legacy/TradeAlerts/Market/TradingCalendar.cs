namespace TradeAlerts.Market;

/// <summary>Trading days and expiry rules (NSE: Tuesday expiries, BSE: Thursday, since September 2025).</summary>
public sealed class TradingCalendar
{
    private readonly HashSet<DateOnly> _holidays;

    public TradingCalendar(HashSet<DateOnly> holidays)
    {
        _holidays = holidays;
    }

    public bool IsTradingDay(DateOnly date) =>
        date.DayOfWeek is not (DayOfWeek.Saturday or DayOfWeek.Sunday) && !_holidays.Contains(date);

    /// <summary>Trading days from <paramref name="from"/> to <paramref name="to"/>, both included.</summary>
    public int TradingDaysInclusive(DateOnly from, DateOnly to)
    {
        int count = 0;
        for (var d = from; d <= to; d = d.AddDays(1))
        {
            if (IsTradingDay(d))
            {
                count++;
            }
        }
        return count;
    }

    /// <summary>The date itself if it trades, otherwise the previous trading day.</summary>
    public DateOnly OnOrBefore(DateOnly date)
    {
        var d = date;
        while (!IsTradingDay(d))
        {
            d = d.AddDays(-1);
        }
        return d;
    }

    public DateOnly PreviousTradingDay(DateOnly date) => OnOrBefore(date.AddDays(-1));

    /// <summary>Next weekly expiries on or after a date (holiday expiries move to the previous trading day).</summary>
    public List<DateOnly> WeeklyExpiries(DateOnly from, DayOfWeek weekday, int count)
    {
        var result = new List<DateOnly>();
        var d = from;
        while (d.DayOfWeek != weekday)
        {
            d = d.AddDays(1);
        }

        // Walk back one week in case this week's expiry was moved earlier but is still on/after 'from'.
        for (var candidate = d.AddDays(-7); result.Count < count; candidate = candidate.AddDays(7))
        {
            var actual = OnOrBefore(candidate);
            if (actual >= from && !result.Contains(actual))
            {
                result.Add(actual);
            }
        }
        return result;
    }

    /// <summary>Monthly expiries (last given weekday of the month) on or after a date.</summary>
    public List<DateOnly> MonthlyExpiries(DateOnly from, DayOfWeek weekday, int count)
    {
        var result = new List<DateOnly>();
        var month = new DateOnly(from.Year, from.Month, 1);
        while (result.Count < count)
        {
            var last = month.AddMonths(1).AddDays(-1);
            while (last.DayOfWeek != weekday)
            {
                last = last.AddDays(-1);
            }
            var actual = OnOrBefore(last);
            if (actual >= from)
            {
                result.Add(actual);
            }
            month = month.AddMonths(1);
        }
        return result;
    }
}
