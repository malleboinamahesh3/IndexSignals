using System.Globalization;
using System.Text;
using TradeAlerts.Config;
using TradeAlerts.Engine;
using TradeAlerts.Strategies;
using TradeAlerts.Util;

namespace TradeAlerts.Alerts;

/// <summary>Prints entry, stop-move and exit alerts to the console in a box, with a beep, and copies them to the log.</summary>
public sealed class AlertPrinter
{
    private readonly AlertSettings _settings;

    public AlertPrinter(AlertSettings settings)
    {
        _settings = settings;
    }

    public void PrintEntry(long alertId, Signal s)
    {
        var lines = FormatEntry(alertId, s, _settings.RiskNoteThreshold);
        var color = s.Kind switch
        {
            SignalKind.BuyCall => ConsoleColor.Green,
            SignalKind.BuyPut => ConsoleColor.Red,
            _ => ConsoleColor.Cyan
        };
        WriteBox(lines, color);
        Beep(s.Kind switch
        {
            SignalKind.BuyCall => new[] { (1200, 180), (1200, 180) },
            SignalKind.BuyPut => new[] { (600, 180), (600, 180) },
            _ => new[] { (900, 150), (900, 150), (900, 150) }
        });
    }

    public void PrintStopMove(PaperPosition p, DateTime nowIst)
    {
        WriteBox(FormatStopMove(p, nowIst), ConsoleColor.Cyan);
        Beep(new[] { (1500, 120), (1800, 120) });
    }

    public void PrintExit(PaperPosition p)
    {
        WriteBox(FormatExit(p), ConsoleColor.Yellow);
        Beep(new[] { (1000, 450) });
    }

    // ---------------- formatting (also used by the 'alerts' command and the self-test) ----------------

    public static List<string> FormatEntry(long alertId, Signal s, double riskNoteThreshold)
    {
        var lines = new List<string>
        {
            $"[{s.TimeIst:HH:mm:ss}] {s.ActionText,-16} strategy {s.Strategy}   #{alertId}",
            $"  Underlying : {string.Join(" | ", s.UnderlyingFacts)}"
        };

        double riskPerLot = s.MaxLossPerUnit * s.LotSize;
        string expiryText = s.TradingDaysToExpiry > 0 ? $" | {s.TradingDaysToExpiry} trading days to expiry" : "";

        if (s.IsSingleLeg)
        {
            var leg = s.Legs[0];
            double entry = leg.EntryPrice;
            double target = entry + s.TargetPnl;
            double stop = entry + s.StopPnl;
            var q = leg.Quote;

            lines.Add($"  Option     : {ContractName(leg)}  ({leg.Contract.TradingSymbol})");
            var greek = leg.Greeks is { } g
                ? $" | delta {Math.Abs(g.Delta):0.00} | IV {g.Iv * 100:0}% | theta {g.ThetaPerDay:0.00}/day"
                : "";
            lines.Add($"               premium {entry:0.00} (bid {q.Bid:0.00} / ask {q.Ask:0.00}, spread {q.SpreadPct:0.0}%){greek}");
            lines.Add($"  Target     : premium {target:0.00} (+{s.TargetPnl / entry * 100:0}%) - book it there");

            string invalidation = s.InvalidationLevel is double level
                ? $" or a 1-minute candle of {s.Underlying} closes {(s.InvalidateBelow ? "below" : "above")} {level:N2}"
                : "";
            lines.Add($"  Stop       : premium {stop:0.00} ({s.StopPnl / entry * 100:0}%){invalidation} - exit without waiting");

            if (s.TrailStepPnl is double step && step > 0)
            {
                double stepPct = step / entry * 100, gapPct = s.TrailGapPnl / entry * 100;
                lines.Add($"  Trail stop : at +{stepPct:0}% ({entry + step:0.00}) raise the stop to +{stepPct - gapPct:0}% ({entry + step - s.TrailGapPnl:0.00});");
                lines.Add($"               at +{2 * stepPct:0}% to +{2 * stepPct - gapPct:0}%, and so on every +{stepPct:0}%. A MOVE STOP box tells you each time.");
            }

            if (s.BreakevenTriggerPnl is double trigger)
            {
                lines.Add($"  Protect    : when premium reaches {entry + trigger:0.00} (+{trigger / entry * 100:0}%), move the stop up to {entry + s.BreakevenStopPnl:0.00} ({NewStopText(s, entry)})");
            }

            lines.Add($"  Size       : 1 lot ({s.LotSize:N0} qty) | risk ~Rs {riskPerLot:N0} (Rs {riskPerLot:N0} per lot) | cost ~Rs {entry * s.LotSize:N0}");
        }
        else
        {
            bool first = true;
            foreach (var leg in s.Legs)
            {
                string side = leg.IsLong ? "BUY " : "SELL";
                string priceSide = leg.IsLong ? "ask" : "bid";
                string label = first ? "  Legs       : " : "               ";
                lines.Add($"{label}{side} {Math.Abs(leg.Ratio)} x {ContractName(leg)}  @ {leg.EntryPrice:0.00} ({priceSide})  ({leg.Contract.TradingSymbol})");
                first = false;
            }

            double entryValue = s.EntryValue;
            if (s.Kind is SignalKind.BullPutSpread or SignalKind.BearCallSpread)
            {
                double credit = -entryValue;
                double closeAtProfit = credit - s.TargetPnl;
                double closeAtLoss = credit - s.StopPnl;
                lines.Add($"  Net        : credit {credit:0.00} per unit | max loss {s.MaxLossPerUnit:0.00} per unit");
                lines.Add($"  Target     : keep {s.TargetPnl / credit * 100:0}% of the credit - close when the spread costs {closeAtProfit:0.00}");
                string invalidation = s.InvalidationLevel is double level
                    ? $" or {s.Underlying} breaks {(s.InvalidateBelow ? "below" : "above")} {level:N2}"
                    : "";
                lines.Add($"  Stop       : close if the spread costs {closeAtLoss:0.00}{invalidation}");
                lines.Add($"  Size       : 1 lot ({s.LotSize:N0} qty) | max loss ~Rs {riskPerLot:N0} | credit ~Rs {credit * s.LotSize:N0} | margin: check Kite basket");
            }
            else
            {
                string net = entryValue >= 0 ? $"debit {entryValue:0.00}" : $"credit {-entryValue:0.00}";
                lines.Add($"  Net        : {net} per unit | max loss {s.MaxLossPerUnit:0.00} per unit");
                lines.Add($"  Target     : +{s.TargetPnl:0.00} per unit on the whole butterfly - book it there");
                lines.Add("  Stop       : none before max loss; time exit below");
                lines.Add($"  Size       : 1 lot ({s.LotSize:N0} qty) | max loss ~Rs {riskPerLot:N0} | margin: check Kite basket");
            }
        }

        if (riskNoteThreshold > 0 && riskPerLot > riskNoteThreshold)
        {
            lines.Add($"  Note       : 1 lot risks Rs {riskPerLot:N0}, above your Rs {riskNoteThreshold:N0} per-trade limit - your call");
        }

        lines.Add($"  Exit by    : {s.ExitBy:hh\\:mm} today at the latest{expiryText}");
        return lines;
    }

