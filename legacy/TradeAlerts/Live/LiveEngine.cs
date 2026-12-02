using System.Collections.Concurrent;
using System.Globalization;
using TradeAlerts.Alerts;
using TradeAlerts.Config;
using TradeAlerts.Core;
using TradeAlerts.Data;
using TradeAlerts.Engine;
using TradeAlerts.Market;
using TradeAlerts.Recorder;
using TradeAlerts.Strategies;
using TradeAlerts.Util;

namespace TradeAlerts.Live;

/// <summary>
/// Live alert engine. Sits on the recorder's data stream: updates underlying state on every closed minute,
/// runs the strategies, prints entry alerts, and checks paper positions every second for a stop move or an exit.
/// Never places orders.
/// </summary>
public sealed class LiveEngine : IRecorderListener, IMarketView
{
    private readonly record struct LiveQuote(double Ltp, double Bid, double Ask, long Oi);

    private const string VixName = "INDIA VIX";

    private readonly AppSettings _settings;
    private readonly Database _db;
    private readonly List<IStrategy> _strategies;
    private readonly PositionTracker _tracker = new();
    private readonly AlertPrinter _printer;
    private readonly CostModel _costs;

    private readonly Dictionary<string, UnderlyingState> _states = new(StringComparer.Ordinal);
    private readonly Dictionary<uint, UnderlyingState> _stateByToken = new();
    private readonly List<UnderlyingState> _stocks = new();
    private readonly Dictionary<string, List<Instrument>> _contracts;
    private readonly Dictionary<uint, Instrument> _optionByToken = new();

    private readonly ConcurrentDictionary<uint, LiveQuote> _quotes = new();
    private readonly ConcurrentDictionary<uint, long> _oiBase = new();
    private readonly Dictionary<uint, long> _lastCumulativeVolume = new();
    private DateTime _lastEvaluatedMinute = DateTime.MinValue;
    private int _alertsToday;

    public LiveEngine(AppSettings settings, Database db, UniversePlan plan, TradingCalendar calendar)
    {
        _settings = settings;
        _db = db;
        Calendar = calendar;
        _strategies = StrategyFactory.Create(settings.Strategies);
        _printer = new AlertPrinter(settings.Alerts);
        _costs = new CostModel(settings.Costs);
        _contracts = plan.OptionsByName;
        NowIst = Ist.Now;

        AddState("NIFTY", plan.NiftyIndex.InstrumentToken, isIndex: true);
        AddState("SENSEX", plan.SensexIndex.InstrumentToken, isIndex: true);
        if (plan.Vix is not null)
        {
            AddState(VixName, plan.Vix.InstrumentToken, isIndex: true);
        }
        foreach (var (name, equity) in plan.StockUnderlyings)
        {
            _stocks.Add(AddState(name, equity.InstrumentToken, isIndex: false));
        }

        foreach (var contract in plan.OptionsByName.Values.SelectMany(v => v))
        {
            _optionByToken[contract.InstrumentToken] = contract;
        }
    }

    private UnderlyingState AddState(string name, uint token, bool isIndex)
    {
        var state = new UnderlyingState(name, token, isIndex);
        _states[name] = state;
        _stateByToken[token] = state;
        return state;
    }

    /// <summary>Loads previous-day values, volume profiles and volatility from stored history.</summary>
    public void LoadHistory(DateOnly today)
    {
        var lastSession = Calendar.PreviousTradingDay(today);
        var from = lastSession.AddDays(-_settings.History.LiveLookbackDays).ToDateTime(new TimeOnly(9, 0));
        var to = lastSession.ToDateTime(new TimeOnly(15, 30));
        int missing = 0;

        foreach (var state in _states.Values)
        {
            var candles = _db.LoadCandles(state.Token, from, to);
            var sessions = candles
                .Where(c => SessionClock.InSession(c.TimeIst))
                .GroupBy(c => DateOnly.FromDateTime(c.TimeIst))
                .OrderBy(g => g.Key)
                .Select(g => (IReadOnlyList<Candle>)g.ToList())
                .ToList();
            state.LoadHistory(sessions, _settings.History.VolumeProfileDays);
            if (state.PrevClose <= 0)
            {
                missing++;
            }
        }

        int withProfile = _stocks.Count(s => s.Profile is not null);
        AppLog.Show($"Yesterday's levels loaded for {_states.Count - missing}/{_states.Count} underlyings; usual-volume pattern for {withProfile}/{_stocks.Count} stocks.");
        if (missing > 0)
        {
            AppLog.Warn("Some underlyings have no history; R1 skips those. They fill in after the next history update.");
        }
    }

