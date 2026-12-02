using System.Globalization;

namespace TradeAlerts.Util;

/// <summary>Indian Standard Time helpers. All market times in this app are IST.</summary>
public static class Ist
{
    public static readonly TimeZoneInfo Zone = FindZone();

    private static TimeZoneInfo FindZone()
    {
        try
        {
            return TimeZoneInfo.FindSystemTimeZoneById("Asia/Kolkata");
        }
        catch (TimeZoneNotFoundException)
        {
            return TimeZoneInfo.FindSystemTimeZoneById("India Standard Time");
        }
    }

    public static DateTime Now => FromUtc(DateTime.UtcNow);

    public static DateOnly Today => DateOnly.FromDateTime(Now);

    public static DateTime FromUtc(DateTime utc) =>
        TimeZoneInfo.ConvertTimeFromUtc(DateTime.SpecifyKind(utc, DateTimeKind.Utc), Zone);

    /// <summary>The IST minute (seconds dropped) that a UTC instant falls in.</summary>
    public static DateTime MinuteOf(DateTime utc)
    {
        var t = FromUtc(utc);
        return new DateTime(t.Year, t.Month, t.Day, t.Hour, t.Minute, 0, DateTimeKind.Unspecified);
    }

    public static string MinuteKey(DateTime ist) =>
        ist.ToString("yyyy-MM-dd HH:mm", CultureInfo.InvariantCulture);

    public static string DateKey(DateOnly date) =>
        date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
}
