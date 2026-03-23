from fastapi import APIRouter
from backend.services.market_data import _fetch_tencent_klines
import asyncio

router = APIRouter(prefix="/api/kline", tags=["kline"])


@router.get("/{stock_code}")
async def get_kline(stock_code: str, period: str = "day", count: int = 120):
    """Get K-line data with technical indicators overlaid."""
    klines = await asyncio.get_event_loop().run_in_executor(
        None, _fetch_tencent_klines, stock_code, count
    )
    if not klines:
        return {"klines": [], "indicators": {}}

    closes = [float(k[2]) for k in klines]
    highs = [float(k[3]) for k in klines]
    lows = [float(k[4]) for k in klines]
    volumes = [float(k[5]) for k in klines]

    # Calculate MA series (full length)
    def ma_series(data, period):
        result = [None] * (period - 1)
        for i in range(period - 1, len(data)):
            result.append(round(sum(data[i - period + 1 : i + 1]) / period, 2))
        return result

    # Calculate MACD series
    def macd_series(closes):
        if len(closes) < 35:
            return {"dif": [], "dea": [], "histogram": []}
        k12 = 2 / 13
        k26 = 2 / 27

        # Calculate full EMA12
        ema12 = [None] * 11
        ema12.append(sum(closes[:12]) / 12)
        for i in range(12, len(closes)):
            ema12.append(closes[i] * k12 + ema12[-1] * (1 - k12))

        # Calculate full EMA26
        ema26 = [None] * 25
        ema26.append(sum(closes[:26]) / 26)
        for i in range(26, len(closes)):
            ema26.append(closes[i] * k26 + ema26[-1] * (1 - k26))

        # DIF = EMA12 - EMA26 (from index 25 onwards)
        dif_full = [None] * 25
        for i in range(25, len(closes)):
            if ema12[i] is not None and ema26[i] is not None:
                dif_full.append(round(ema12[i] - ema26[i], 3))
            else:
                dif_full.append(None)

        # DEA = EMA(DIF, 9)
        dea_full = [None] * len(dif_full)
        dif_values = [d for d in dif_full if d is not None]
        if len(dif_values) >= 9:
            dea_val = sum(dif_values[:9]) / 9
            k9 = 2 / 10
            idx = 0
            for i in range(len(dif_full)):
                if dif_full[i] is not None:
                    if idx < 8:
                        dea_full[i] = None
                    elif idx == 8:
                        dea_full[i] = round(dea_val, 3)
                    else:
                        dea_val = dif_full[i] * k9 + dea_val * (1 - k9)
                        dea_full[i] = round(dea_val, 3)
                    idx += 1

        # Histogram
        hist_full = []
        for i in range(len(dif_full)):
            if (
                i < len(dea_full)
                and dif_full[i] is not None
                and dea_full[i] is not None
            ):
                hist_full.append(round((dif_full[i] - dea_full[i]) * 2, 3))
            else:
                hist_full.append(None)

        return {"dif": dif_full, "dea": dea_full, "histogram": hist_full}

    # Build response
    formatted_klines = []
    for k in klines:
        formatted_klines.append(
            {
                "date": k[0],
                "open": float(k[1]),
                "close": float(k[2]),
                "high": float(k[3]),
                "low": float(k[4]),
                "volume": float(k[5]),
            }
        )

    macd_data = macd_series(closes)

    return {
        "klines": formatted_klines,
        "indicators": {
            "ma5": ma_series(closes, 5),
            "ma10": ma_series(closes, 10),
            "ma20": ma_series(closes, 20),
            "ma60": ma_series(closes, 60),
            "macd": macd_data,
            "volumes": [float(k[5]) for k in klines],
        },
    }
