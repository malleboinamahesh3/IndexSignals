namespace TradeAlerts.Market;

public sealed record Greeks(double Iv, double Delta, double ThetaPerDay);

/// <summary>Black-Scholes for European options (NSE/BSE index and stock options are European).</summary>
public static class OptionMath
{
    public static double Price(bool isCall, double spot, double strike, double years, double rate, double vol)
    {
        if (years <= 0 || vol <= 0 || spot <= 0 || strike <= 0)
        {
            return Math.Max(0, isCall ? spot - strike : strike - spot);
        }

        var (d1, d2) = D1D2(spot, strike, years, rate, vol);
        double discount = Math.Exp(-rate * years);
        return isCall
            ? spot * NormCdf(d1) - strike * discount * NormCdf(d2)
            : strike * discount * NormCdf(-d2) - spot * NormCdf(-d1);
    }

    public static double Delta(bool isCall, double spot, double strike, double years, double rate, double vol)
    {
        if (years <= 0 || vol <= 0)
        {
            return isCall ? (spot > strike ? 1 : 0) : (spot < strike ? -1 : 0);
        }
        var (d1, _) = D1D2(spot, strike, years, rate, vol);
        return isCall ? NormCdf(d1) : NormCdf(d1) - 1;
    }

    /// <summary>Theta in rupees per calendar day (negative for long options).</summary>
    public static double ThetaPerDay(bool isCall, double spot, double strike, double years, double rate, double vol)
    {
        if (years <= 0 || vol <= 0)
        {
            return 0;
        }
        var (d1, d2) = D1D2(spot, strike, years, rate, vol);
        double discount = Math.Exp(-rate * years);
        double common = -spot * NormPdf(d1) * vol / (2 * Math.Sqrt(years));
        double annual = isCall
            ? common - rate * strike * discount * NormCdf(d2)
            : common + rate * strike * discount * NormCdf(-d2);
        return annual / 365.0;
    }

    /// <summary>Implied volatility by bisection; null when the price is below intrinsic value or not solvable.</summary>
    public static double? ImpliedVol(bool isCall, double spot, double strike, double years, double rate, double price)
    {
        if (price <= 0 || spot <= 0 || strike <= 0 || years <= 0)
        {
            return null;
        }

        double lo = 0.005, hi = 4.0;
        double pLo = Price(isCall, spot, strike, years, rate, lo);
        double pHi = Price(isCall, spot, strike, years, rate, hi);
        if (price < pLo - 0.01 || price > pHi)
        {
            return null;
        }
        if (price <= pLo)
        {
            return lo;
        }

        for (int i = 0; i < 80; i++)
        {
            double mid = 0.5 * (lo + hi);
            double p = Price(isCall, spot, strike, years, rate, mid);
            if (p > price)
            {
                hi = mid;
            }
            else
            {
                lo = mid;
            }
            if (hi - lo < 1e-5)
            {
                break;
            }
        }
        return 0.5 * (lo + hi);
    }

    public static Greeks? Compute(bool isCall, double spot, double strike, double years, double rate, double price)
    {
        var iv = ImpliedVol(isCall, spot, strike, years, rate, price);
        if (iv is not double vol)
        {
            return null;
        }
        return new Greeks(
            vol,
            Delta(isCall, spot, strike, years, rate, vol),
            ThetaPerDay(isCall, spot, strike, years, rate, vol));
    }

    /// <summary>Years from now to 15:30 IST on the expiry date (at least one minute).</summary>
    public static double YearsToExpiry(DateTime nowIst, DateOnly expiry)
    {
        var close = expiry.ToDateTime(new TimeOnly(15, 30));
        double days = (close - nowIst).TotalDays;
        return Math.Max(days, 1.0 / 1440.0) / 365.0;
    }

    private static (double D1, double D2) D1D2(double spot, double strike, double years, double rate, double vol)
    {
        double sqrtT = Math.Sqrt(years);
        double d1 = (Math.Log(spot / strike) + (rate + 0.5 * vol * vol) * years) / (vol * sqrtT);
        return (d1, d1 - vol * sqrtT);
    }

    private static double NormPdf(double x) => Math.Exp(-0.5 * x * x) / Math.Sqrt(2 * Math.PI);

    /// <summary>Standard normal CDF (Abramowitz and Stegun 26.2.17, error below 1e-7).</summary>
    public static double NormCdf(double x)
    {
        if (x < -10) return 0;
        if (x > 10) return 1;
        double k = 1.0 / (1.0 + 0.2316419 * Math.Abs(x));
        double poly = k * (0.319381530 + k * (-0.356563782 + k * (1.781477937 + k * (-1.821255978 + k * 1.330274429))));
        double tail = NormPdf(x) * poly;
        return x >= 0 ? 1.0 - tail : tail;
    }
}
