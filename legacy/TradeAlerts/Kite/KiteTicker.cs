using System.Net.WebSockets;
using System.Text;
using System.Text.Json;
using TradeAlerts.Core;

namespace TradeAlerts.Kite;

/// <summary>One Kite WebSocket connection with automatic reconnect and re-subscribe.</summary>
public sealed class KiteTickerConnection
{
    private readonly int _id;
    private readonly string _apiKey;
    private readonly string _accessToken;
    private readonly Action<Tick> _onTick;
    private readonly Action<string> _log;
    private readonly HashSet<uint> _tokens = new();
    private readonly object _gate = new();
    private readonly SemaphoreSlim _sendLock = new(1, 1);
    private ClientWebSocket? _ws;

    public KiteTickerConnection(int id, string apiKey, string accessToken, Action<Tick> onTick, Action<string> log)
    {
        _id = id;
        _apiKey = apiKey;
        _accessToken = accessToken;
        _onTick = onTick;
        _log = log;
    }

    public int Count
    {
        get
        {
            lock (_gate)
            {
                return _tokens.Count;
            }
        }
    }

    public bool IsConnected => _ws is { State: WebSocketState.Open };

    public DateTime LastMessageUtc { get; private set; } = DateTime.MinValue;

    public long Reconnects { get; private set; }

    public async Task AddAsync(IReadOnlyCollection<uint> tokens, CancellationToken ct)
    {
        uint[] added;
        lock (_gate)
        {
            added = tokens.Where(_tokens.Add).ToArray();
        }

        if (added.Length > 0 && IsConnected)
        {
            await SendSubscribeAsync(added, ct);
        }
    }

    public async Task RunAsync(CancellationToken ct)
    {
        int attempt = 0;
        while (!ct.IsCancellationRequested)
        {
            try
            {
                using var ws = new ClientWebSocket();
                ws.Options.KeepAliveInterval = TimeSpan.FromSeconds(20);
                var uri = new Uri($"wss://ws.kite.trade?api_key={Uri.EscapeDataString(_apiKey)}&access_token={Uri.EscapeDataString(_accessToken)}");
                await ws.ConnectAsync(uri, ct);

                _ws = ws;
                attempt = 0;
                LastMessageUtc = DateTime.UtcNow;
                _log($"[ws{_id}] connected");

                uint[] all;
                lock (_gate)
                {
                    all = _tokens.ToArray();
                }
                if (all.Length > 0)
                {
                    await SendSubscribeAsync(all, ct);
                }

                await ReceiveLoopAsync(ws, ct);
            }
            catch (OperationCanceledException) when (ct.IsCancellationRequested)
            {
                break;
            }
            catch (Exception ex)
            {
                _log($"[ws{_id}] connection problem: {ex.Message}");
            }
            finally
            {
                _ws = null;
            }

            if (ct.IsCancellationRequested)
            {
                break;
            }

            attempt++;
            Reconnects++;
            var delay = TimeSpan.FromSeconds(Math.Min(60, Math.Pow(2, Math.Min(attempt, 6))));
            _log($"[ws{_id}] reconnecting in {delay.TotalSeconds:0}s");
            try
            {
                await Task.Delay(delay, ct);
            }
            catch (OperationCanceledException)
            {
                break;
            }
        }
    }

    private async Task ReceiveLoopAsync(ClientWebSocket ws, CancellationToken ct)
    {
        using var loopCts = CancellationTokenSource.CreateLinkedTokenSource(ct);

        // Kite sends a heartbeat every second; silence for 15s means a dead connection.
        var watchdog = Task.Run(async () =>
        {
            try
            {
                while (!loopCts.IsCancellationRequested)
                {
                    await Task.Delay(5000, loopCts.Token);
                    if (DateTime.UtcNow - LastMessageUtc > TimeSpan.FromSeconds(15))
                    {
                        _log($"[ws{_id}] no data for 15s, dropping connection");
                        loopCts.Cancel();
                    }
                }
            }
            catch (OperationCanceledException)
            {
                // Loop ended.
            }
        });

        var buffer = new byte[1 << 16];
        using var message = new MemoryStream();
        try
        {
            while (ws.State == WebSocketState.Open)
            {
                message.SetLength(0);
                WebSocketReceiveResult result;
                do
                {
                    result = await ws.ReceiveAsync(new ArraySegment<byte>(buffer), loopCts.Token);
                    if (result.MessageType == WebSocketMessageType.Close)
                    {
                        _log($"[ws{_id}] closed by server: {result.CloseStatus} {result.CloseStatusDescription}");
                        return;
                    }
                    message.Write(buffer, 0, result.Count);
                }
                while (!result.EndOfMessage);

                LastMessageUtc = DateTime.UtcNow;
                int length = (int)message.Length;

                if (result.MessageType == WebSocketMessageType.Binary)
                {
                    var ticks = TickParser.Parse(message.GetBuffer().AsSpan(0, length), LastMessageUtc);
                    foreach (var tick in ticks)
                    {
                        _onTick(tick);
                    }
                }
                else
                {
                    var text = Encoding.UTF8.GetString(message.GetBuffer(), 0, length);
                    if (text.Contains("\"error\"", StringComparison.Ordinal))
                    {
                        _log($"[ws{_id}] server message: {text}");
                    }
                }
            }
        }
        finally
        {
            loopCts.Cancel();
            await watchdog;
        }
    }

