using System.Globalization;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using TradeAlerts.Core;

namespace TradeAlerts.Kite;

public sealed class KiteApiException : Exception
{
    public HttpStatusCode StatusCode { get; }
    public string ErrorType { get; }

    public KiteApiException(HttpStatusCode statusCode, string errorType, string message)
        : base($"Kite API {(int)statusCode} {errorType}: {message}")
    {
        StatusCode = statusCode;
        ErrorType = errorType;
    }

    public bool IsTokenError => ErrorType == "TokenException" || StatusCode == HttpStatusCode.Forbidden;

    public static KiteApiException From(HttpStatusCode status, string body)
    {
        string errorType = "Unknown";
        string message = body.Length > 300 ? body[..300] : body;
        try
        {
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.TryGetProperty("error_type", out var et) && et.ValueKind == JsonValueKind.String)
            {
                errorType = et.GetString() ?? errorType;
            }
            if (doc.RootElement.TryGetProperty("message", out var m) && m.ValueKind == JsonValueKind.String)
            {
                message = m.GetString() ?? message;
            }
        }
        catch (JsonException)
        {
            // Body was not JSON; keep the raw text.
        }
        return new KiteApiException(status, errorType, message);
    }
}

public sealed record KiteSession(string AccessToken, string UserId, string UserName);

/// <summary>Minimal Kite Connect v3 REST client (session, instruments, LTP, profile).</summary>
public sealed class KiteRestClient : IDisposable
{
    private readonly HttpClient _http;
    private readonly string _apiKey;

    public KiteRestClient(string apiKey)
    {
        _apiKey = apiKey;
        var handler = new HttpClientHandler
        {
            AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate
        };
        _http = new HttpClient(handler)
        {
            BaseAddress = new Uri("https://api.kite.trade/"),
            Timeout = TimeSpan.FromSeconds(120)
        };
        _http.DefaultRequestHeaders.Add("X-Kite-Version", "3");
    }

    public void SetAccessToken(string accessToken)
    {
        _http.DefaultRequestHeaders.Remove("Authorization");
        _http.DefaultRequestHeaders.TryAddWithoutValidation("Authorization", $"token {_apiKey}:{accessToken}");
    }

    public async Task<KiteSession> GenerateSessionAsync(string requestToken, string apiSecret, CancellationToken ct)
    {
        var checksumBytes = SHA256.HashData(Encoding.UTF8.GetBytes(_apiKey + requestToken + apiSecret));
        var checksum = Convert.ToHexString(checksumBytes).ToLowerInvariant();

        using var content = new FormUrlEncodedContent(new Dictionary<string, string>
        {
            ["api_key"] = _apiKey,
            ["request_token"] = requestToken,
            ["checksum"] = checksum
        });

        using var response = await _http.PostAsync("session/token", content, ct);
        var body = await response.Content.ReadAsStringAsync(ct);
        if (!response.IsSuccessStatusCode)
        {
            throw KiteApiException.From(response.StatusCode, body);
        }

        using var doc = JsonDocument.Parse(body);
        var data = doc.RootElement.GetProperty("data");
        return new KiteSession(
            data.GetProperty("access_token").GetString() ?? throw new InvalidOperationException("No access_token in response."),
            ReadString(data, "user_id"),
            ReadString(data, "user_name"));
    }

    /// <summary>Calls user/profile; throws KiteApiException if the token is invalid.</summary>
    public async Task<string> GetProfileNameAsync(CancellationToken ct)
    {
        var body = await GetStringAsync("user/profile", ct);
        using var doc = JsonDocument.Parse(body);
        var data = doc.RootElement.GetProperty("data");
        return ReadString(data, "user_name");
    }

    /// <summary>Instrument dump CSV for one exchange (NSE, BSE, NFO, BFO ...).</summary>
    public Task<string> GetInstrumentsCsvAsync(string exchange, CancellationToken ct) =>
        GetStringAsync($"instruments/{exchange}", ct);

    /// <summary>Last traded price for keys like "NSE:SBIN", "NSE:NIFTY 50", "BSE:SENSEX".</summary>
    public async Task<Dictionary<string, double>> GetLtpAsync(IReadOnlyList<string> keys, CancellationToken ct)
    {
        var result = new Dictionary<string, double>(StringComparer.Ordinal);
        foreach (var chunk in keys.Chunk(200))
        {
            var query = string.Join("&", chunk.Select(k => "i=" + Uri.EscapeDataString(k)));
            var body = await GetStringAsync("quote/ltp?" + query, ct);
            using var doc = JsonDocument.Parse(body);
            if (doc.RootElement.TryGetProperty("data", out var data) && data.ValueKind == JsonValueKind.Object)
            {
                foreach (var item in data.EnumerateObject())
                {
                    if (item.Value.TryGetProperty("last_price", out var lp) && lp.TryGetDouble(out var price))
                    {
                        result[item.Name] = price;
                    }
                }
            }
            // Quote APIs are rate-limited to about 1 request per second.
            await Task.Delay(1100, ct);
        }
        return result;
    }

    /// <summary>
    /// Historical candles. interval: "minute", "5minute", "day" ... Kite limits each call's range
    /// (60 days for minute data). Kite allows about 3 historical requests per second.
    /// </summary>
    public async Task<List<Candle>> GetHistoricalAsync(uint token, string interval, DateTime fromIst, DateTime toIst, CancellationToken ct)
    {
        var from = Uri.EscapeDataString(fromIst.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture));
        var to = Uri.EscapeDataString(toIst.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture));
        var body = await GetStringAsync($"instruments/historical/{token}/{interval}?from={from}&to={to}&oi=1", ct);

        var candles = new List<Candle>();
        using var doc = JsonDocument.Parse(body);
        if (!doc.RootElement.TryGetProperty("data", out var data) ||
            !data.TryGetProperty("candles", out var rows) ||
            rows.ValueKind != JsonValueKind.Array)
        {
            return candles;
        }

        foreach (var row in rows.EnumerateArray())
        {
            if (row.ValueKind != JsonValueKind.Array || row.GetArrayLength() < 6)
            {
                continue;
            }

            // Timestamp looks like "2026-11-06T09:15:00+0530"; the first 19 characters are IST local time.
            var stamp = row[0].GetString();
            if (stamp is null || stamp.Length < 19 ||
                !DateTime.TryParseExact(stamp[..19], "yyyy-MM-ddTHH:mm:ss", CultureInfo.InvariantCulture, DateTimeStyles.None, out var time))
            {
                continue;
            }

            long oi = row.GetArrayLength() > 6 && row[6].TryGetInt64(out var o) ? o : 0;
            candles.Add(new Candle(
                time,
                row[1].GetDouble(),
                row[2].GetDouble(),
                row[3].GetDouble(),
                row[4].GetDouble(),
                row[5].TryGetInt64(out var v) ? v : (long)row[5].GetDouble(),
                oi));
        }
        return candles;
    }

    private async Task<string> GetStringAsync(string path, CancellationToken ct)
    {
        using var response = await _http.GetAsync(path, ct);
        var body = await response.Content.ReadAsStringAsync(ct);
        if (!response.IsSuccessStatusCode)
        {
            throw KiteApiException.From(response.StatusCode, body);
        }
        return body;
    }

    private static string ReadString(JsonElement element, string name) =>
        element.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() ?? "" : "";

    public void Dispose() => _http.Dispose();
}
