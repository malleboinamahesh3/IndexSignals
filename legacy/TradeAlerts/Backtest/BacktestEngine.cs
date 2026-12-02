using System.Globalization;
using TradeAlerts.Config;
using TradeAlerts.Core;
using TradeAlerts.Data;
using TradeAlerts.Engine;
using TradeAlerts.Market;
using TradeAlerts.Recorder;
using TradeAlerts.Strategies;

namespace TradeAlerts.Backtest;

public sealed record BacktestTrade(
    DateOnly Date,
    string Strategy,
    string StrategyId,
    string Underlying,
    string Contract,
    string EntryTime,
    string ExitTime,
    string ExitReason,
    double EntryValue,
    double ExitValue,
    double PnlPerUnit,
    int LotSize,
    double GrossPerLot,
    double ChargesPerLot,
    double NetPerLot,
    double CapitalPerLot,
    double ReturnPct,
    bool RecordedPrices,
    double BestGainPct = 0);

/// <summary>
/// Replays stored 1-minute history day by day through the same strategy code used live.
/// Entries happen at a minute's close; exits are checked at each later minute's close.
/// </summary>
public sealed class BacktestEngine
{
    private const string VixName = "INDIA VIX";

    private readonly AppSettings _settings;
    private readonly Database _db;
    private readonly UniversePlan _plan;
    private readonly TradingCalendar _calendar;
    private readonly CostModel _costs;

    /// <summary>Print progress lines (off when several backtests run in a row).</summary>
    public bool Verbose { get; set; } = true;

    /// <summary>Sessions simulated by the last Run, and how many of them had recorded option prices.</summary>
    public int SimulatedDays { get; private set; }

    public int RecordedDays { get; private set; }

    public BacktestEngine(AppSettings settings, Database db, UniversePlan plan, TradingCalendar calendar)
    {
        _settings = settings;
        _db = db;
        _plan = plan;
        _calendar = calendar;
        _costs = new CostModel(settings.Costs);
    }

    public List<BacktestTrade> Run(DateOnly from, DateOnly to, string strategyFilter)
    {
        var strategies = StrategyFactory.Create(_settings.Strategies, strategyFilter);
        if (strategies.Count == 0)
        {
            throw new ArgumentException($"No strategy matches '{strategyFilter}'. Use I1, R1, I2, I3 or all.");
        }

        // Underlyings to replay.
        var underlyings = new List<(string Name, uint Token, bool IsIndex)>
        {
            ("NIFTY", _plan.NiftyIndex.InstrumentToken, true),
            ("SENSEX", _plan.SensexIndex.InstrumentToken, true)
        };
        if (_plan.Vix is not null)
        {
            underlyings.Add((VixName, _plan.Vix.InstrumentToken, true));
        }
        foreach (var (name, equity) in _plan.StockUnderlyings)
        {
            underlyings.Add((name, equity.InstrumentToken, false));
        }

        int profileDays = _settings.History.VolumeProfileDays;
        int keepSessions = Math.Max(profileDays, 21);
        var warmupFrom = from.AddDays(-(keepSessions * 7 / 5 + 10));
        var sessionDates = _db.SessionDates(_plan.NiftyIndex.InstrumentToken, warmupFrom, to);
        if (!sessionDates.Any(d => d >= from))
        {
            Console.WriteLine("No NIFTY history in that date range yet (it is downloaded on the first start).");
            return new List<BacktestTrade>();
        }

        var past = underlyings.ToDictionary(u => u.Token, _ => new List<IReadOnlyList<Candle>>());
        var trades = new List<BacktestTrade>();
        int simulated = 0, recordedDays = 0;

        foreach (var date in sessionDates)
        {
            var session = _db.LoadSession(date);
            var byMinute = new Dictionary<uint, Dictionary<DateTime, Candle>>();
            foreach (var (token, candles) in session)
            {
                byMinute[token] = candles.Where(c => SessionClock.InSession(c.TimeIst))
                    .GroupBy(c => c.TimeIst).ToDictionary(g => g.Key, g => g.First());
            }

            if (date >= from)
            {
                bool recorded = SimulateDay(date, underlyings, past, byMinute, strategies, trades);
                simulated++;
                if (recorded)
                {
                    recordedDays++;
                }
                if (Verbose && simulated % 10 == 0)
                {
                    Console.WriteLine($"  simulated {simulated} sessions, {trades.Count} trades so far...");
                }
            }

            // Keep this session as history for the following days.
            foreach (var (_, token, _) in underlyings)
            {
                if (!byMinute.TryGetValue(token, out var candles) || candles.Count == 0)
                {
                    continue;
                }
                var list = past[token];
                list.Add(candles.Values.OrderBy(c => c.TimeIst).ToList());
                if (list.Count > keepSessions)
                {
                    list.RemoveAt(0);
                }
            }
        }

        SimulatedDays = simulated;
        RecordedDays = recordedDays;
        if (Verbose)
        {
            Console.WriteLine($"Simulated {simulated} sessions ({recordedDays} with recorded option prices, the rest modelled).");
        }
        return trades;
    }

