using System.Text.Json;
using System.Text.Json.Nodes;
using TradeAlerts.Config;

namespace TradeAlerts.App;

/// <summary>First-run setup: asks for the Kite API key and secret and saves them to appsettings.local.json.</summary>
public static class SetupWizard
{
    public const string LocalFileName = "appsettings.local.json";

    public static bool HasKeys(AppSettings settings) =>
        !string.IsNullOrWhiteSpace(settings.Kite.ApiKey) && !string.IsNullOrWhiteSpace(settings.Kite.ApiSecret);

    /// <summary>Asks for missing keys. Returns false if they could not be collected.</summary>
    public static bool EnsureKeys(AppSettings settings)
    {
        if (HasKeys(settings))
        {
            return true;
        }

        Console.WriteLine();
        Console.WriteLine("=== First-time setup ===");
        Console.WriteLine("You need a Kite Connect app (https://developers.kite.trade -> My apps).");
        Console.WriteLine($"In that app, set the Redirect URL to:  http://127.0.0.1:{settings.Kite.LoginPort}/kite");
        Console.WriteLine("(Then each morning you only log in to Zerodha in the browser; nothing to copy or paste.)");
        Console.WriteLine();

        var key = Ask("Kite API key");
        var secret = Ask("Kite API secret");
        if (string.IsNullOrWhiteSpace(key) || string.IsNullOrWhiteSpace(secret))
        {
            Console.WriteLine("Key and secret are both needed. Start the app again when you have them.");
            return false;
        }

        settings.Kite.ApiKey = key;
        settings.Kite.ApiSecret = secret;

        var path = Path.Combine(DataLocation.Root, LocalFileName);
        try
        {
            Directory.CreateDirectory(DataLocation.Root);
            Save(path, key, secret);
            Console.WriteLine($"Saved to {path}. Keep this file private.");
        }
        catch (Exception ex)
        {
            Console.WriteLine($"Could not save the keys ({ex.Message}); they are used for this run only.");
        }
        return true;
    }

    private static string Ask(string label)
    {
        Console.Write($"{label}: ");
        return Console.ReadLine()?.Trim() ?? "";
    }

    /// <summary>Writes or updates the Kite section, keeping anything else already in the file.</summary>
    private static void Save(string path, string key, string secret)
    {
        JsonObject root;
        if (File.Exists(path))
        {
            root = JsonNode.Parse(File.ReadAllText(path)) as JsonObject ?? new JsonObject();
        }
        else
        {
            root = new JsonObject();
        }

        var kite = root["Kite"] as JsonObject ?? new JsonObject();
        kite["ApiKey"] = key;
        kite["ApiSecret"] = secret;
        root["Kite"] = kite;

        File.WriteAllText(path, root.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
    }
}
