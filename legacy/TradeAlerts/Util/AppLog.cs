using System.Globalization;
using System.Text;

namespace TradeAlerts.Util;

/// <summary>
/// Where messages go. Show and Warn: the window and the day's log file. Info: the log file only (routine status,
/// connection details). One lock keeps alert boxes and messages from mixing in the window.
/// </summary>
public static class AppLog
{
    public static readonly object ConsoleLock = new();
    private static readonly object FileLock = new();
    private static string? _folder;
    private static StreamWriter? _writer;
    private static DateOnly _writerDay;

    public static string? Folder => _folder;

    public static void Init(string folder)
    {
        try
        {
            Directory.CreateDirectory(folder);
            _folder = folder;
        }
        catch (Exception)
        {
            _folder = null;
        }
    }

    /// <summary>Log file only.</summary>
    public static void Info(string message) => WriteFile(Stamp(message));

    /// <summary>Window and log file.</summary>
    public static void Show(string message)
    {
        var line = Stamp(message);
        lock (ConsoleLock)
        {
            Console.WriteLine(line);
        }
        WriteFile(line);
    }

    /// <summary>Window (in yellow) and log file.</summary>
    public static void Warn(string message)
    {
        var line = Stamp(message);
        lock (ConsoleLock)
        {
            var previous = Console.ForegroundColor;
            Console.ForegroundColor = ConsoleColor.Yellow;
            Console.WriteLine(line);
            Console.ForegroundColor = previous;
        }
        WriteFile("WARN " + line);
    }

    /// <summary>Copies text that was written straight to the window (alert boxes) into the log file.</summary>
    public static void FileOnly(IEnumerable<string> lines)
    {
        foreach (var line in lines)
        {
            WriteFile(line);
        }
    }

    public static void SetTitle(string title)
    {
        try
        {
            Console.Title = title;
        }
        catch (Exception)
        {
            // Some consoles do not allow a title.
        }
    }

    private static string Stamp(string message) =>
        $"[{Ist.Now.ToString("HH:mm:ss", CultureInfo.InvariantCulture)}] {message}";

    private static void WriteFile(string line)
    {
        if (_folder is null)
        {
            return;
        }

        lock (FileLock)
        {
            try
            {
                var today = Ist.Today;
                if (_writer is null || _writerDay != today)
                {
                    _writer?.Dispose();
                    var path = Path.Combine(_folder, $"tradealerts_{today.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)}.log");
                    _writer = new StreamWriter(path, append: true, new UTF8Encoding(false)) { AutoFlush = true };
                    _writerDay = today;
                }
                _writer.WriteLine(line);
            }
            catch (Exception)
            {
                // Logging must never stop the app.
            }
        }
    }
}

/// <summary>Counts shown in the window title.</summary>
public static class AppStatus
{
    private static int _alertsToday;
    private static int _openAlerts;

    public static int AlertsToday
    {
        get => Volatile.Read(ref _alertsToday);
        set => Volatile.Write(ref _alertsToday, value);
    }

    public static int OpenAlerts
    {
        get => Volatile.Read(ref _openAlerts);
        set => Volatile.Write(ref _openAlerts, value);
    }
}

/// <summary>Runs some code and returns everything it printed, while still printing it to the window.</summary>
public static class ConsoleCapture
{
    public static string Run(Action action)
    {
        var original = Console.Out;
        var buffer = new StringWriter(CultureInfo.InvariantCulture);
        Console.SetOut(TextWriter.Synchronized(new TeeWriter(original, buffer)));
        try
        {
            action();
        }
        finally
        {
            Console.SetOut(original);
        }
        return buffer.ToString();
    }

    private sealed class TeeWriter : TextWriter
    {
        private readonly TextWriter _first;
        private readonly TextWriter _second;

        public TeeWriter(TextWriter first, TextWriter second)
        {
            _first = first;
            _second = second;
        }

        public override Encoding Encoding => _first.Encoding;

        public override void Write(char value)
        {
            _first.Write(value);
            _second.Write(value);
        }

        public override void Write(string? value)
        {
            _first.Write(value);
            _second.Write(value);
        }

        public override void WriteLine(string? value)
        {
            _first.WriteLine(value);
            _second.WriteLine(value);
        }

        public override void WriteLine()
        {
            _first.WriteLine();
            _second.WriteLine();
        }

        public override void Flush()
        {
            _first.Flush();
            _second.Flush();
        }
    }
}
