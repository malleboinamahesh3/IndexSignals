using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
using System.Text;
using TradeAlerts.Config;
using TradeAlerts.Data;
using TradeAlerts.Util;

namespace TradeAlerts.Kite;

/// <summary>
/// Daily Kite login. Kite access tokens expire around 6 AM IST the next day, so a token is reused for
/// the same "token day" and checked against user/profile.
///
/// The login is picked up automatically when the Kite app's Redirect URL is http://127.0.0.1:{LoginPort}/kite:
/// the app listens on that port, so after logging in to Zerodha nothing needs to be pasted.
/// Pasting the redirect address into the console still works as a fallback.
/// </summary>
public static class KiteLogin
{
    private const string TokenKey = "kite_access_token";
    private const string TokenDayKey = "kite_access_token_day";

    public static async Task<string> EnsureAccessTokenAsync(
        KiteSettings settings, KiteRestClient rest, Database db, bool forceNew, CancellationToken ct)
    {
        var tokenDay = CurrentTokenDay();

        if (!forceNew)
        {
            var saved = db.GetSetting(TokenKey);
            var savedDay = db.GetSetting(TokenDayKey);
            if (!string.IsNullOrEmpty(saved) && savedDay == tokenDay)
            {
                rest.SetAccessToken(saved);
                try
                {
                    var name = await rest.GetProfileNameAsync(ct);
                    Console.WriteLine($"Kite session OK for {name} (logged in earlier today).");
                    return saved;
                }
                catch (KiteApiException ex) when (ex.IsTokenError)
                {
                    Console.WriteLine("Saved Kite token was rejected; a fresh login is needed.");
                }
            }
        }

        var loginUrl = $"https://kite.zerodha.com/connect/login?v=3&api_key={Uri.EscapeDataString(settings.ApiKey)}";
        Console.WriteLine();
        AppLog.Show("=== Kite login needed ===");
        Console.WriteLine("Log in to Zerodha in the browser window that opens (or open this link):");
        Console.WriteLine($"  {loginUrl}");
        Console.WriteLine($"If your Kite app's Redirect URL is http://127.0.0.1:{settings.LoginPort}/kite, that's all - the app picks it up.");
        Console.WriteLine("Otherwise copy the address the browser lands on (it contains request_token=...) and paste it here.");
        TryOpenBrowser(loginUrl);

        var requestToken = await WaitForRequestTokenAsync(settings.LoginPort, ct);
        var session = await rest.GenerateSessionAsync(requestToken, settings.ApiSecret, ct);
        rest.SetAccessToken(session.AccessToken);
        db.SetSetting(TokenKey, session.AccessToken);
        db.SetSetting(TokenDayKey, tokenDay);
        Console.WriteLine($"Logged in as {session.UserName} ({session.UserId}). Token saved for today.");
        return session.AccessToken;
    }

    /// <summary>Waits for whichever comes first: the browser redirect on localhost, or a pasted address.</summary>
    private static async Task<string> WaitForRequestTokenAsync(int port, CancellationToken ct)
    {
        using var listenCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        Task<string?>? listenTask = port > 0 ? ListenForRedirectAsync(port, listenCts.Token) : null;
        bool consoleOpen = true;
        ConsoleInput.LoginInProgress = true;

        try
        {
            while (true)
            {
                ct.ThrowIfCancellationRequested();
                var waits = new List<Task>();
                Task<string?>? lineTask = null;
                if (listenTask is not null)
                {
                    waits.Add(listenTask);
                }
                if (consoleOpen)
                {
                    lineTask = ConsoleInput.NextLine();
                    waits.Add(lineTask);
                }
                if (waits.Count == 0)
                {
                    throw new InvalidOperationException(
                        "Cannot receive the Kite login: the login port is unavailable and there is no console input.");
                }

                var finished = await Task.WhenAny(waits).WaitAsync(ct);

                if (listenTask is not null && finished == listenTask)
                {
                    var fromBrowser = await listenTask;
                    if (fromBrowser is not null)
                    {
                        Console.WriteLine("Login received from the browser.");
                        return fromBrowser;
                    }
                    listenTask = null; // port busy or listener stopped: rely on pasting
                    continue;
                }

                if (lineTask is not null && finished == lineTask)
                {
                    var line = await lineTask;
                    if (line is null)
                    {
                        consoleOpen = false;
                        continue;
                    }
                    var pasted = ExtractRequestToken(line.Trim());
                    if (pasted is not null)
                    {
                        return pasted;
                    }
                    if (line.Trim().Length > 0)
                    {
                        Console.WriteLine("Could not find a request_token in that text. Try again, or just finish the login in the browser.");
                    }
                }
            }
        }
        finally
        {
            listenCts.Cancel();
            ConsoleInput.LoginInProgress = false;
        }
    }

