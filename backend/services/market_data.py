"""
Market data service — uses Tencent Finance (qt.gtimg.cn) as primary source.
Tencent API works through proxy and doesn't need API key.
Falls back to Tushare Pro if configured and reachable.
All reads are cached in Redis / fakeredis / in-process dict for 15 minutes.
"""
import json
import asyncio
import re
from typing import Optional
import requests as _requests
from backend.config import settings

_redis = None

PRICE_TTL = 60 * 15        # 15 minutes
SCORING_TTL = 60 * 60 * 2  # 2 hours
INFO_TTL = 60 * 60 * 24    # 24 hours


async def _get_redis():
    global _redis
    if _redis is not None:
        return _redis
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=1)
        await r.ping()
        _redis = r
    except Exception:
        try:
            import fakeredis.aioredis as fakeredis
            _redis = fakeredis.FakeRedis(decode_responses=True)
        except ImportError:
            _redis = _DictCache()
    return _redis


class _DictCache:
    """Minimal in-process cache when neither Redis nor fakeredis is available."""
    def __init__(self):
        self._data: dict = {}

    async def get(self, key):
        return self._data.get(key)

    async def setex(self, key, ttl, value):
        self._data[key] = value

    async def ping(self):
        return True


# ── Tencent Finance helpers ──────────────────────────────────────────────────

def _tencent_code(stock_code: str) -> str:
    """Convert 6-digit code to Tencent format (e.g. 600519 → sh600519, 000858 → sz000858).
    Respects explicit .SH/.SZ suffix for indices (e.g. 000001.SH → sh000001).
    """
    if "." in stock_code:
        parts = stock_code.split(".")
        code = parts[0]
        suffix = parts[1].upper()
        if suffix == "SH":
            return f"sh{code}"
        elif suffix == "SZ":
            return f"sz{code}"
    code = stock_code
    if code.startswith(("6", "9")):
        return f"sh{code}"
    return f"sz{code}"


def _eastmoney_secid(stock_code: str) -> str:
    """Convert to EastMoney secid format (e.g. 600519 → 1.600519, 000858 → 0.000858)."""
    code = stock_code.split(".")[0]
    if code.startswith(("6", "9")):
        return f"1.{code}"
    return f"0.{code}"


def _parse_tencent_quote(raw_line: str) -> Optional[dict]:
    """Parse a single Tencent quote line like v_sh600519=\"1~贵州茅台~600519~...\" """
    match = re.search(r'"(.+)"', raw_line)
    if not match:
        return None
    fields = match.group(1).split("~")
    if len(fields) < 50:
        return None

    def _safe_float(idx: int, default=0.0):
        try:
            return float(fields[idx])
        except (IndexError, ValueError, TypeError):
            return default

    return {
        "market": fields[0],       # 1=SH, 51=SZ
        "name": fields[1],
        "code": fields[2],
        "price": _safe_float(3),
        "prev_close": _safe_float(4),
        "open": _safe_float(5),
        "volume": _safe_float(6),   # 手
        "high": _safe_float(33),
        "low": _safe_float(34),
        "change": _safe_float(31),
        "change_pct": _safe_float(32),
        "pe": _safe_float(39),
        "turnover_rate": _safe_float(38),
        "market_cap": _safe_float(45),     # 万元
        "circulating_cap": _safe_float(44), # 万元
        "pb": _safe_float(46),
    }


def _fetch_tencent_quotes(codes: list[str]) -> dict[str, dict]:
    """Fetch real-time quotes from Tencent for multiple stock codes.
    Returns {stock_code: parsed_dict}.
    """
    tencent_codes = [_tencent_code(c) for c in codes]
    url = f"http://qt.gtimg.cn/q={','.join(tencent_codes)}"
    try:
        resp = _requests.get(url, timeout=10)
        resp.encoding = "gbk"
        results = {}
        for line in resp.text.strip().split(";"):
            line = line.strip()
            if not line or "=" not in line:
                continue
            parsed = _parse_tencent_quote(line)
            if parsed and parsed["code"]:
                results[parsed["code"]] = parsed
        return results
    except Exception as e:
        print(f"[market_data] Tencent quote error: {e}")
        return {}


