"""Plain-Turkish texts for decisions and notifications."""

from datetime import datetime

DIRECTION_TR = {
    "long": "yükseliş yönlü (long)",
    "short": "düşüş yönlü (short)",
    "none": "işlem yok",
}

REASON_TR = {
    "kill_switch": "acil durdurma açık",
    "max_positions": "açık işlem sınırına ulaşıldı",
    "daily_loss_limit": "günlük zarar sınırına ulaşıldı",
    "duplicate_position": "bu coinde zaten açık bir işlem var",
    "duplicate": "bu işlem daha önce gönderilmişti",
    "no_exchange_key": "bağlı bir borsa hesabı yok",
    "no_market": "bu coin borsada işlem görmüyor",
    "no_equity": "hesapta kullanılabilir bakiye yok",
    "size_too_small": "işlem borsanın en küçük emir tutarının altında kaldı",
    "leverage_limit": "kaldıraç izin verilen sınırı aşıyor",
    "stop_beyond_liquidation": "zarar durdurma seviyesi tasfiye fiyatının ötesinde kalıyor",
    "live_disabled": "gerçek para ile işlem bu sunucuda kapalı",
    "open_position":"bu coinde zaten açık bir işlem var",
    "pending_approval": "bu coin için onay bekleyen başka bir öneri var",
}


def reason_tr(code: str) -> str:
    return REASON_TR.get(code, f"risk kuralları izin vermedi ({code})" if code else "bilinmiyor")


def _clock(moment: datetime) -> str:
    return moment.strftime("%H:%M UTC")


def executed_message(symbol: str, direction: str, leverage: int, reasoning: str) -> str:
    return (
        f"Otomatik Pilot {symbol} için {DIRECTION_TR[direction]} işlem açtı "
        f"({leverage}x kaldıraç). Zarar durdurma ve kâr al seviyeleri kuruldu. "
        f"Neden: {reasoning}"
    )[:900]


def awaiting_message(
    symbol: str, direction: str, leverage: int, expires_at: datetime, ttl_minutes: int
) -> str:
    return (
        f"Otomatik Pilot {symbol} için {DIRECTION_TR[direction]} bir işlem öneriyor "
        f"({leverage}x kaldıraç). Paneldeki \"Otomatik Pilot\" sayfasından onaylayabilir ya "
        f"da reddedebilirsiniz. Öneri {ttl_minutes} dakika geçerli; {_clock(expires_at)} "
        "sonrasında kendiliğinden iptal olur."
    )


def blocked_message(symbol: str, code: str) -> str:
    return f"Otomatik Pilot {symbol} işlemini açmadı: {reason_tr(code)}."


def failed_message(symbol: str) -> str:
    return (
        f"Otomatik Pilot {symbol} işlemini açmaya çalışırken bir hata oluştu; işlem açılmadı. "
        "Borsa bağlantınızı panelden kontrol edebilirsiniz."
    )


def skipped_reasoning(code: str) -> str:
    return f"İşlem açılmadı: {reason_tr(code)}."
