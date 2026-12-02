using System.Collections.Concurrent;
using System.Globalization;
using TradeAlerts.Config;
using TradeAlerts.Core;
using TradeAlerts.Data;
using TradeAlerts.Kite;
using TradeAlerts.Util;

namespace TradeAlerts.Recorder;

/// <summary>Receives the recorder's data stream (used by the live alert engine).</summary>
public interface IRecorderListener
{
    /// <summary>Called on WebSocket threads for every tick.</summary>
    void OnTick(Tick tick);

    /// <summary>Called on the main loop with bars of minutes that have just closed.</summary>
    void OnBars(IReadOnlyList<MinuteBar> bars);

    /// <summary>Called on the main loop about once a second.</summary>
    void OnSecond(DateTime nowIst);

    /// <summary>Called when prices were missing for a while (PC asleep, app paused, or no data from Kite).</summary>
    void OnGap(DateTime fromIst, DateTime toIst);

    /// <summary>Called once when recording stops.</summary>
    void OnStop(DateTime nowIst);
}

/// <summary>
/// Records the session: subscribes to NIFTY, SENSEX, India VIX, the NIFTY future, all F&O stock underlyings and
/// option strikes around each spot, and saves 1-minute bars to SQLite. Routine status goes to the log file and
/// the window title; the window only shows what matters (start, problems, end).
/// </summary>
public sealed class RecorderService
{
    private readonly AppSettings _settings;
    private readonly Database _db;
    private readonly KiteRestClient _rest;
    private readonly string _accessToken;
    private readonly UniversePlan _plan;
    private readonly IRecorderListener? _listener;

    private readonly ConcurrentDictionary<uint, double> _lastPrice = new();
    private readonly HashSet<uint> _subscribed = new();
    private long _ticks;
    private long _barsWritten;
    private long _ticksAtLastStatus;
    private DateTime? _stallSinceUtc;
    private DateTime _ignoreStallUntilUtc;

    public RecorderService(AppSettings settings, Database db, KiteRestClient rest, string accessToken, UniversePlan plan,
        IRecorderListener? listener = null)
    {
        _settings = settings;
        _db = db;
        _rest = rest;
        _accessToken = accessToken;
        _plan = plan;
        _listener = listener;
    }

    public async Task RunAsync(bool ignoreSessionEnd, CancellationToken ct)
    {
        var today = Ist.Today;
        var aggregator = new MinuteBarAggregator();
        var pool = new KiteTickerPool(
            _settings.Kite.ApiKey,
            _accessToken,
            tick =>
            {
                Interlocked.Increment(ref _ticks);
                _lastPrice[tick.Token] = tick.LastPrice;
                aggregator.OnTick(tick);
                _listener?.OnTick(tick);
            },
            PoolLog);

        long runId = _db.StartRun(today);
        AppLog.Info($"Database: {_db.FilePath}");

        var spots = await GetInitialSpotsAsync(ct);
        AppLog.Show($"Prices loaded for {spots.Count} underlyings (NIFTY {Format(spots, "NIFTY")}, SENSEX {Format(spots, "SENSEX")}). Connecting to live data...");
        await SubscribeAroundSpotsAsync(pool, spots, ct);

        var sessionEnd = _settings.Recorder.SessionEndTime;
        var startUtc = DateTime.UtcNow;
        var nextFlush = startUtc.AddSeconds(1);
        var nextStatus = startUtc.AddSeconds(30);
        var nextTitle = startUtc;
        var recenterEvery = TimeSpan.FromMinutes(Math.Max(1, _settings.Recorder.RecenterMinutes));
        var nextRecenter = startUtc + recenterEvery;
        var lastLoopUtc = startUtc;
        _ignoreStallUntilUtc = startUtc.AddSeconds(60);
        bool announcedLive = false;

        try
        {
            while (!ct.IsCancellationRequested)
            {
                try
                {
                    await Task.Delay(1000, ct);
                }
                catch (OperationCanceledException)
                {
                    break;
                }

                var nowUtc = DateTime.UtcNow;

                // A loop that should run every second but did not run for a minute means the PC slept or the app was paused.
                var loopGap = nowUtc - lastLoopUtc;
                lastLoopUtc = nowUtc;
                if (loopGap > TimeSpan.FromSeconds(60))
                {
                    var from = Ist.FromUtc(nowUtc - loopGap);
                    var to = Ist.FromUtc(nowUtc);
                    AppLog.Warn($"The app was paused from {from:HH:mm} to {to:HH:mm} ({loopGap.TotalMinutes:0} min) - laptop asleep or lid closed? " +
                                "Prices for that time are missing. Reconnecting...");
                    SafeListener(() => _listener?.OnGap(from, to));
                    _stallSinceUtc = null;
                    _ignoreStallUntilUtc = nowUtc.AddSeconds(60);
                }

                if (!ignoreSessionEnd && Ist.Now.TimeOfDay >= sessionEnd)
                {
                    AppLog.Show("Market session over - recording stopped.");
                    break;
                }

                if (!announcedLive && pool.ConnectedCount > 0 && nowUtc - pool.LastMessageUtc < TimeSpan.FromSeconds(5))
                {
                    announcedLive = true;
                    AppLog.Show($"Live data is flowing for {pool.SubscribedCount:N0} instruments. " +
                                "Status is shown in the window title; connection details go to the log file only.");
                }

                if (nowUtc >= nextFlush)
                {
                    Flush(aggregator, flushAll: false);
                    nextFlush = nowUtc.AddSeconds(1);
                }

                SafeListener(() => _listener?.OnSecond(Ist.Now));
                CheckDataStall(pool, nowUtc);

                if (nowUtc >= nextStatus)
                {
                    LogStatus(pool);
                    nextStatus = nowUtc.AddSeconds(30);
                }

                if (nowUtc >= nextTitle)
                {
                    UpdateTitle(pool, nowUtc);
                    nextTitle = nowUtc.AddSeconds(3);
                }

                if (nowUtc >= nextRecenter)
                {
                    await SubscribeAroundSpotsAsync(pool, CurrentSpots(spots), ct);
                    nextRecenter = nowUtc + recenterEvery;
                }
            }
        }
        finally
        {
            AppLog.Info("Stopping: saving the last bars...");
            await pool.StopAsync();
            Flush(aggregator, flushAll: true);
            SafeListener(() => _listener?.OnStop(Ist.Now));
            _db.EndRun(runId, _subscribed.Count, Interlocked.Read(ref _barsWritten), pool.Reconnects);
            AppLog.Show($"Recording saved: {Interlocked.Read(ref _barsWritten):N0} one-minute bars for {_subscribed.Count:N0} instruments today.");
            AppLog.SetTitle("TradeAlerts | session over");
        }
    }

