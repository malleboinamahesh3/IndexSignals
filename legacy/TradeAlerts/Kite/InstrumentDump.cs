using System.Globalization;
using TradeAlerts.Core;
using TradeAlerts.Util;

namespace TradeAlerts.Kite;

public static class InstrumentDump
{
    /// <summary>Parses Kite's instrument CSV (header row first).</summary>
    public static List<Instrument> Parse(string csv)
    {
        var list = new List<Instrument>();
        using var reader = new StringReader(csv);

        var headerLine = reader.ReadLine();
        if (headerLine is null)
        {
            return list;
        }

        var header = Csv.SplitLine(headerLine);
        int Col(string name)
        {
            int i = header.IndexOf(name);
            if (i < 0)
            {
                throw new FormatException($"Instrument dump has no '{name}' column.");
            }
            return i;
        }

        int cToken = Col("instrument_token");
        int cExToken = Col("exchange_token");
        int cSymbol = Col("tradingsymbol");
        int cName = Col("name");
        int cLast = Col("last_price");
        int cExpiry = Col("expiry");
        int cStrike = Col("strike");
        int cTick = Col("tick_size");
        int cLot = Col("lot_size");
        int cType = Col("instrument_type");
        int cSegment = Col("segment");
        int cExchange = Col("exchange");

        string? line;
        while ((line = reader.ReadLine()) is not null)
        {
            if (line.Length == 0)
            {
                continue;
            }

            var f = Csv.SplitLine(line);
            if (f.Count < header.Count)
            {
                continue;
            }

            if (!uint.TryParse(f[cToken], NumberStyles.Integer, CultureInfo.InvariantCulture, out var token))
            {
                continue;
            }

            long.TryParse(f[cExToken], NumberStyles.Integer, CultureInfo.InvariantCulture, out var exToken);
            DateOnly? expiry = DateOnly.TryParseExact(f[cExpiry], "yyyy-MM-dd", CultureInfo.InvariantCulture,
                DateTimeStyles.None, out var d) ? d : null;

            list.Add(new Instrument(
                token,
                exToken,
                f[cSymbol],
                f[cName],
                ToDouble(f[cLast]),
                expiry,
                ToDouble(f[cStrike]),
                ToDouble(f[cTick]),
                ToInt(f[cLot]),
                f[cType],
                f[cSegment],
                f[cExchange]));
        }

        return list;
    }

    /// <summary>The subset this app needs: indices, NSE equities, NFO, and SENSEX contracts on BFO.</summary>
    public static bool IsRelevant(Instrument i) => i.Exchange switch
    {
        "NSE" => i.Segment == "INDICES" || i.InstrumentType == "EQ",
        "BSE" => i.Segment == "INDICES",
        "NFO" => true,
        "BFO" => i.Name == "SENSEX",
        _ => false
    };

    private static double ToDouble(string s) =>
        double.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out var v) ? v : 0;

    private static int ToInt(string s) =>
        int.TryParse(s, NumberStyles.Integer, CultureInfo.InvariantCulture, out var v) ? v : 0;
}