def _fetch_tencent_klines(stock_code: str, count: int = 250) -> list:
    """Fetch historical daily K-lines from Tencent.
    Returns list of [date, open, close, high, low, volume].
    """
    tc = _tencent_code(stock_code)
    url = f"http://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={tc},day,,,{count},qfq"
    try:
        resp = _requests.get(url, timeout=10)
        data = resp.json()
        code_key = tc  # e.g. "sh600519"
        if data.get("data") and data["data"].get(code_key):
            kdata = data["data"][code_key]
            for key in ["qfqday", "day"]:
                if key in kdata:
                    return kdata[key]
        return []
    except Exception as e:
        print(f"[market_data] Tencent kline error for {stock_code}: {e}")
        return []


# ── Tushare helpers (fallback) ───────────────────────────────────────────────

def _ts_api():
    """Lazy-load Tushare pro API, with custom URL support."""
    try:
        import tushare as ts
        from tushare.pro.client import DataApi
        ts.set_token(settings.tushare_token)
        pro = ts.pro_api()
        if settings.tushare_api_url and settings.tushare_api_url != "http://api.tushare.pro":
            DataApi._DataApi__http_url = settings.tushare_api_url
        return pro
    except Exception:
        return None


def _normalize_code(code: str) -> str:
    """Convert 6-digit code to ts_code format (e.g. 000001 → 000001.SZ)."""
    if "." in code:
        return code
    if code.startswith(("6", "9")):
        return f"{code}.SH"
    return f"{code}.SZ"


# ── Technical Indicators ──────────────────────────────────────────────────────

def _calc_ma(closes: list[float], period: int) -> float | None:
    if len(closes) < period:
        return None
    return sum(closes[-period:]) / period


def _calc_ema(closes: list[float], period: int) -> list[float]:
    """Exponential moving average for the full series."""
    if len(closes) < period:
        return []
    k = 2 / (period + 1)
    ema = [sum(closes[:period]) / period]
    for price in closes[period:]:
        ema.append(price * k + ema[-1] * (1 - k))
    return ema


def _calc_macd(closes: list[float]) -> dict:
    """MACD(12,26,9) — returns DIF, DEA, histogram, cross signal."""
    if len(closes) < 35:
        return {"dif": 0, "dea": 0, "histogram": 0, "signal": "neutral"}
    ema12 = _calc_ema(closes, 12)
    ema26 = _calc_ema(closes, 26)
    # Align lengths: ema12 starts at index 12, ema26 at 26, so offset = 14
    offset = 26 - 12
    dif_series = [ema12[i + offset] - ema26[i] for i in range(len(ema26))]
    if len(dif_series) < 9:
        return {"dif": 0, "dea": 0, "histogram": 0, "signal": "neutral"}
    # DEA = EMA(DIF, 9)
    k = 2 / 10
    dea_series = [sum(dif_series[:9]) / 9]
    for d in dif_series[9:]:
        dea_series.append(d * k + dea_series[-1] * (1 - k))
    dif = round(dif_series[-1], 3)
    dea = round(dea_series[-1], 3)
    hist = round((dif - dea) * 2, 3)
    # Cross detection: compare last 2 values
    if len(dif_series) >= 2 and len(dea_series) >= 2:
        prev_diff = dif_series[-2] - dea_series[-2]
        curr_diff = dif_series[-1] - dea_series[-1]
        if prev_diff <= 0 and curr_diff > 0:
            signal = "golden_cross"
        elif prev_diff >= 0 and curr_diff < 0:
            signal = "death_cross"
        elif curr_diff > 0:
            signal = "bullish"
        else:
            signal = "bearish"
    else:
        signal = "neutral"
    return {"dif": dif, "dea": dea, "histogram": hist, "signal": signal}


