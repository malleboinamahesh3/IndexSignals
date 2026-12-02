using System.Buffers.Binary;
using TradeAlerts.Core;

namespace TradeAlerts.Kite;

/// <summary>
/// Parses Kite WebSocket binary frames.
/// Frame: [int16 packet count] then per packet [int16 length][packet bytes]. All big-endian.
/// Packet sizes: 8 = LTP, 28/32 = index quote/full, 44 = quote, 184 = full (with 5-level depth).
/// A 1-byte frame is a heartbeat.
/// </summary>
public static class TickParser
{
    public static List<Tick> Parse(ReadOnlySpan<byte> frame, DateTime receivedUtc)
    {
        var ticks = new List<Tick>();
        if (frame.Length < 4)
        {
            return ticks; // heartbeat or empty
        }

        int count = BinaryPrimitives.ReadUInt16BigEndian(frame);
        int offset = 2;
        for (int i = 0; i < count; i++)
        {
            if (offset + 2 > frame.Length)
            {
                break;
            }

            int length = BinaryPrimitives.ReadUInt16BigEndian(frame.Slice(offset));
            offset += 2;
            if (length <= 0 || offset + length > frame.Length)
            {
                break;
            }

            var tick = ParsePacket(frame.Slice(offset, length), receivedUtc);
            offset += length;
            if (tick is { } t)
            {
                ticks.Add(t);
            }
        }

        return ticks;
    }

    private static Tick? ParsePacket(ReadOnlySpan<byte> p, DateTime receivedUtc)
    {
        if (p.Length < 8)
        {
            return null;
        }

        uint token = U32(p, 0);
        double divisor = Divisor(token);
        double ltp = I32(p, 4) / divisor;

        if (p.Length == 8)
        {
            return new Tick(token, ltp, 0, 0, 0, 0, 0, 0, null, receivedUtc);
        }

        if (p.Length == 28 || p.Length == 32)
        {
            // Index packet: token, ltp, high, low, open, close, change [, exchange timestamp]
            DateTime? ts = p.Length == 32 ? FromEpoch(I32(p, 28)) : null;
            return new Tick(token, ltp, 0, 0, 0, 0, 0, 0, ts, receivedUtc);
        }

        if (p.Length < 44)
        {
            return null;
        }

        // Quote packet: token, ltp, last qty, avg price, volume, buy qty, sell qty, open, high, low, close
        long volume = U32(p, 16);
        if (p.Length < 184)
        {
            return new Tick(token, ltp, volume, 0, 0, 0, 0, 0, null, receivedUtc);
        }

        // Full packet adds: last trade time (44), OI (48), OI day high (52), OI day low (56),
        // exchange timestamp (60), then depth from 64: 5 bids then 5 asks, 12 bytes each
        // (int32 qty, int32 price, int16 orders, 2 bytes padding).
        long oi = U32(p, 48);
        DateTime? exchangeTime = FromEpoch(I32(p, 60));
        long bidQty = I32(p, 64);
        double bid = I32(p, 68) / divisor;
        long askQty = I32(p, 124);
        double ask = I32(p, 128) / divisor;

        return new Tick(token, ltp, volume, oi, bid, ask, bidQty, askQty, exchangeTime, receivedUtc);
    }

    /// <summary>The low byte of a token is the segment. Currency segments use different price scales.</summary>
    private static double Divisor(uint token) => (token & 0xFF) switch
    {
        3 => 10_000_000.0, // CDS
        6 => 10_000.0,     // BCD
        _ => 100.0
    };

    private static uint U32(ReadOnlySpan<byte> p, int offset) =>
        BinaryPrimitives.ReadUInt32BigEndian(p.Slice(offset, 4));

    private static int I32(ReadOnlySpan<byte> p, int offset) =>
        BinaryPrimitives.ReadInt32BigEndian(p.Slice(offset, 4));

    private static DateTime? FromEpoch(int seconds) =>
        seconds > 0 ? DateTimeOffset.FromUnixTimeSeconds(seconds).UtcDateTime : null;
}
