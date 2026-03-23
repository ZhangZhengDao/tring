"""
Portfolio Optimizer — Markowitz Mean-Variance Optimization.
Computes optimal portfolio weights using historical return data.
"""
import asyncio
import numpy as np
from backend.services.market_data import _fetch_tencent_klines


def _get_daily_returns(stock_code: str, days: int = 252) -> list[float] | None:
    """Fetch klines and compute daily returns (sync)."""
    klines = _fetch_tencent_klines(stock_code, days + 10)
    if not klines or len(klines) < 30:
        return None

    closes = [float(k[2]) for k in klines if len(k) > 2]
    if len(closes) < 30:
        return None

    returns = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes))]
    return returns


async def get_historical_returns(stock_codes: list[str], days: int = 252) -> dict:
    """Fetch daily returns for multiple stocks in parallel."""
    loop = asyncio.get_event_loop()
    tasks = [loop.run_in_executor(None, _get_daily_returns, code, days) for code in stock_codes]
    results = await asyncio.gather(*tasks)

    returns_map = {}
    for code, rets in zip(stock_codes, results):
        if rets:
            returns_map[code] = rets
    return returns_map


def _align_returns(returns_map: dict) -> tuple[list[str], np.ndarray]:
    """Align return series to common length and create matrix."""
    codes = list(returns_map.keys())
    if not codes:
        return codes, np.array([])

    min_len = min(len(returns_map[c]) for c in codes)
    matrix = np.array([returns_map[c][-min_len:] for c in codes])
    return codes, matrix


def _portfolio_stats(weights: np.ndarray, mean_returns: np.ndarray, cov_matrix: np.ndarray, risk_free: float = 0.025):
    """Compute portfolio return, risk, and Sharpe ratio."""
    annual_return = np.sum(mean_returns * weights) * 252
    annual_risk = np.sqrt(np.dot(weights.T, np.dot(cov_matrix * 252, weights)))
    sharpe = (annual_return - risk_free) / annual_risk if annual_risk > 0 else 0
    return annual_return, annual_risk, sharpe


async def optimize_portfolio(
    stock_codes: list[str],
    current_weights: dict[str, float] | None = None,
    risk_free_rate: float = 0.025,
    days: int = 252,
) -> dict:
    """Run Markowitz optimization on given stocks.

    Returns optimal weights, efficient frontier, and comparison with current allocation.
    """
    if len(stock_codes) < 2:
        return {"error": "Need at least 2 stocks for optimization", "stocks": stock_codes}

    returns_map = await get_historical_returns(stock_codes, days)
    if len(returns_map) < 2:
        return {"error": "Insufficient price data", "stocks_with_data": list(returns_map.keys())}

    codes, matrix = _align_returns(returns_map)
    n = len(codes)
    mean_returns = np.mean(matrix, axis=1)
    cov_matrix = np.cov(matrix)

    # Use scipy if available, otherwise simple analytical solution
    try:
        from scipy.optimize import minimize

        # 1. Maximum Sharpe Ratio portfolio
        def neg_sharpe(w):
            ret, risk, sharpe = _portfolio_stats(w, mean_returns, cov_matrix, risk_free_rate)
            return -sharpe

        constraints = [{"type": "eq", "fun": lambda w: np.sum(w) - 1}]
        bounds = tuple((0.02, 0.5) for _ in range(n))  # 2-50% per stock
        init = np.array([1 / n] * n)

        max_sharpe_result = minimize(neg_sharpe, init, method="SLSQP", bounds=bounds, constraints=constraints)
        optimal_weights = max_sharpe_result.x

        # 2. Minimum Variance portfolio
        def portfolio_variance(w):
            return np.dot(w.T, np.dot(cov_matrix * 252, w))

        min_var_result = minimize(portfolio_variance, init, method="SLSQP", bounds=bounds, constraints=constraints)
        min_var_weights = min_var_result.x

        # 3. Efficient frontier (10 points)
        target_returns = np.linspace(
            np.min(mean_returns) * 252,
            np.max(mean_returns) * 252,
            10,
        )
        efficient_frontier = []
        for target in target_returns:
            constraints_ef = [
                {"type": "eq", "fun": lambda w: np.sum(w) - 1},
                {"type": "eq", "fun": lambda w, t=target: np.sum(mean_returns * w) * 252 - t},
            ]
            try:
                ef_result = minimize(portfolio_variance, init, method="SLSQP", bounds=bounds, constraints=constraints_ef)
                if ef_result.success:
                    ret, risk, sharpe = _portfolio_stats(ef_result.x, mean_returns, cov_matrix, risk_free_rate)
                    efficient_frontier.append({"return": round(float(ret) * 100, 2), "risk": round(float(risk) * 100, 2)})
            except Exception:
                pass

    except ImportError:
        # Fallback: equal weight as "optimal"
        optimal_weights = np.array([1 / n] * n)
        min_var_weights = optimal_weights
        efficient_frontier = []

    # Compute stats for optimal portfolio
    opt_ret, opt_risk, opt_sharpe = _portfolio_stats(optimal_weights, mean_returns, cov_matrix, risk_free_rate)

    # Compute stats for min-var portfolio
    mv_ret, mv_risk, mv_sharpe = _portfolio_stats(min_var_weights, mean_returns, cov_matrix, risk_free_rate)

    # Current portfolio stats
    current_stats = None
    if current_weights:
        cur_w = np.array([current_weights.get(c, 0) / 100 for c in codes])
        if np.sum(cur_w) > 0:
            cur_w = cur_w / np.sum(cur_w)  # normalize
            cur_ret, cur_risk, cur_sharpe = _portfolio_stats(cur_w, mean_returns, cov_matrix, risk_free_rate)
            current_stats = {
                "return_pct": round(float(cur_ret) * 100, 2),
                "risk_pct": round(float(cur_risk) * 100, 2),
                "sharpe": round(float(cur_sharpe), 3),
            }

    # Build rebalance suggestions
    suggestions = []
    for i, code in enumerate(codes):
        cur = current_weights.get(code, 0) if current_weights else 100 / n
        opt = float(optimal_weights[i]) * 100
        diff = opt - cur
        if abs(diff) > 2:
            suggestions.append({
                "stock_code": code,
                "current_weight": round(cur, 1),
                "optimal_weight": round(opt, 1),
                "change": round(diff, 1),
                "action": "increase" if diff > 0 else "decrease",
            })

    return {
        "stocks": codes,
        "optimal": {
            "weights": {c: round(float(w) * 100, 1) for c, w in zip(codes, optimal_weights)},
            "return_pct": round(float(opt_ret) * 100, 2),
            "risk_pct": round(float(opt_risk) * 100, 2),
            "sharpe": round(float(opt_sharpe), 3),
        },
        "min_variance": {
            "weights": {c: round(float(w) * 100, 1) for c, w in zip(codes, min_var_weights)},
            "return_pct": round(float(mv_ret) * 100, 2),
            "risk_pct": round(float(mv_risk) * 100, 2),
            "sharpe": round(float(mv_sharpe), 3),
        },
        "current": current_stats,
        "efficient_frontier": efficient_frontier,
        "suggestions": sorted(suggestions, key=lambda x: abs(x["change"]), reverse=True),
    }