    private async Task SendSubscribeAsync(uint[] tokens, CancellationToken ct)
    {
        foreach (var chunk in tokens.Chunk(500))
        {
            await SendJsonAsync(new { a = "subscribe", v = chunk }, ct);
            await SendJsonAsync(new { a = "mode", v = new object[] { "full", chunk } }, ct);
        }
    }

    private async Task SendJsonAsync(object payload, CancellationToken ct)
    {
        var ws = _ws;
        if (ws is null || ws.State != WebSocketState.Open)
        {
            return;
        }

        var bytes = JsonSerializer.SerializeToUtf8Bytes(payload);
        await _sendLock.WaitAsync(ct);
        try
        {
            await ws.SendAsync(new ArraySegment<byte>(bytes), WebSocketMessageType.Text, true, ct);
        }
        finally
        {
            _sendLock.Release();
        }
    }
}

/// <summary>
/// Spreads subscriptions over up to 3 connections (Kite allows 3,000 instruments each per API key).
/// </summary>
public sealed class KiteTickerPool
{
    public const int PerConnection = 2900;
    public const int MaxConnections = 3;

    private readonly string _apiKey;
    private readonly string _accessToken;
    private readonly Action<Tick> _onTick;
    private readonly Action<string> _log;
    private readonly List<KiteTickerConnection> _connections = new();
    private readonly List<Task> _runs = new();
    private readonly CancellationTokenSource _cts = new();

    public KiteTickerPool(string apiKey, string accessToken, Action<Tick> onTick, Action<string> log)
    {
        _apiKey = apiKey;
        _accessToken = accessToken;
        _onTick = onTick;
        _log = log;
    }

    public int ConnectionCount => _connections.Count;

    public int ConnectedCount => _connections.Count(c => c.IsConnected);

    public int SubscribedCount => _connections.Sum(c => c.Count);

    public long Reconnects => _connections.Sum(c => c.Reconnects);

    public DateTime LastMessageUtc =>
        _connections.Count == 0 ? DateTime.MinValue : _connections.Max(c => c.LastMessageUtc);

    /// <summary>Subscribes tokens in order; returns how many could not fit under Kite's limits.</summary>
    public async Task<int> SubscribeAsync(IReadOnlyList<uint> tokens, CancellationToken ct)
    {
        int index = 0;
        while (index < tokens.Count)
        {
            var connection = _connections.FirstOrDefault(c => c.Count < PerConnection);
            if (connection is null)
            {
                if (_connections.Count >= MaxConnections)
                {
                    int dropped = tokens.Count - index;
                    _log($"Kite subscription limit reached: {dropped} instruments not subscribed.");
                    return dropped;
                }

                connection = new KiteTickerConnection(_connections.Count + 1, _apiKey, _accessToken, _onTick, _log);
                _connections.Add(connection);
                _runs.Add(Task.Run(() => connection.RunAsync(_cts.Token)));
            }

            int room = PerConnection - connection.Count;
            var batch = tokens.Skip(index).Take(room).ToArray();
            await connection.AddAsync(batch, ct);
            index += batch.Length;
        }
        return 0;
    }

    public async Task StopAsync()
    {
        _cts.Cancel();
        try
        {
            await Task.WhenAll(_runs).WaitAsync(TimeSpan.FromSeconds(10));
        }
        catch (Exception)
        {
            // Shutting down; connection errors no longer matter.
        }
    }
}
