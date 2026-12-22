"""The words people get on Telegram about their trades."""

from decimal import Decimal as D

import pytest

from app.services import trade_texts


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (D("1234.5"), "$1.234,50 kâr"),
        (D("-3"), "$3,00 zarar"),
        (D("0.001"), "sonuç $0,00"),
        (D(0), "sonuç $0,00"),
    ],
)
def test_result(value, text):
    assert trade_texts.tr_result(value) == text


def test_closed_says_why():
    assert (
        trade_texts.closed("BTC", "stop_loss", D("-12.4"))
        == "BTC işlemi kapandı (zarar durdur çalıştı): $12,40 zarar."
    )
    assert trade_texts.closed("BTC", None, D(5)) == "BTC işlemi kapandı: $5,00 kâr."


def test_reduced_and_opened():
    assert trade_texts.reduced("ETH", D("0.5"), D(2)).startswith("ETH işleminin %50 kadarı")
    assert trade_texts.opened("ETH", "short") == "ETH: düşüş (short) işlemi açıldı."


def test_an_unprotected_position_asks_for_action():
    assert "hemen elle kapatın" in trade_texts.entry_failed("SOL", still_open=True)
    assert "hemen elle kapatın" not in trade_texts.entry_failed("SOL", still_open=False)


def test_emergency_stop_names_what_is_left():
    assert trade_texts.stopped([], []) == "Acil durdurma çalıştı. Kapatılan: yok."
    assert "Kapatılamayan, borsadan elle kapatın: ETH." in trade_texts.stopped(["BTC"], ["ETH"])
