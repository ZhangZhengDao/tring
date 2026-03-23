"""
Lightweight Semantic Layer — stock entity relationships.
Maps sectors, correlations, and macro sensitivities for cross-stock analysis.
"""

# A-stock sector mapping (top stocks by sector)
SECTOR_MAP = {
    "白酒": ["600519", "000858", "000568", "603369", "002304"],
    "银行": ["601398", "601939", "601288", "600036", "000001"],
    "保险": ["601318", "601601", "601628", "601336"],
    "券商": ["601211", "600030", "601688", "000776", "600999"],
    "地产": ["000002", "001979", "600048", "000069"],
    "新能源": ["300750", "002594", "601012", "300274", "688005"],
    "光伏": ["601012", "002459", "600438", "688599"],
    "半导体": ["688981", "002371", "603501", "688008", "002049"],
    "消费电子": ["002475", "600584", "603160", "002241"],
    "医药": ["600276", "000538", "300760", "600196", "002007"],
    "通信": ["600941", "601728", "000063", "600050"],
    "互联网": ["002502", "300059", "002555"],
    "军工": ["600893", "000768", "600760", "002414"],
    "钢铁": ["600019", "000709", "600010"],
    "有色": ["601899", "603799", "002460", "603993"],
    "煤炭": ["601088", "600188", "601898"],
    "电力": ["600900", "600886", "601985", "600025"],
    "汽车": ["600104", "002594", "601238", "000625"],
    "家电": ["000651", "000333", "002032", "600690"],
    "食品": ["600887", "002714", "603288", "002557"],
}

# Macro sensitivity: which factors affect which sectors
MACRO_SENSITIVITY = {
    "利率上升": {"negative": ["地产", "银行(净息差短期承压)"], "positive": ["保险"]},
    "利率下降": {"positive": ["地产", "新能源", "半导体"], "negative": ["银行"]},
    "人民币贬值": {"positive": ["家电", "汽车(出口)"], "negative": ["航空"]},
    "油价上涨": {"negative": ["汽车", "消费"], "positive": ["煤炭", "有色"]},
    "5G/AI政策": {"positive": ["通信", "半导体", "互联网"]},
    "消费刺激": {"positive": ["白酒", "食品", "家电", "汽车"]},
    "碳中和": {"positive": ["新能源", "光伏", "电力"], "negative": ["钢铁", "煤炭"]},
}

# Index membership (simplified)
INDEX_MEMBERSHIP = {
    "上证50": ["600519", "601398", "601318", "600036", "600941", "601088", "600900"],
    "沪深300": ["600519", "000858", "300750", "601398", "601318", "000001", "600036", "600941"],
    "创业板50": ["300750", "300760", "300274", "300059"],
}


def get_stock_sector(stock_code: str) -> str | None:
    """Find which sector a stock belongs to."""
    code = stock_code.split(".")[0]
    for sector, codes in SECTOR_MAP.items():
        if code in codes:
            return sector
    return None


def get_sector_peers(stock_code: str) -> list[str]:
    """Get peer stocks in the same sector."""
    code = stock_code.split(".")[0]
    for sector, codes in SECTOR_MAP.items():
        if code in codes:
            return [c for c in codes if c != code]
    return []


def get_stock_indexes(stock_code: str) -> list[str]:
    """Get which major indexes a stock belongs to."""
    code = stock_code.split(".")[0]
    return [idx for idx, members in INDEX_MEMBERSHIP.items() if code in members]


def get_macro_impact(stock_code: str) -> list[dict]:
    """Get macro factors that could impact this stock's sector."""
    sector = get_stock_sector(stock_code)
    if not sector:
        return []
    impacts = []
    for factor, effects in MACRO_SENSITIVITY.items():
        for direction in ("positive", "negative"):
            for affected in effects.get(direction, []):
                # Match sector name (may have notes in parentheses)
                if sector in affected or affected.startswith(sector):
                    impacts.append({
                        "factor": factor,
                        "direction": direction,
                        "note": affected if "(" in affected else None,
                    })
    return impacts


def get_correlation_context(stock_code: str) -> dict:
    """Build full semantic context for a stock."""
    sector = get_stock_sector(stock_code)
    peers = get_sector_peers(stock_code)
    indexes = get_stock_indexes(stock_code)
    macro = get_macro_impact(stock_code)

    return {
        "sector": sector,
        "peers": peers[:4],  # Top 4 peers
        "indexes": indexes,
        "macro_sensitivities": macro,
    }


def find_portfolio_correlations(holdings: list[dict]) -> list[dict]:
    """Detect correlated positions in a portfolio.
    Returns list of correlation warnings.
    """
    sector_groups: dict[str, list] = {}
    for h in holdings:
        sector = get_stock_sector(h.get("code", h.get("stock_code", "")))
        if sector:
            sector_groups.setdefault(sector, []).append(h)

    warnings = []
    for sector, stocks in sector_groups.items():
        if len(stocks) >= 2:
            total_weight = sum(s.get("weight", 0) for s in stocks)
            names = [s.get("name", s.get("stock_name", "")) for s in stocks]
            warnings.append({
                "type": "sector_correlation",
                "sector": sector,
                "stocks": names,
                "combined_weight": round(total_weight, 1),
                "message": f"{sector}板块持有 {len(stocks)} 只({', '.join(names)})，合计仓位 {total_weight:.0f}%，相关性较高",
            })

    return warnings