    public static List<string> FormatStopMove(PaperPosition p, DateTime nowIst)
    {
        var s = p.Signal;
        double entry = s.EntryValue;
        string contract = s.IsSingleLeg ? ContractName(s.Legs[0]) : s.Underlying;
        double gainPct = entry > 0 ? (p.LastValue / entry - 1) * 100 : 0;

        if (p.RaisedStopPnl is double raised)
        {
            double lockedPct = entry > 0 ? raised / entry * 100 : 0;
            return new List<string>
            {
                $"[{nowIst:HH:mm:ss}] MOVE STOP        strategy {s.Strategy}   #{p.AlertId}   {contract}",
                $"  Premium    : {p.LastValue:0.00} (entry {entry:0.00}, {gainPct:+0;-0}%)",
                $"  Action     : raise your stop-loss to {entry + raised:0.00} (entry {lockedPct:+0;-0}%) - profit locked",
                $"               Keep the trade open; the stop moves up again at the next +{(s.TrailStepPnl ?? 0) / entry * 100:0}% step."
            };
        }

        return new List<string>
        {
            $"[{nowIst:HH:mm:ss}] MOVE STOP        strategy {s.Strategy}   #{p.AlertId}   {contract}",
            $"  Premium    : {p.LastValue:0.00} (entry {entry:0.00}, {gainPct:+0;-0}%)",
            $"  Action     : raise your stop-loss to {entry + s.BreakevenStopPnl:0.00} ({NewStopText(s, entry)}); target stays {entry + s.TargetPnl:0.00}",
            "               From here the worst case is about break-even (plus charges and any slippage)."
        };
    }