    /// <summary>After a restart, picks up today's open alerts so their stop moves and exits are still tracked.</summary>
    public void RestoreOpenAlerts(DateOnly today)
    {
        int restored = 0;
        var rows = _db.Alerts(today);
        foreach (var row in rows.Where(a => a.Status == "open"))
        {
            var legs = new List<Leg>();
            foreach (var l in row.Legs())
            {
                if (!_optionByToken.TryGetValue((uint)l.Token, out var contract))
                {
                    legs.Clear();
                    break;
                }
                legs.Add(new Leg(contract, l.Ratio, new OptionQuote(l.Ltp, l.Bid, l.Ask, 0, 0), null));
            }
            if (legs.Count == 0)
            {
                continue;
            }

            var time = DateTime.ParseExact($"{row.TradeDate} {row.AlertTime}", "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
            var signal = new Signal
            {
                Strategy = row.Strategy,
                StrategyId = row.StrategyId,
                DedupeKey = row.DedupeKey,
                Kind = Enum.Parse<SignalKind>(row.Kind),
                Underlying = row.Underlying,
                TimeIst = time,
                Legs = legs,
                TargetPnl = row.TargetPnl,
                StopPnl = row.StopPnl,
                ExitBy = Hm.Parse(row.ExitBy),
                BreakevenTriggerPnl = row.BeTrigger,
                BreakevenStopPnl = row.BeStop,
                TrailStepPnl = row.TrailStep,
                TrailGapPnl = row.TrailGap,
                InvalidationLevel = row.InvalidationLevel,
                InvalidateBelow = row.InvalidateBelow != 0,
                LotSize = (int)row.LotSize,
                MaxLossPerUnit = row.MaxLossPerUnit,
                UnderlyingFacts = (row.Facts ?? "").Split(" | "),
                TradingDaysToExpiry = (int)row.DaysToExpiry
            };

            var position = _tracker.Add(row.Id, signal);
            if (row.StopMoved != 0)
            {
                if (row.StopNow is double stopNow)
                {
                    position.RaiseStop(stopNow);
                }
                else
                {
                    position.MoveStop();
                }
            }
            if (row.Unreliable != 0)
            {
                position.MarkUnreliable();
            }
            restored++;
        }

        _alertsToday = rows.Count;
        UpdateStatus();
        if (restored > 0)
        {
            AppLog.Show($"Restored {restored} open alert(s) from earlier today; their stops and exits are tracked again.");
        }
    }

    // ---------------- recorder callbacks ----------------

    public void OnTick(Tick tick)
    {
        _quotes[tick.Token] = new LiveQuote(tick.LastPrice, tick.BestBid, tick.BestAsk, tick.OpenInterest);
        if (tick.OpenInterest > 0 && Ist.FromUtc(tick.ReceivedUtc).TimeOfDay >= SessionClock.Open)
        {
            _oiBase.TryAdd(tick.Token, tick.OpenInterest);
        }
    }

    public void OnBars(IReadOnlyList<MinuteBar> bars)
    {
        var latest = DateTime.MinValue;
        foreach (var bar in bars.OrderBy(b => b.MinuteIst))
        {
            if (!_stateByToken.TryGetValue(bar.Token, out var state) || !SessionClock.InSession(bar.MinuteIst))
            {
                continue;
            }

            // Bar volume is the day's cumulative volume; the state wants this minute's volume.
            long minuteVolume = 0;
            if (bar.Volume > 0)
            {
                _lastCumulativeVolume.TryGetValue(bar.Token, out var previous);
                minuteVolume = Math.Max(0, bar.Volume - previous);
                _lastCumulativeVolume[bar.Token] = bar.Volume;
            }

            state.OnMinute(bar.MinuteIst, bar.Open, bar.High, bar.Low, bar.Close, minuteVolume);
            if (bar.MinuteIst > latest)
            {
                latest = bar.MinuteIst;
            }
        }

        if (latest > _lastEvaluatedMinute)
        {
            _lastEvaluatedMinute = latest;
            Evaluate(latest.AddMinutes(1));
        }
    }

    public void OnSecond(DateTime nowIst)
    {
        if (_tracker.Open.Count == 0)
        {
            return;
        }

        var moved = new List<PaperPosition>();
        var closed = _tracker.Evaluate(nowIst, Quote, UnderlyingPrice, stopMoved: moved);
        foreach (var position in moved)
        {
            _db.MarkStopMoved(position.AlertId, position.RaisedStopPnl);
            _printer.PrintStopMove(position, nowIst);
        }
        foreach (var position in closed)
        {
            Finish(position);
        }
    }

    public void OnGap(DateTime fromIst, DateTime toIst)
    {
        var affected = _tracker.Open.ToList();
        if (affected.Count == 0)
        {
            return;
        }

        foreach (var position in affected)
        {
            position.MarkUnreliable();
        }
        AppLog.Warn($"Alert(s) {string.Join(", ", affected.Select(p => "#" + p.AlertId))} were open while prices were missing " +
                    $"({fromIst:HH:mm}-{toIst:HH:mm}); their paper results will be marked unreliable and left out of the report.");
    }

    public void OnStop(DateTime nowIst)
    {
        foreach (var position in _tracker.Evaluate(nowIst, Quote, UnderlyingPrice, forceClose: true))
        {
            Finish(position);
        }
        AppLog.Show($"Alerts today: {_alertsToday}.");
    }

    private void Evaluate(DateTime nowIst)
    {
        NowIst = nowIst;
        BreadthPct = ComputeBreadth();

        foreach (var strategy in _strategies)
        {
            List<Signal> signals;
            try
            {
                signals = strategy.OnMinute(this).ToList();
            }
            catch (Exception ex)
            {
                AppLog.Warn($"{strategy.Id} failed at {nowIst:HH:mm}: {ex.Message}");
                continue;
            }

            foreach (var signal in signals)
            {
                if (_db.AlertExists(Date, signal.DedupeKey))
                {
                    continue;
                }
                var text = string.Join(Environment.NewLine, AlertPrinter.FormatEntry(0, signal, _settings.Alerts.RiskNoteThreshold));
                long id = _db.InsertAlert(signal, text, CostModel.CapitalPerLot(signal));
                _tracker.Add(id, signal);
                _alertsToday++;
                _printer.PrintEntry(id, signal);
            }

            foreach (var note in strategy.TakeNotes())
            {
                AppLog.Show(note);
            }
        }

        UpdateStatus();
    }

    private void Finish(PaperPosition position)
    {
        var (_, _, net) = _costs.Evaluate(position.Signal, position.ExitPrices);
        _db.CloseAlert(position.AlertId, position.ExitTimeIst, position.ExitValue, position.ExitReason, position.PnlPerUnit, net, position.Unreliable);
        _printer.PrintExit(position);
        UpdateStatus();
    }

    private void UpdateStatus()
    {
        AppStatus.AlertsToday = _alertsToday;
        AppStatus.OpenAlerts = _tracker.Open.Count;
    }

    private double ComputeBreadth()
    {
        int counted = 0, advancing = 0;
        foreach (var s in _stocks)
        {
            if (!s.HasData || s.PrevClose <= 0)
            {
                continue;
            }
            counted++;
            if (s.Last > s.PrevClose)
            {
                advancing++;
            }
        }
        return counted == 0 ? 50 : advancing * 100.0 / counted;
    }

    /// <summary>
    /// Used for the "back inside the range" exit: the close of the last completed 1-minute candle, so a brief
    /// tick back inside the range does not close the trade.
    /// </summary>
    private double? UnderlyingPrice(string name)
    {
        if (_states.TryGetValue(name, out var state) && state.HasData && state.LastClose > 0)
        {
            return state.LastClose;
        }
        return null;
    }

    // ---------------- IMarketView ----------------

    public DateTime NowIst { get; private set; }

    public DateOnly Date => DateOnly.FromDateTime(NowIst);

    public double BreadthPct { get; private set; } = 50;

    public TradingCalendar Calendar { get; }

    public double RiskFreeRate => _settings.Strategies.RiskFreeRate;

    public bool HasOpenInterest => true;

    public IEnumerable<UnderlyingState> Stocks => _stocks;

    public UnderlyingState? Vix => _states.TryGetValue(VixName, out var v) ? v : null;

    public UnderlyingState? Underlying(string name) => _states.TryGetValue(name, out var s) ? s : null;

    public IReadOnlyList<Instrument> Contracts(string name) =>
        _contracts.TryGetValue(name, out var list) ? list : Array.Empty<Instrument>();

    public OptionQuote? Quote(Instrument contract)
    {
        if (!_quotes.TryGetValue(contract.InstrumentToken, out var q) || q.Ltp <= 0)
        {
            return null;
        }
        long change = q.Oi > 0 && _oiBase.TryGetValue(contract.InstrumentToken, out var start) ? q.Oi - start : 0;
        return new OptionQuote(q.Ltp, q.Bid, q.Ask, q.Oi, change);
    }
}