    /// <summary>
    /// Minimal HTTP listener on 127.0.0.1 (no admin rights needed). Returns the request_token from Kite's
    /// redirect, or null if the port cannot be opened.
    /// </summary>
    private static async Task<string?> ListenForRedirectAsync(int port, CancellationToken ct)
    {
        TcpListener listener;
        try
        {
            listener = new TcpListener(IPAddress.Loopback, port);
            listener.Start();
        }
        catch (SocketException ex)
        {
            Console.WriteLine($"(Login port {port} is not available: {ex.Message}. Paste the address instead.)");
            return null;
        }

        try
        {
            while (!ct.IsCancellationRequested)
            {
                using var client = await listener.AcceptTcpClientAsync(ct);
                using var stream = client.GetStream();
                var buffer = new byte[8192];
                int read = await stream.ReadAsync(buffer, ct);
                var request = Encoding.ASCII.GetString(buffer, 0, read);
                var firstLine = request.Split("\r\n")[0];
                var token = ExtractRequestToken(firstLine);

                var html = token is not null
                    ? "<html><body style='font-family:sans-serif'><h2>TradeAlerts: Kite login received.</h2><p>You can close this tab.</p></body></html>"
                    : "<html><body style='font-family:sans-serif'><h2>TradeAlerts is waiting for the Kite login.</h2></body></html>";
                var response = "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n" +
                               $"Content-Length: {Encoding.UTF8.GetByteCount(html)}\r\nConnection: close\r\n\r\n{html}";
                await stream.WriteAsync(Encoding.UTF8.GetBytes(response), ct);

                if (token is not null)
                {
                    return token;
                }
            }
        }
        catch (OperationCanceledException)
        {
            // Login arrived another way or the app is stopping.
        }
        catch (Exception ex)
        {
            Console.WriteLine($"(Login listener stopped: {ex.Message}. Paste the address instead.)");
        }
        finally
        {
            listener.Stop();
        }
        return null;
    }

    /// <summary>Tokens issued before 6 AM belong to the previous day's session.</summary>
    private static string CurrentTokenDay() =>
        Ist.DateKey(DateOnly.FromDateTime(Ist.Now.AddHours(-6)));

    public static string? ExtractRequestToken(string input)
    {
        if (string.IsNullOrWhiteSpace(input))
        {
            return null;
        }

        const string marker = "request_token=";
        int idx = input.IndexOf(marker, StringComparison.OrdinalIgnoreCase);
        if (idx < 0)
        {
            // Treat the whole input as the token if it looks like one.
            return input.All(char.IsLetterOrDigit) ? input : null;
        }

        var rest = input[(idx + marker.Length)..];
        int end = rest.IndexOfAny(new[] { '&', '#', ' ' });
        var token = end >= 0 ? rest[..end] : rest;
        return token.Length > 0 ? Uri.UnescapeDataString(token) : null;
    }

    private static void TryOpenBrowser(string url)
    {
        try
        {
            Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
        }
        catch (Exception)
        {
            // Opening the browser is a convenience; the link is printed above.
        }
    }
}