    public static List<string> FormatExit(PaperPosition p)
    {
        var s = p.Signal;
        string contract = s.IsSingleLeg ? ContractName(s.Legs[0]) : $"{s.Underlying} {s.ActionText.ToLowerInvariant()}";
        double pnlLot = p.PnlPerUnit * s.LotSize;
        string sign = p.PnlPerUnit >= 0 ? "+" : "-";
        string reason = p.ExitReason == ExitReasons.Breakeven
            ? "stop at entry hit (the stop had been moved up after profit)"
            : p.ExitReason == ExitReasons.Trail
                ? "trailing stop hit - profit locked"
                : p.ExitReason;

        var lines = new List<string>
        {
            $"[{p.ExitTimeIst:HH:mm:ss}] EXIT             strategy {s.Strategy}   #{p.AlertId}   {contract}",
            $"  Reason     : {reason}"
        };

        lines.Add(s.IsSingleLeg
            ? $"  Now        : premium {p.ExitValue:0.00} (entry {s.EntryValue:0.00})"
            : $"  Now        : position value {p.ExitValue:0.00} per unit (entry {s.EntryValue:0.00})");

        lines.Add($"  Result     : {sign}{Math.Abs(p.PnlPerUnit):0.00} per unit | {sign}Rs {Math.Abs(pnlLot):N0} per lot (paper, before costs)");
        if (p.Unreliable)
        {
            lines.Add("  Note       : the app was paused while this trade was open, so this result is marked unreliable");
        }
        return lines;
    }

    public static string ContractName(Leg leg)
    {
        var c = leg.Contract;
        string expiry = c.Expiry?.ToString("dd-MMM-yyyy", CultureInfo.InvariantCulture) ?? "";
        return $"{c.Name} {expiry} {c.Strike.ToString("0.##", CultureInfo.InvariantCulture)} {c.InstrumentType}";
    }

    private static string NewStopText(Signal s, double entry) =>
        s.BreakevenStopPnl <= 0 ? "your entry price" : $"entry +{s.BreakevenStopPnl / entry * 100:0}%";

    // ---------------- console output ----------------

    private static void WriteBox(List<string> lines, ConsoleColor headerColor)
    {
        int width = Math.Min(Math.Max(lines.Max(l => l.Length) + 2, 60), 180);
        var border = new string('─', width);

        lock (AppLog.ConsoleLock)
        {
            Console.WriteLine();
            Console.WriteLine("┌" + border);
            for (int i = 0; i < lines.Count; i++)
            {
                Console.Write("│ ");
                if (i == 0)
                {
                    var previous = Console.ForegroundColor;
                    Console.ForegroundColor = headerColor;
                    Console.WriteLine(lines[i]);
                    Console.ForegroundColor = previous;
                }
                else
                {
                    Console.WriteLine(lines[i]);
                }
            }
            Console.WriteLine("└" + border);
        }
        AppLog.FileOnly(lines);
    }

    private void Beep((int Frequency, int Duration)[] tones)
    {
        if (!_settings.Beep)
        {
            return;
        }

        _ = Task.Run(() =>
        {
            try
            {
                foreach (var (frequency, duration) in tones)
                {
                    if (OperatingSystem.IsWindows())
                    {
                        Console.Beep(frequency, duration);
                    }
                    else
                    {
                        Console.Write('\a');
                    }
                    Thread.Sleep(80);
                }
            }
            catch (Exception)
            {
                // No sound device; the printed alert is what matters.
            }
        });
    }

    /// <summary>Ensures box characters print correctly in Windows terminals, and turns off QuickEdit.</summary>
    public static void PrepareConsole()
    {
        try
        {
            Console.OutputEncoding = Encoding.UTF8;
        }
        catch (Exception)
        {
            // Some hosts do not allow changing the encoding.
        }
        ConsoleQuickEdit.Disable();
    }
}

/// <summary>
/// In the classic Windows console, clicking inside the window (QuickEdit) pauses the program until a key is
/// pressed: no data is read and no alerts are printed. This turns QuickEdit off for this window.
/// </summary>
internal static class ConsoleQuickEdit
{
    private const int StdInputHandle = -10;
    private const uint EnableQuickEditMode = 0x0040;
    private const uint EnableExtendedFlags = 0x0080;

    [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr GetStdHandle(int nStdHandle);

    [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetConsoleMode(IntPtr hConsoleHandle, out uint lpMode);

    [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetConsoleMode(IntPtr hConsoleHandle, uint dwMode);

    public static void Disable()
    {
        if (!OperatingSystem.IsWindows())
        {
            return;
        }
        try
        {
            var handle = GetStdHandle(StdInputHandle);
            if (GetConsoleMode(handle, out var mode))
            {
                SetConsoleMode(handle, (mode & ~EnableQuickEditMode) | EnableExtendedFlags);
            }
        }
        catch (Exception)
        {
            // Not a classic console (for example Windows Terminal); nothing to do.
        }
    }
}