    private bool SimulateDay(
        DateOnly date,
        List<(string Name, uint Token, bool IsIndex)> underlyings,
        Dictionary<uint, List<IReadOnlyList<Candle>>> past,
        Dictionary<uint, Dictionary<DateTime, Candle>> byMinute,
        List<IStrategy> strategies,
        List<BacktestTrade> trades)
    {
        var states = new Dictionary<string, UnderlyingState>(StringComparer.Ordinal);
        foreach (var (name, token, isIndex) in underlyings)
        {
            var state = new UnderlyingState(name, token, isIndex);
            state.LoadHistory(past[token], _settings.History.VolumeProfileDays);
            states[name] = state;
        }

        // Option contracts: that day's real list if the recorder ran, otherwise generated from today's strike steps.
        Dictionary<string, List<Instrument>> contracts;
        Dictionary<uint, Dictionary<DateTime, MinuteBar>>? recorded = null;
        if (_db.CountInstruments(date) > 0)
        {
            var dayPlan = UniverseBuilder.Build(_db.LoadInstruments(date), date, _settings.Recorder);
            contracts = dayPlan.OptionsByName;
            recorded = _db.LoadRecordedSession(date);
            if (recorded.Count == 0)
            {
                recorded = null;
            }
        }
        else
        {
            contracts = SyntheticContracts(date, states);
        }

        var view = new BacktestView(date, states, contracts, recorded, _calendar, _settings.Strategies.RiskFreeRate, _settings.Backtest);
        var tracker = new PositionTracker();
        var seen = new HashSet<string>();

        var start = date.ToDateTime(new TimeOnly(9, 15));
        for (int m = 0; m < SessionClock.Minutes; m++)
        {
            var minute = start.AddMinutes(m);
            foreach (var (name, token, _) in underlyings)
            {
                if (byMinute.TryGetValue(token, out var candles) && candles.TryGetValue(minute, out var c))
                {
                    states[name].OnMinute(minute, c.Open, c.High, c.Low, c.Close, c.Volume);
                }
            }

            view.NowIst = minute.AddMinutes(1);
            view.UpdateBreadth();

            // Exits first, so a position is never closed in the minute it was opened.
            foreach (var p in tracker.Evaluate(view.NowIst, view.Quote, view.UnderlyingPrice))
            {
                trades.Add(ToTrade(p, recorded is not null));
            }

            foreach (var strategy in strategies)
            {
                foreach (var signal in strategy.OnMinute(view))
                {
                    if (seen.Add(signal.DedupeKey))
                    {
                        tracker.Add(0, signal);
                    }
                }
                strategy.TakeNotes(); // explanations are for the live window only
            }
        }

        view.NowIst = date.ToDateTime(new TimeOnly(15, 30));
        foreach (var p in tracker.Evaluate(view.NowIst, view.Quote, view.UnderlyingPrice, forceClose: true))
        {
            trades.Add(ToTrade(p, recorded is not null));
        }

        return recorded is not null;
    }