def _calc_rsi(closes: list[float], period: int = 14) -> float:
    """RSI using Wilder's smoothing."""
    if len(closes) < period + 1:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0))
        losses.append(max(-delta, 0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - 100 / (1 + rs), 2)


def _calc_kdj(closes: list[float], highs: list[float], lows: list[float], n: int = 9) -> dict:
    """KDJ indicator."""
    if len(closes) < n:
        return {"k": 50, "d": 50, "j": 50}
    k, d = 50.0, 50.0
    for i in range(n - 1, len(closes)):
        window_high = max(highs[i - n + 1:i + 1])
        window_low = min(lows[i - n + 1:i + 1])
        if window_high == window_low:
            rsv = 50
        else:
            rsv = (closes[i] - window_low) / (window_high - window_low) * 100
        k = 2 / 3 * k + 1 / 3 * rsv
        d = 2 / 3 * d + 1 / 3 * k
    j = 3 * k - 2 * d
    return {"k": round(k, 2), "d": round(d, 2), "j": round(j, 2)}


def _calc_atr(highs: list[float], lows: list[float], closes: list[float], period: int = 14) -> dict:
    """Average True Range — 衡量波动幅度，用于止损和仓位管理。"""
    if len(closes) < period + 1:
        return {"atr": 0, "atr_pct": 0, "volatility": "unknown"}
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    # Wilder's smoothing
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    atr = round(atr, 3)
    price = closes[-1]
    atr_pct = round(atr / price * 100, 2) if price > 0 else 0
    # Classify volatility
    if atr_pct > 4:
        vol = "very_high"
    elif atr_pct > 2.5:
        vol = "high"
    elif atr_pct > 1.5:
        vol = "medium"
    else:
        vol = "low"
    return {
        "atr": atr,
        "atr_pct": atr_pct,
        "volatility": vol,
        "stop_loss_ref": round(price - 2 * atr, 2),   # 2x ATR 止损参考
        "take_profit_ref": round(price + 3 * atr, 2),  # 3x ATR 止盈参考
    }


def _calc_vwap(closes: list[float], highs: list[float], lows: list[float],
               volumes: list[float], period: int = 20) -> dict:
    """Volume Weighted Average Price (rolling N-day).
    机构判断买卖价是否合理的核心指标。
    """
    if len(closes) < period or len(volumes) < period:
        return {"vwap": 0, "position": "unknown", "deviation_pct": 0}
    # Typical price = (H + L + C) / 3
    tp_vol_sum = 0
    vol_sum = 0
    for i in range(-period, 0):
        tp = (highs[i] + lows[i] + closes[i]) / 3
        tp_vol_sum += tp * volumes[i]
        vol_sum += volumes[i]
    vwap = round(tp_vol_sum / vol_sum, 2) if vol_sum > 0 else closes[-1]
    price = closes[-1]
    deviation = round((price - vwap) / vwap * 100, 2) if vwap > 0 else 0
    if price > vwap * 1.02:
        position = "above"    # 价格高于 VWAP，短期偏强
    elif price < vwap * 0.98:
        position = "below"    # 价格低于 VWAP，短期偏弱
    else:
        position = "near"     # 接近 VWAP
    return {
        "vwap": vwap,
        "position": position,
        "deviation_pct": deviation,
    }


def _calc_fibonacci(highs: list[float], lows: list[float], closes: list[float],
                    lookback: int = 60) -> dict:
    """Fibonacci Retracement — 基于近N日高低点计算回撤位。
    华尔街标准回撤位：23.6%, 38.2%, 50%, 61.8%, 78.6%
    """
    if len(closes) < 10:
        return {"levels": {}, "trend": "unknown", "nearest_support": 0, "nearest_resistance": 0}
    n = min(lookback, len(highs))
    recent_highs = highs[-n:]
    recent_lows = lows[-n:]
    swing_high = max(recent_highs)
    swing_low = min(recent_lows)
    diff = swing_high - swing_low
    if diff <= 0:
        return {"levels": {}, "trend": "flat", "nearest_support": swing_low, "nearest_resistance": swing_high}

    price = closes[-1]
    # Determine if we're in uptrend or downtrend
    mid_price = (swing_high + swing_low) / 2
    trend = "up" if price > mid_price else "down"

    # Calculate Fibonacci levels
    ratios = {"0.0": 0.0, "23.6": 0.236, "38.2": 0.382, "50.0": 0.5, "61.8": 0.618, "78.6": 0.786, "100.0": 1.0}
    if trend == "up":
        # In uptrend: retrace from high
        levels = {name: round(swing_high - diff * ratio, 2) for name, ratio in ratios.items()}
    else:
        # In downtrend: retrace from low
        levels = {name: round(swing_low + diff * ratio, 2) for name, ratio in ratios.items()}

    # Find nearest support and resistance
    all_levels = sorted(levels.values())
    nearest_support = max((l for l in all_levels if l <= price), default=swing_low)
    nearest_resistance = min((l for l in all_levels if l >= price), default=swing_high)

    return {
        "levels": levels,
        "swing_high": round(swing_high, 2),
        "swing_low": round(swing_low, 2),
        "trend": trend,
        "nearest_support": round(nearest_support, 2),
        "nearest_resistance": round(nearest_resistance, 2),
    }


def _calc_boll(closes: list[float], period: int = 20) -> dict:
    """Bollinger Bands (20, 2)."""
    if len(closes) < period:
        return {"upper": 0, "mid": 0, "lower": 0, "position": "mid"}
    window = closes[-period:]
    mid = sum(window) / period
    std = (sum((x - mid) ** 2 for x in window) / period) ** 0.5
    upper = mid + 2 * std
    lower = mid - 2 * std
    price = closes[-1]
    if price >= upper:
        position = "above_upper"
    elif price <= lower:
        position = "below_lower"
    elif price > mid:
        position = "upper_half"
    else:
        position = "lower_half"
    return {"upper": round(upper, 2), "mid": round(mid, 2), "lower": round(lower, 2), "position": position}


def _calc_technical_indicators(klines: list, current_price: float) -> dict:
    """Calculate all technical indicators from K-line data."""
    if not klines or len(klines) < 10:
        return {}

    closes, highs, lows, volumes = [], [], [], []
    for k in klines:
        try:
            closes.append(float(k[2]))   # close
            highs.append(float(k[3]))    # high
            lows.append(float(k[4]))     # low
            volumes.append(float(k[5]))  # volume
        except (IndexError, ValueError):
            continue

    if len(closes) < 10:
        return {}

    # MA
    ma5 = _calc_ma(closes, 5)
    ma10 = _calc_ma(closes, 10)
    ma20 = _calc_ma(closes, 20)
    ma60 = _calc_ma(closes, 60)

    # MA alignment
    mas = [v for v in [ma5, ma10, ma20, ma60] if v is not None]
    if len(mas) >= 3:
        if all(mas[i] >= mas[i + 1] for i in range(len(mas) - 1)):
            ma_alignment = "bullish"  # 多头排列
        elif all(mas[i] <= mas[i + 1] for i in range(len(mas) - 1)):
            ma_alignment = "bearish"  # 空头排列
        else:
            ma_alignment = "mixed"
    else:
        ma_alignment = "insufficient"

    # MACD
    macd = _calc_macd(closes)

    # RSI
    rsi = _calc_rsi(closes, 14)

    # KDJ
    kdj = _calc_kdj(closes, highs, lows)

    # BOLL
    boll = _calc_boll(closes)

    # Volume ratio (5-day avg / 20-day avg)
    vol_ratio = 1.0
    if len(volumes) >= 20:
        avg5 = sum(volumes[-5:]) / 5
        avg20 = sum(volumes[-20:]) / 20
        vol_ratio = round(avg5 / avg20, 2) if avg20 > 0 else 1.0

    # Price position in recent range
    recent_high = max(closes[-60:]) if len(closes) >= 60 else max(closes)
    recent_low = min(closes[-60:]) if len(closes) >= 60 else min(closes)
    price_position = round((current_price - recent_low) / (recent_high - recent_low) * 100, 1) if recent_high > recent_low else 50.0

    # Support / Resistance (simple: recent 20-day low/high)
    support = min(lows[-20:]) if len(lows) >= 20 else min(lows)
    resistance = max(highs[-20:]) if len(highs) >= 20 else max(highs)

    # ATR(14) — 波动幅度 + 止损/止盈参考
    atr = _calc_atr(highs, lows, closes)

    # VWAP(20) — 成交量加权均价
    vwap = _calc_vwap(closes, highs, lows, volumes)

    # Fibonacci — 回撤支撑/阻力位
    fibonacci = _calc_fibonacci(highs, lows, closes)

    return {
        "ma": {
            "ma5": round(ma5, 2) if ma5 else None,
            "ma10": round(ma10, 2) if ma10 else None,
            "ma20": round(ma20, 2) if ma20 else None,
            "ma60": round(ma60, 2) if ma60 else None,
            "alignment": ma_alignment,
        },
        "macd": macd,
        "rsi": rsi,
        "kdj": kdj,
        "boll": boll,
        "atr": atr,
        "vwap": vwap,
        "fibonacci": fibonacci,
        "volume_ratio": vol_ratio,
        "price_position": price_position,
        "support": round(support, 2),
        "resistance": round(resistance, 2),
        "recent_high": round(recent_high, 2),
        "recent_low": round(recent_low, 2),
    }


# ── News / Event Data (A4) ────────────────────────────────────────────────────

def _fetch_eastmoney_news(stock_code: str, count: int = 5) -> list[dict]:
    """Fetch recent news headlines from East Money for a stock.
    Returns list of {title, time, source}.
    """
    secid = _eastmoney_secid(stock_code)
    url = (
        f"https://push2ex.eastmoney.com/getAllComments"
        f"?type=1&pageindex=1&pagesize={count}&code={stock_code.split('.')[0]}"
    )
    # Alternative: use East Money search API which is more reliable
    alt_url = (
        f"https://searchapi.eastmoney.com/api/Info/search"
        f"?appkey=a]Y9MkpZW.RfNqCE&type=14&pageindex=1&pagesize={count}"
        f"&keyword={stock_code.split('.')[0]}"
    )
    try:
        resp = _requests.get(alt_url, timeout=8, headers={
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://www.eastmoney.com/",
        })
        data = resp.json()
        items = data.get("Data", {}).get("List", []) if isinstance(data.get("Data"), dict) else []
        results = []
        for item in items[:count]:
            results.append({
                "title": item.get("Title", "").replace("<em>", "").replace("</em>", ""),
                "time": item.get("Date", ""),
                "source": item.get("MediaName", ""),
            })
        if results:
            return results
    except Exception as e:
        print(f"[market_data] East Money search news error: {e}")

    # Fallback: Use Tencent finance news
    try:
        tc = _tencent_code(stock_code)
        news_url = f"https://web.ifzq.gtimg.cn/appstock/app/hkstock/news?code={tc}&type=stock&page=1&num={count}"
        resp = _requests.get(news_url, timeout=8)
        data = resp.json()
        news_list = data.get("data", {}).get("data", {}).get("data", [])
        results = []
        for n in news_list[:count]:
            results.append({
                "title": n.get("title", ""),
                "time": n.get("time", ""),
                "source": n.get("src", ""),
            })
        return results
    except Exception as e:
        print(f"[market_data] Tencent news fallback error: {e}")
        return []


async def get_stock_news(stock_code: str, count: int = 5) -> list[dict]:
    """Get recent news for a stock (cached 2 hours)."""
    r = await _get_redis()
    cache_key = f"news:{stock_code}"
    cached = await r.get(cache_key)
    if cached:
        return json.loads(cached)

    news = await asyncio.get_event_loop().run_in_executor(
        None, _fetch_eastmoney_news, stock_code, count
    )
    if news:
        await r.setex(cache_key, SCORING_TTL, json.dumps(news, ensure_ascii=False))
    return news or []


# ── Public API ────────────────────────────────────────────────────────────────

async def get_stock_price(stock_code: str) -> Optional[float]:
    """Return latest price from cache or Tencent Finance API."""
    r = await _get_redis()
    cache_key = f"price:{stock_code}"
    cached = await r.get(cache_key)
    if cached:
        return float(cached)

    # Fetch from Tencent in thread pool
    try:
        code = stock_code.split(".")[0]
        quotes = await asyncio.get_event_loop().run_in_executor(
            None, _fetch_tencent_quotes, [stock_code]
        )
        if code in quotes and quotes[code]["price"] > 0:
            price = quotes[code]["price"]
            await r.setex(cache_key, PRICE_TTL, str(price))
            return price
    except Exception as e:
        print(f"[market_data] Tencent price error for {stock_code}: {e}")

    return None


async def get_stock_info(stock_code: str) -> dict:
    """Return basic stock info: name, industry, area."""
    r = await _get_redis()
    cache_key = f"info:{stock_code}"
    cached = await r.get(cache_key)
    if cached:
        return json.loads(cached)

    info = {}
    # Get name from Tencent quote
    try:
        code = stock_code.split(".")[0]
        quotes = await asyncio.get_event_loop().run_in_executor(
            None, _fetch_tencent_quotes, [stock_code]
        )
        if code in quotes:
            info = {
                "name": quotes[code]["name"],
                "industry": "其他",  # Tencent doesn't provide industry in quote
            }
    except Exception as e:
        print(f"[market_data] Info error for {stock_code}: {e}")

    # Fallback to Tushare for industry info
    if not info or info.get("industry") == "其他":
        try:
            ts_info = await asyncio.get_event_loop().run_in_executor(
                None, _fetch_info_ts, stock_code
            )
            if ts_info:
                if not info.get("name") or info["name"] == stock_code:
                    info["name"] = ts_info.get("name", stock_code)
                info["industry"] = ts_info.get("industry", "其他")
                info["area"] = ts_info.get("area", "")
        except Exception:
            pass

    if not info:
        info = {"name": stock_code, "industry": "其他"}

    await r.setex(cache_key, INFO_TTL, json.dumps(info, ensure_ascii=False))
    return info


def _fetch_info_ts(stock_code: str) -> dict:
    if not settings.tushare_token:
        return {}
    try:
        pro = _ts_api()
        if pro is None:
            return {}
        ts_code = _normalize_code(stock_code)
        df = pro.stock_basic(ts_code=ts_code, fields="ts_code,name,industry,area")
        if df is not None and not df.empty:
            row = df.iloc[0]
            return {
                "name": row.get("name", stock_code),
                "industry": row.get("industry", "其他"),
                "area": row.get("area", ""),
            }
    except Exception:
        pass
    return {}


async def get_market_data_for_scoring(stock_code: str) -> dict:
    """Collect all data needed for AI scoring algorithm.
    Primary: Tencent Finance (real-time quote + historical K-lines).
    """
    r = await _get_redis()
    cache_key = f"scoring_data:{stock_code}"
    cached = await r.get(cache_key)
    if cached:
        return json.loads(cached)

    data = await asyncio.get_event_loop().run_in_executor(
        None, _fetch_scoring_data_tencent, stock_code
    )

    if data:
        await r.setex(cache_key, SCORING_TTL, json.dumps(data, ensure_ascii=False))
    return data or {}


def _fetch_scoring_data_tencent(stock_code: str) -> dict:
    """Fetch scoring data from Tencent Finance API.
    - Real-time: price, PE, PB from qt.gtimg.cn
    - Historical: K-lines for price trend / volatility from web.ifzq.gtimg.cn
    """
    code = stock_code.split(".")[0]

    # 1. Real-time quote
    quotes = _fetch_tencent_quotes([stock_code])
    quote = quotes.get(code)
    if not quote or quote["price"] <= 0:
        print(f"[market_data] Tencent returned no quote for {stock_code}")
        return {}

    price = quote["price"]
    pe = quote["pe"]
    pb = quote["pb"]

    # 2. Historical K-lines (1 year) for technical analysis
    klines = _fetch_tencent_klines(stock_code, 250)

    # 3. Calculate all technical indicators
    tech = _calc_technical_indicators(klines, price)

    # Price percentile in 1-year range
    price_percentile = 0.5
    if klines and len(klines) >= 10:
        close_prices = [float(k[2]) for k in klines if len(k) > 2]
        if close_prices:
            price_percentile = sum(1 for p in close_prices if p < price) / len(close_prices)

    result = {
        "price": price,
        "pe": pe,
        "pb": pb,
        "change_pct": quote.get("change_pct", 0),
        "turnover_rate": quote.get("turnover_rate", 0),
        "market_cap_yi": round(quote.get("market_cap", 0) / 10000, 2),
        "price_percentile": round(price_percentile, 4),
        "technical": tech,
        "data_source": "tencent_finance",
    }

    # Fetch recent news
    try:
        news = _fetch_eastmoney_news(stock_code, 3)
        if news:
            result["news"] = news
    except Exception:
        pass

    if tech:
        atr_info = tech.get('atr', {})
        fib_info = tech.get('fibonacci', {})
        print(f"[market_data] {stock_code}: price={price}, RSI={tech.get('rsi')}, "
              f"MACD={tech.get('macd',{}).get('signal')}, MA={tech.get('ma',{}).get('alignment')}, "
              f"ATR={atr_info.get('atr')}({atr_info.get('atr_pct')}%), "
              f"VWAP={tech.get('vwap',{}).get('vwap')}, "
              f"Fib支撑={fib_info.get('nearest_support')}/阻力={fib_info.get('nearest_resistance')}, "
              f"新闻={len(result.get('news', []))}条")
    else:
        print(f"[market_data] {stock_code}: price={price}, insufficient K-line data for technicals")
    return result
