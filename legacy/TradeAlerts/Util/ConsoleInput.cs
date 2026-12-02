namespace TradeAlerts.Util;

/// <summary>
/// One shared console reader. Everyone waiting for input (the login, the command prompt) awaits the same
/// pending read, so a typed line is never lost to a stale reader.
/// </summary>
public static class ConsoleInput
{
    private static readonly object Gate = new();
    private static Task<string?>? _pending;

    /// <summary>True while the Kite login is waiting for input; the command prompt ignores lines then.</summary>
    public static volatile bool LoginInProgress;

    public static Task<string?> NextLine()
    {
        lock (Gate)
        {
            if (_pending is null || _pending.IsCompleted)
            {
                _pending = Task.Run(Console.ReadLine);
            }
            return _pending;
        }
    }
}
