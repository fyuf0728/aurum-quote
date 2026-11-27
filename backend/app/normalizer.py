import re
from dataclasses import dataclass


@dataclass(frozen=True)
class NormalizedSymbol:
    symbol: str
    exchange: str
    market: str
    currency: str


_ALLOWED_PATTERN = re.compile(r"^[A-Z0-9._-]{1,16}$")


def normalize_symbol(raw: str) -> NormalizedSymbol:
    """
    Normalize multi-market stock ticker inputs into canonical Xueqiu-inspired symbols.
    Examples:
      - '600519', 'sh600519', '600519.SS' -> SH600519 (SSE, CN, CNY)
      - '399001', 'sz399001', '000001.SZ' -> SZ399001 / SZ000001 (SZSE, CN, CNY)
      - '830799', 'bj830799'              -> BJ830799 (BSE, CN, CNY)
      - '00700.HK', '700.hk', 'HK00700'   -> HK00700 (HKEX, HK, HKD)
      - 'aapl', 'USAAPL', 'AAPL.US'       -> AAPL (NASDAQ, US, USD)
    """
    cleaned = (raw or "").strip().upper().replace(" ", "")
    if not cleaned:
        raise ValueError("Stock symbol cannot be empty.")
    if not _ALLOWED_PATTERN.match(cleaned):
        raise ValueError("Invalid symbol format. Use 1-16 letters, digits, '.', '_' or '-'.")

    # Explicit suffix handling
    if cleaned.endswith(".SS") or cleaned.endswith(".SH"):
        core = cleaned.rsplit(".", 1)[0]
        return NormalizedSymbol(f"SH{core}", "SSE", "CN", "CNY")
    if cleaned.endswith(".SZ"):
        core = cleaned.rsplit(".", 1)[0]
        return NormalizedSymbol(f"SZ{core}", "SZSE", "CN", "CNY")
    if cleaned.endswith(".BJ"):
        core = cleaned.rsplit(".", 1)[0]
        return NormalizedSymbol(f"BJ{core}", "BSE", "CN", "CNY")
    if cleaned.endswith(".HK"):
        core = cleaned.rsplit(".", 1)[0].zfill(5)
        return NormalizedSymbol(f"HK{core}", "HKEX", "HK", "HKD")
    if cleaned.endswith(".US"):
        core = cleaned.rsplit(".", 1)[0]
        return NormalizedSymbol(core, "NASDAQ", "US", "USD")

    # Explicit prefix handling
    if cleaned.startswith("SH") and len(cleaned) == 8 and cleaned[2:].isdigit():
        return NormalizedSymbol(cleaned, "SSE", "CN", "CNY")
    if cleaned.startswith("SZ") and len(cleaned) == 8 and cleaned[2:].isdigit():
        return NormalizedSymbol(cleaned, "SZSE", "CN", "CNY")
    if cleaned.startswith("BJ") and len(cleaned) == 8 and cleaned[2:].isdigit():
        return NormalizedSymbol(cleaned, "BSE", "CN", "CNY")
    if cleaned.startswith("HK") and cleaned[2:].isdigit():
        return NormalizedSymbol(f"HK{cleaned[2:].zfill(5)}", "HKEX", "HK", "HKD")
    if cleaned.startswith("US") and len(cleaned) > 2 and cleaned[2:].isalpha():
        return NormalizedSymbol(cleaned[2:], "NASDAQ", "US", "USD")

    # Bare digits heuristic (A-share & HK-share)
    if cleaned.isdigit():
        if len(cleaned) == 6:
            if cleaned.startswith(("6", "5")):
                return NormalizedSymbol(f"SH{cleaned}", "SSE", "CN", "CNY")
            if cleaned.startswith(("0", "3", "1", "2")):
                return NormalizedSymbol(f"SZ{cleaned}", "SZSE", "CN", "CNY")
            if cleaned.startswith(("4", "8", "9")):
                return NormalizedSymbol(f"BJ{cleaned}", "BSE", "CN", "CNY")
        if 1 <= len(cleaned) <= 5:
            return NormalizedSymbol(f"HK{cleaned.zfill(5)}", "HKEX", "HK", "HKD")

    # Default: US / Global equity ticker
    return NormalizedSymbol(cleaned, "NASDAQ", "US", "USD")
