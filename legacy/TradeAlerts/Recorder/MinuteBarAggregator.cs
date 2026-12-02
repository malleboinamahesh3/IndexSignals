using System.Collections.Concurrent;
using TradeAlerts.Core;
using TradeAlerts.Util;

namespace TradeAlerts.Recorder;

/// <summary>
/// Builds 1-minute bars per instrument from ticks. Thread-safe: ticks arrive from several WebSocket threads.
/// Bars are bucketed by the time the tick was received (IST), which is monotonic per connection.
/// </summary>
public sealed class MinuteBarAggregator
{
    private sealed class Builder
    {
        public bool HasData;
        public DateTime Minute;
        public double Open, High, Low, Close, Bid, Ask;
        public long Volume, OpenInterest, BidQty, AskQty;
        public int Ticks;

        public void Start(DateTime minute, in Tick t)
        {
            HasData = true;
            Minute = minute;
            Open = High = Low = Close = t.LastPrice;
            Ticks = 0;
            Apply(t);
        }

        public void Apply(in Tick t)
        {
            double p = t.LastPrice;
            if (p > High) High = p;
            if (p < Low) Low = p;
            Close = p;
            if (t.Volume > 0) Volume = t.Volume;
            if (t.OpenInterest > 0) OpenInterest = t.OpenInterest;
            if (t.BestBid > 0 || t.BidQty > 0)
            {
                Bid = t.BestBid;
                BidQty = t.BidQty;
            }
            if (t.BestAsk > 0 || t.AskQty > 0)
            {
                Ask = t.BestAsk;
                AskQty = t.AskQty;
            }
            Ticks++;
        }

        public MinuteBar ToBar(uint token) =>
            new(token, Minute, Open, High, Low, Close, Volume, OpenInterest, Bid, Ask, BidQty, AskQty, Ticks);
    }

    private readonly ConcurrentDictionary<uint, Builder> _builders = new();
    private readonly ConcurrentQueue<MinuteBar> _completed = new();

    public void OnTick(in Tick tick)
    {
        if (tick.LastPrice <= 0)
        {
            return;
        }

        var minute = Ist.MinuteOf(tick.ReceivedUtc);
        var builder = _builders.GetOrAdd(tick.Token, static _ => new Builder());
        lock (builder)
        {
            if (!builder.HasData)
            {
                builder.Start(minute, tick);
            }
            else if (minute == builder.Minute)
            {
                builder.Apply(tick);
            }
            else if (minute > builder.Minute)
            {
                _completed.Enqueue(builder.ToBar(tick.Token));
                builder.Start(minute, tick);
            }
            // A tick older than the open bar is ignored.
        }
    }

    /// <summary>
    /// Returns finished bars. Bars for minutes before <paramref name="currentMinuteIst"/> are closed even if
    /// no newer tick arrived (illiquid contracts). With flushAll, the open bars are closed too.
    /// </summary>
    public List<MinuteBar> Drain(DateTime currentMinuteIst, bool flushAll)
    {
        foreach (var pair in _builders)
        {
            var builder = pair.Value;
            lock (builder)
            {
                if (builder.HasData && (flushAll || builder.Minute < currentMinuteIst))
                {
                    _completed.Enqueue(builder.ToBar(pair.Key));
                    builder.HasData = false;
                }
            }
        }

        var bars = new List<MinuteBar>();
        while (_completed.TryDequeue(out var bar))
        {
            bars.Add(bar);
        }
        return bars;
    }
}
