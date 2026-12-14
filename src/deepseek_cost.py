"""Display-only estimates from observed DeepSeek token counts. Never authorize spend."""

from datetime import datetime, timedelta, timezone

# https://api-docs.deepseek.com/zh-cn/quick_start/pricing/ (2026-12-14)
# Off-peak fen per million tokens: cache hit, miss, output. Peak is double.
_FLASH = (2, 100, 400)
_RATES = {
    "deepseek-flash": _FLASH,
    "deepseek-v4-flash": _FLASH,
    "deepseek-v4-flash-vision-exp": _FLASH,
    "deepseek-v4-pro": (15, 450, 1350),
}
_BEIJING = timezone(timedelta(hours=8))
# Published State Council breaks, inclusive MMDD. Weekends are always off-peak.
# https://www.beijing.gov.cn/cs/gncs/zcwj/202603/t20260327_4568275.html
# https://www.gov.cn/zhengce/content/202611/content_7085101.htm
_BREAKS = {
    2026: ((101, 103), (215, 223), (404, 406), (501, 505), (619, 621), (925, 927), (1001, 1007)),
    2027: ((101, 103), (205, 213), (403, 405), (501, 505), (609, 609), (915, 915), (1001, 1007)),
}


def is_peak(when: datetime) -> bool:
    local = when.astimezone(_BEIJING)
    day = local.month * 100 + local.day
    return (
        local.weekday() < 5
        and (9 <= local.hour < 12 or 14 <= local.hour < 18)
        and not any(a <= day <= b for a, b in _BREAKS.get(local.year, ()))
    )


def estimate_units(model: str, when: datetime, hit: int, miss: int, output: int) -> int | None:
    """Return millionths of a fen. Round only after adding the responses."""
    rates = _RATES.get(model)
    if rates is None or when.tzinfo is None or min(hit, miss, output) < 0:
        return None
    return (hit * rates[0] + miss * rates[1] + output * rates[2]) * (2 if is_peak(when) else 1)