    /// <summary>Warns when no data has arrived for a minute during market hours, and reports it when data returns.</summary>
    private void CheckDataStall(KiteTickerPool pool, DateTime nowUtc)
    {
        var time = Ist.Now.TimeOfDay;
        if (time < new TimeSpan(9, 15, 0) || time >= new TimeSpan(15, 30, 0) || nowUtc < _ignoreStallUntilUtc)
        {
            return;
        }

        var last = pool.LastMessageUtc;
        if (last == DateTime.MinValue)
        {
            return;
        }

        var age = nowUtc - last;
        if (_stallSinceUtc is null && age > TimeSpan.FromSeconds(60))
        {
            _stallSinceUtc = last;
            AppLog.Warn("No market data for 1 minute - check the internet connection. Reconnecting automatically...");
        }
        else if (_stallSinceUtc is DateTime since && age < TimeSpan.FromSeconds(5))
        {
            var missing = nowUtc - since;
            AppLog.Show($"Market data is back (it was missing for {missing.TotalMinutes:0} min).");
            if (missing > TimeSpan.FromMinutes(2))
            {
                var from = Ist.FromUtc(since);
                var to = Ist.FromUtc(nowUtc);
                SafeListener(() => _listener?.OnGap(from, to));
            }
            _stallSinceUtc = null;
        }
    }

    private async Task<Dictionary<string, double>> GetInitialSpotsAsync(CancellationToken ct)
    {
        var keyToName = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["NSE:NIFTY 50"] = "NIFTY",
            ["BSE:SENSEX"] = "SENSEX"
        };
        foreach (var name in _plan.StockUnderlyings.Keys)
        {
            keyToName["NSE:" + name] = name;
        }

