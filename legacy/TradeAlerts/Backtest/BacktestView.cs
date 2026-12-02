using TradeAlerts.Config;
using TradeAlerts.Core;
using TradeAlerts.Market;
using TradeAlerts.Strategies;

namespace TradeAlerts.Backtest;

/// <summary>
/// The market as a strategy sees it during a backtest day. Option prices come from the recorder's bars
/// when that day was recorded; otherwise they are modelled with Black-Scholes (IV from India VIX for
/// indices, from recent realised volatility for stocks) plus an assumed bid-ask spread.
/// </summary>
public sealed class BacktestView : IMarketView
{
    private const string VixName = "INDIA VIX";

    private readonly BacktestSettings _bt;
    private readonly Dictionary<string, UnderlyingState> _states;
    private readonly List<UnderlyingState> _stocks;
    private readonly Dictionary<string, List<Instrument>> _contracts;
    private readonly Dictionary<uint, Dictionary<DateTime, MinuteBar>>? _recorded;
    private readonly Dictionary<uint, long> _recordedOiStart = new();

    public BacktestView(
        DateOnly date,
        Dictionary<string, UnderlyingState> states,
        Dictionary<string, List<Instrument>> contracts,
        Dictionary<uint, Dictionary<DateTime, MinuteBar>>? recorded,
        TradingCalendar calendar,
        double riskFreeRate,
        BacktestSettings bt)
    {
        _states = states;
        _stocks = states.Values.Where(s => !s.IsIndex).ToList();
        _contracts = contracts;
        _recorded = recorded;
        _bt = bt;
        Calendar = calendar;
        RiskFreeRate = riskFreeRate;
        NowIst = date.ToDateTime(new TimeOnly(9, 15));

        if (recorded is not null)
        {
            foreach (var (token, byMinute) in recorded)
            {
                var first = byMinute.Values.Where(b => b.OpenInterest > 0 && SessionClock.InSession(b.MinuteIst))
                    .OrderBy(b => b.MinuteIst).FirstOrDefault();
                if (first is not null)
                {
                    _recordedOiStart[token] = first.OpenInterest;
                }
            }
        }
    }

    public DateTime NowIst { get; set; }
    public DateOnly Date => DateOnly.FromDateTime(NowIst);
    public double BreadthPct { get; set; } = 50;
    public TradingCalendar Calendar { get; }
    public double RiskFreeRate { get; }
    public bool HasOpenInterest => _recorded is not null;
    public bool UsesRecordedPrices => _recorded is not null;
    public IEnumerable<UnderlyingState> Stocks => _stocks;
    public UnderlyingState? Vix => _states.TryGetValue(VixName, out var v) ? v : null;

    public UnderlyingState? Underlying(string name) => _states.TryGetValue(name, out var s) ? s : null;

    public IReadOnlyList<Instrument> Contracts(string name) =>
        _contracts.TryGetValue(name, out var list) ? list : Array.Empty<Instrument>();

    public void UpdateBreadth()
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
        BreadthPct = counted == 0 ? 50 : advancing * 100.0 / counted;
    }

    public double? UnderlyingPrice(string name) =>
        _states.TryGetValue(name, out var s) && s.HasData ? s.Last : null;

    public OptionQuote? Quote(Instrument contract)
    {
        // The minute that just closed is NowIst - 1 minute.
        var minute = NowIst.AddMinutes(-1);
        if (_recorded is not null && contract.InstrumentToken != 0 &&
            _recorded.TryGetValue(contract.InstrumentToken, out var byMinute))
        {
            // Illiquid strikes do not trade every minute: use the last recorded bar of the past 5 minutes.
            for (int back = 0; back <= 5; back++)
            {
                if (byMinute.TryGetValue(minute.AddMinutes(-back), out var bar) && bar.Close > 0)
                {
                    long change = bar.OpenInterest > 0 && _recordedOiStart.TryGetValue(contract.InstrumentToken, out var start)
                        ? bar.OpenInterest - start
                        : 0;
                    return new OptionQuote(bar.Close, bar.Bid, bar.Ask, bar.OpenInterest, change);
                }
            }
        }

        return ModelQuote(contract);
    }

    private OptionQuote? ModelQuote(Instrument contract)
    {
        if (contract.Expiry is not DateOnly expiry || !_states.TryGetValue(contract.Name, out var state) || !state.HasData)
        {
            return null;
        }

        double vol = Volatility(state);
        double years = OptionMath.YearsToExpiry(NowIst, expiry);
        double price = OptionMath.Price(contract.InstrumentType == "CE", state.Last, contract.Strike, years, RiskFreeRate, vol);
        price = Math.Max(0.05, price);

        double half = price * _bt.ModelSpreadPct / 200;
        double bid = Math.Max(0.05, Math.Round((price - half) * 20) / 20);
        double ask = Math.Max(bid + 0.05, Math.Round((price + half) * 20) / 20);
        return new OptionQuote(Math.Round(price * 20) / 20, bid, ask, 0, 0);
    }

    private double Volatility(UnderlyingState state)
    {
        if (state.IsIndex)
        {
            var vix = Vix;
            return vix is { HasData: true } && vix.Last > 0 ? vix.Last / 100 : _bt.DefaultIndexIvPct / 100;
        }

        double realized = state.RealizedVol > 0 ? state.RealizedVol : 0.30;
        double iv = realized * _bt.StockIvMultiplier;
        return Math.Clamp(iv, _bt.MinStockIvPct / 100, _bt.MaxStockIvPct / 100);
    }
}