    private BacktestTrade ToTrade(PaperPosition p, bool recordedPrices)
    {
        var s = p.Signal;
        var (gross, charges, net) = _costs.Evaluate(s, p.ExitPrices);
        double capital = CostModel.CapitalPerLot(s);
        string contract = string.Join(" / ", s.Legs.Select(l =>
            $"{(l.IsLong ? "+" : "-")}{Math.Abs(l.Ratio)} {l.Contract.Name} {l.Contract.Expiry:dd-MMM} {l.Contract.Strike.ToString("0.##", CultureInfo.InvariantCulture)} {l.Contract.InstrumentType}"));

        return new BacktestTrade(
            DateOnly.FromDateTime(s.TimeIst),
            s.Strategy,
            s.StrategyId,
            s.Underlying,
            contract,
            s.TimeIst.ToString("HH:mm", CultureInfo.InvariantCulture),
            p.ExitTimeIst.ToString("HH:mm", CultureInfo.InvariantCulture),
            p.ExitReason,
            s.EntryValue,
            p.ExitValue,
            p.PnlPerUnit,
            s.LotSize,
            gross,
            charges,
            net,
            capital,
            capital > 0 ? net / capital * 100 : 0,
            recordedPrices,
            s.EntryValue > 0 && !double.IsNegativeInfinity(p.BestPnl) ? p.BestPnl / s.EntryValue * 100 : 0);
    }

    /// <summary>
    /// Builds option contracts for a past day using the expiry rules (NIFTY weekly Tuesday, SENSEX weekly
    /// Thursday, stocks monthly last Tuesday) and today's strike steps and lot sizes.
    /// </summary>
    private Dictionary<string, List<Instrument>> SyntheticContracts(DateOnly date, Dictionary<string, UnderlyingState> states)
    {
        var result = new Dictionary<string, List<Instrument>>(StringComparer.Ordinal);
        foreach (var (name, todayContracts) in _plan.OptionsByName)
        {
            if (todayContracts.Count == 0 || !states.TryGetValue(name, out var state) || state.PrevClose <= 0)
            {
                continue;
            }

            var firstExpiry = todayContracts.Where(c => c.Expiry is not null).Min(c => c.Expiry!.Value);
            double step = OptionPicker.StrikeStep(todayContracts, firstExpiry);
            int lot = todayContracts[0].LotSize;
            if (step <= 0 || lot <= 0)
            {
                continue;
            }

            bool isIndex = UniversePlan.IsIndexName(name);
            List<DateOnly> expiries = name switch
            {
                "NIFTY" => _calendar.WeeklyExpiries(date, DayOfWeek.Tuesday, 2),
                "SENSEX" => _calendar.WeeklyExpiries(date, DayOfWeek.Thursday, 2),
                _ => _calendar.MonthlyExpiries(date, DayOfWeek.Tuesday, 2)
            };

            int stepsEachSide = isIndex ? 40 : 15;
            double center = Math.Round(state.PrevClose / step) * step;
            var list = new List<Instrument>();
            foreach (var expiry in expiries)
            {
                for (int k = -stepsEachSide; k <= stepsEachSide; k++)
                {
                    double strike = center + k * step;
                    if (strike <= 0)
                    {
                        continue;
                    }
                    foreach (var type in new[] { "CE", "PE" })
                    {
                        string symbol = $"{name}{expiry:yyMMdd}{strike.ToString("0.##", CultureInfo.InvariantCulture)}{type}";
                        list.Add(new Instrument(0, 0, symbol, name, 0, expiry, strike, 0.05, lot, type, "MODEL", "MODEL"));
                    }
                }
            }
            result[name] = list;
        }
        return result;
    }
}
