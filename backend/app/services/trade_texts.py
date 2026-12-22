"""Plain-Turkish texts for the notifications about trades."""

from decimal import Decimal

_CLOSED_BY = {
    "stop_loss": "zarar durdur çalıştı",
    "take_profit": "kâr al çalıştı",
    "kill_switch": "acil durdurma",
    "manual": "siz kapattınız",
}
_DIRECTION = {"long": "yükseliş (long)", "short": "düşüş (short)"}


def tr_number(text: str) -> str:
    """1,234.50 -> 1.234,50"""
    return text.replace(",", "_").replace(".", ",").replace("_", ".")


def tr_result(value: Decimal) -> str:
    """12.5 -> "$12,50 kâr", -3 -> "$3,00 zarar"."""
    amount = "$" + tr_number(f"{abs(value):,.2f}")
    if amount == "$0,00":
        return "sonuç $0,00"
    return f"{amount} {'kâr' if value > 0 else 'zarar'}"


def opened(symbol: str, direction: str) -> str:
    return f"{symbol}: {_DIRECTION.get(direction, direction)} işlemi açıldı."


def closed(symbol: str, reason: str | None, result: Decimal) -> str:
    why = _CLOSED_BY.get(reason or "")
    note = f" ({why})" if why else ""
    return f"{symbol} işlemi kapandı{note}: {tr_result(result)}."


def reduced(symbol: str, fraction: Decimal, result: Decimal) -> str:
    share = f"%{fraction * 100:.0f}"
    return f"{symbol} işleminin {share} kadarı kapatıldı: şimdiye kadar {tr_result(result)}."


def entry_failed(symbol: str, still_open: bool) -> str:
    if still_open:
        return (
            f"{symbol}: işlem açıldı ama zarar durdur emri konamadı ve pozisyon kapatılamadı. "
            "Borsadan hemen elle kapatın. Yeni işlemler durduruldu."
        )
    return f"{symbol}: koruma emirleri konamadığı için işlem açılır açılmaz kapatıldı."


def stopped(closed_symbols: list[str], failed: list[str]) -> str:
    text = f"Acil durdurma çalıştı. Kapatılan: {', '.join(closed_symbols) or 'yok'}."
    if failed:
        text += f" Kapatılamayan, borsadan elle kapatın: {', '.join(failed)}."
    return text
