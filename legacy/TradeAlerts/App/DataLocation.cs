using Microsoft.Data.Sqlite;
using TradeAlerts.Util;

namespace TradeAlerts.App;

/// <summary>
/// All data lives in one fixed folder, Documents\TradeAlerts, whichever way the app is started:
///   tradealerts.db     the database
///   reports\           daily summaries and R1 comparison results
///   backtests\         backtest trade lists (CSV)
///   logs\              the day's detailed log (connection status etc.)
///   appsettings.local.json   your Kite keys
/// </summary>
public static class DataLocation
{
    public static string Root { get; } = Path.Combine(DocumentsFolder(), "TradeAlerts");

    public static string Reports => Path.Combine(Root, "reports");

    public static string Logs => Path.Combine(Root, "logs");

    public static string DefaultDatabasePath => Path.Combine(Root, "tradealerts.db");

    public static string DatabasePath(string configured)
    {
        if (string.IsNullOrWhiteSpace(configured))
        {
            return DefaultDatabasePath;
        }
        return Path.IsPathRooted(configured) ? configured : Path.Combine(Root, configured);
    }

    /// <summary>Free space on the drive holding the data folder, in GB (null if unknown).</summary>
    public static double? FreeSpaceGb()
    {
        try
        {
            var root = Path.GetPathRoot(Path.GetFullPath(Root));
            if (string.IsNullOrEmpty(root))
            {
                return null;
            }
            return new DriveInfo(root).AvailableFreeSpace / 1073741824.0;
        }
        catch (Exception)
        {
            return null;
        }
    }

    /// <summary>The recorder adds a few hundred MB a day; a full disk stops recording ("disk I/O error").</summary>
    public static void WarnIfDiskLow(double minimumGb = 10)
    {
        var free = FreeSpaceGb();
        long dbBytes = 0;
        try
        {
            if (File.Exists(DefaultDatabasePath))
            {
                dbBytes = new FileInfo(DefaultDatabasePath).Length;
            }
        }
        catch (Exception)
        {
            // ignore
        }

        if (free is double gb)
        {
            AppLog.Info($"Disk: {gb:N1} GB free; database {dbBytes / 1073741824.0:N1} GB.");
            if (gb < minimumGb)
            {
                AppLog.Warn($"Only {gb:N1} GB free on the drive with {Root} (database {dbBytes / 1073741824.0:N1} GB). " +
                            "Free some space (empty the Recycle Bin, delete old Downloads\\TradeAlerts-v* folders): a full disk stops the recording.");
            }
        }
    }

    private static string DocumentsFolder()
    {
        var documents = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
        if (string.IsNullOrEmpty(documents))
        {
            documents = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        }
        return string.IsNullOrEmpty(documents) ? AppContext.BaseDirectory : documents;
    }

    /// <summary>
    /// Earlier versions kept the database next to the program (for example bin\Debug\net8.0\data). The first time
    /// this version starts, it copies the largest old database it can find, and the saved Kite keys, into the
    /// fixed folder. The old copy is left untouched.
    /// </summary>
    public static void MigrateOldData()
    {
        try
        {
            Directory.CreateDirectory(Root);
            var newDb = DefaultDatabasePath;
            if (File.Exists(newDb))
            {
                return;
            }

            var found = FindOldDatabases(newDb);
            if (found.Count == 0)
            {
                return;
            }

            var source = found.OrderByDescending(f => f.Length).First();
            Console.WriteLine($"Moving your existing data to {Root}");
            Console.WriteLine($"  from {source.FullName} ({source.Length / 1048576.0:N0} MB) - this can take a minute...");

            try
            {
                // Fold the write-ahead log into the main file so a single copy is complete.
                using var connection = new SqliteConnection($"Data Source={source.FullName}");
                connection.Open();
                using var command = connection.CreateCommand();
                command.CommandText = "PRAGMA wal_checkpoint(TRUNCATE);";
                command.ExecuteNonQuery();
            }
            catch (Exception)
            {
                // The extra files are copied below anyway.
            }
            SqliteConnection.ClearAllPools();

            File.Copy(source.FullName, newDb);
            foreach (var suffix in new[] { "-wal", "-shm" })
            {
                if (File.Exists(source.FullName + suffix))
                {
                    File.Copy(source.FullName + suffix, newDb + suffix, overwrite: true);
                }
            }

            var programFolder = source.Directory?.Parent;
            var newKeys = Path.Combine(Root, SetupWizard.LocalFileName);
            if (programFolder is not null && !File.Exists(newKeys))
            {
                var oldKeys = Path.Combine(programFolder.FullName, SetupWizard.LocalFileName);
                if (File.Exists(oldKeys))
                {
                    File.Copy(oldKeys, newKeys);
                    Console.WriteLine("  Kite keys copied as well.");
                }
            }

            Console.WriteLine("  Done. The old copy was left where it was; you can delete that folder later.");
        }
        catch (Exception ex)
        {
            Console.WriteLine($"Could not move the old data automatically: {ex.Message}");
        }
    }

    private static List<FileInfo> FindOldDatabases(string newDb)
    {
        var results = new Dictionary<string, FileInfo>(StringComparer.OrdinalIgnoreCase);
        var target = Path.GetFullPath(newDb);

        void Add(string path)
        {
            try
            {
                var file = new FileInfo(path);
                if (file.Exists && file.Length > 0 && !string.Equals(file.FullName, target, StringComparison.OrdinalIgnoreCase))
                {
                    results[file.FullName] = file;
                }
            }
            catch (Exception)
            {
                // Unreadable location; skip it.
            }
        }

        Add(Path.Combine(AppContext.BaseDirectory, "data", "tradealerts.db"));
        Add(Path.Combine(Directory.GetCurrentDirectory(), "data", "tradealerts.db"));

        var home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var roots = new[]
        {
            Path.Combine(home, "Downloads"),
            Environment.GetFolderPath(Environment.SpecialFolder.Desktop),
            Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments),
            Path.Combine(home, "source"),
            Path.Combine(home, "Projects")
        };
        var options = new EnumerationOptions { RecurseSubdirectories = true, MaxRecursionDepth = 8, IgnoreInaccessible = true };

        foreach (var root in roots.Where(r => !string.IsNullOrEmpty(r)).Distinct(StringComparer.OrdinalIgnoreCase))
        {
            if (!Directory.Exists(root))
            {
                continue;
            }
            try
            {
                foreach (var path in Directory.EnumerateFiles(root, "tradealerts.db", options))
                {
                    Add(path);
                }
            }
            catch (Exception)
            {
                // Skip folders that cannot be searched.
            }
        }

        return results.Values.ToList();
    }
}