        var ltp = await _rest.GetLtpAsync(keyToName.Keys.ToList(), ct);
        var spots = new Dictionary<string, double>(StringComparer.Ordinal);
        foreach (var (key, price) in ltp)
        {
            if (keyToName.TryGetValue(key, out var name) && price > 0)
            {
                spots[name] = price;
            }
        }
        return spots;
    }

    /// <summary>Latest streamed price per underlying, falling back to the previous value.</summary>
    private Dictionary<string, double> CurrentSpots(Dictionary<string, double> previous)
    {
        foreach (var name in _plan.OptionsByName.Keys)
        {
            var token = _plan.SpotToken(name);
            if (token is { } t && _lastPrice.TryGetValue(t, out var price) && price > 0)
            {
                previous[name] = price;
            }
        }
        return previous;
    }

    private async Task SubscribeAroundSpotsAsync(KiteTickerPool pool, Dictionary<string, double> spots, CancellationToken ct)
    {
        // Underlyings first, so that if Kite's limit is hit it is option strikes that miss out.
        var wanted = new List<(Instrument Instrument, SubscriptionRole Role)>
        {
            (_plan.NiftyIndex, SubscriptionRole.Index),
            (_plan.SensexIndex, SubscriptionRole.Index)
        };
        if (_plan.Vix is not null)
        {
            wanted.Add((_plan.Vix, SubscriptionRole.Index));
        }
        if (_plan.NiftyFuture is not null)
        {
            wanted.Add((_plan.NiftyFuture, SubscriptionRole.IndexFuture));
        }
        foreach (var equity in _plan.StockUnderlyings.Values)
        {
            wanted.Add((equity, SubscriptionRole.StockUnderlying));
        }

        foreach (var (name, contracts) in _plan.OptionsByName)
        {
            if (!spots.TryGetValue(name, out var spot) || spot <= 0)
            {
                continue;
            }

            bool isIndex = UniversePlan.IsIndexName(name);
            int eachSide = isIndex ? _settings.Recorder.IndexStrikesEachSide : _settings.Recorder.StockStrikesEachSide;
            var role = isIndex ? SubscriptionRole.IndexOption : SubscriptionRole.StockOption;
            foreach (var contract in UniverseBuilder.SelectAroundSpot(contracts, spot, eachSide))
            {
                wanted.Add((contract, role));
            }
        }

        var fresh = wanted.Where(w => !_subscribed.Contains(w.Instrument.InstrumentToken))
            .GroupBy(w => w.Instrument.InstrumentToken)
            .Select(g => g.First())
            .ToList();
        if (fresh.Count == 0)
        {
            return;
        }

        var tokens = fresh.Select(f => f.Instrument.InstrumentToken).ToList();
        int dropped = await pool.SubscribeAsync(tokens, ct);
        var accepted = fresh.Take(fresh.Count - dropped).ToList();
        foreach (var item in accepted)
        {
            _subscribed.Add(item.Instrument.InstrumentToken);
        }
        _db.SaveSubscriptions(Ist.Today, accepted.Select(a => (a.Instrument.InstrumentToken, a.Role)));

        var byRole = accepted.GroupBy(a => a.Role).Select(g => $"{g.Key} {g.Count()}");
        AppLog.Info($"Subscribed +{accepted.Count:N0} ({string.Join(", ", byRole)}); total {_subscribed.Count:N0} on {pool.ConnectionCount} connection(s).");
    }

    private void Flush(MinuteBarAggregator aggregator, bool flushAll)
    {
        var bars = aggregator.Drain(Ist.MinuteOf(DateTime.UtcNow), flushAll);
        if (bars.Count == 0)
        {
            return;
        }

        try
        {
            int written = _db.InsertBars(bars);
            Interlocked.Add(ref _barsWritten, written);
        }
        catch (Exception ex)
        {
            AppLog.Warn($"Could not save {bars.Count} bars: {ex.Message}");
        }

        SafeListener(() => _listener?.OnBars(bars));
    }

    /// <summary>A bug in the alert engine must never stop the recording.</summary>
    private static void SafeListener(Action action)
    {
        try
        {
            action();
        }
        catch (Exception ex)
        {
            AppLog.Warn($"Alert engine error: {ex.Message}");
        }
    }

    private void LogStatus(KiteTickerPool pool)
    {
        long ticks = Interlocked.Read(ref _ticks);
        long perMinute = (ticks - _ticksAtLastStatus) * 2; // status runs every 30 seconds
        _ticksAtLastStatus = ticks;

        var lastMessage = pool.LastMessageUtc;
        string age = lastMessage == DateTime.MinValue
            ? "never"
            : $"{(DateTime.UtcNow - lastMessage).TotalSeconds:0.0}s ago";

        AppLog.Info($"ws {pool.ConnectedCount}/{pool.ConnectionCount} up | subscribed {pool.SubscribedCount:N0} | " +
                    $"ticks/min {perMinute:N0} | instruments with ticks {_lastPrice.Count:N0} | " +
                    $"bars saved {Interlocked.Read(ref _barsWritten):N0} | last data {age} | reconnects {pool.Reconnects}");
    }

    private static void UpdateTitle(KiteTickerPool pool, DateTime nowUtc)
    {
        var last = pool.LastMessageUtc;
        double ageSeconds = last == DateTime.MinValue ? double.MaxValue : (nowUtc - last).TotalSeconds;
        bool live = pool.ConnectionCount > 0 && pool.ConnectedCount == pool.ConnectionCount && ageSeconds < 10;
        string age = ageSeconds == double.MaxValue ? "-" : $"{ageSeconds:0}s ago";

        AppLog.SetTitle($"TradeAlerts | {(live ? "LIVE" : "RECONNECTING")} {Ist.Now.ToString("HH:mm:ss", CultureInfo.InvariantCulture)} | " +
                        $"last data {age} | alerts today {AppStatus.AlertsToday} | open {AppStatus.OpenAlerts} | " +
                        $"instruments {pool.SubscribedCount:N0}");
    }

    /// <summary>Connection messages go to the log file; only real problems are shown in the window.</summary>
    private static void PoolLog(string message)
    {
        if (message.Contains("limit", StringComparison.OrdinalIgnoreCase) ||
            message.Contains("server message", StringComparison.OrdinalIgnoreCase))
        {
            AppLog.Warn(message);
        }
        else
        {
            AppLog.Info(message);
        }
    }

    private static string Format(Dictionary<string, double> spots, string name) =>
        spots.TryGetValue(name, out var v) ? v.ToString("N2", CultureInfo.InvariantCulture) : "n/a";
}
