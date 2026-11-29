"""Stores fetched articles once each, tagged with the coins they are about."""

import hashlib
import logging
import re
import unicodedata
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.models import NewsArticle
from app.news.sources import RawArticle

logger = logging.getLogger(__name__)

MAX_AGE = timedelta(hours=48)
MAX_COINS = 10
_SYMBOL = re.compile(r"^[A-Z0-9]{1,15}$")

# --- de-duplication ---------------------------------------------------------------------
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_SPACE = re.compile(r"\s+")


def normalise_title(title: str) -> str:
    """Lowercase, punctuation stripped, whitespace collapsed: the identity of a story."""
    text = unicodedata.normalize("NFKC", title).casefold()
    text = _PUNCT.sub(" ", text.replace("_", " "))
    return _SPACE.sub(" ", text).strip()


def dedupe_key(title: str) -> str:
    return hashlib.sha256(normalise_title(title).encode("utf-8")).hexdigest()


# --- coin tagging -----------------------------------------------------------------------
# Boundaries that also treat "$", "-" and "/" as separators but never split a word.
_L = r"(?<![A-Za-z0-9])"
_R = r"(?![A-Za-z0-9])"


def _words(*alternatives: str, flags: int = 0) -> re.Pattern[str]:
    return re.compile(_L + "(?:" + "|".join(alternatives) + ")" + _R, flags)


def _pair(symbol: str) -> str:
    # "$SOL", "SOL/USDT", "SOLUSDT", "SOL-USDT"
    return rf"\${symbol}|{symbol}[/-]?(?:USDT|USDC|USD|FDUSD)"


_I = re.IGNORECASE
# Each coin: a case-insensitive pattern for names, and a case-sensitive one for the
# ticker. Tickers that are also English words or other acronyms (DOT, DOGE, TON, LINK
# in lower case) only count as cashtags, trading pairs or with an explicit "coin".
COIN_RULES: dict[str, tuple[re.Pattern[str] | None, re.Pattern[str]]] = {
    "BCH": (_words(r"bitcoin\s+cash", flags=_I), _words("BCH", _pair("BCH"))),
    "BTC": (_words("bitcoins?", "btc", flags=_I), _words("BTC", "XBT", _pair("BTC"))),
    "ETH": (_words("ethereum", "ether", flags=_I), _words("ETH", _pair("ETH"))),
    "SOL": (_words("solana", flags=_I), _words("SOL", _pair("SOL"))),
    "XRP": (_words("xrp", "ripple", flags=_I), _words(_pair("XRP"))),
    "BNB": (_words("bnb", r"binance\s+coin", flags=_I), _words(_pair("BNB"))),
    "DOGE": (_words("dogecoin", flags=_I), _words(_pair("DOGE"), r"DOGE\s+coin")),
    "ADA": (_words("cardano", flags=_I), _words("ADA", _pair("ADA"))),
    "TRX": (_words("tron", flags=_I), _words("TRX", _pair("TRX"))),
    "AVAX": (_words("avax", flags=_I), _words("Avalanche", "AVALANCHE", _pair("AVAX"))),
    "LINK": (_words("chainlink", flags=_I), _words(_pair("LINK"), r"LINK\s+token")),
    "DOT": (_words("polkadot", flags=_I), _words(_pair("DOT"), r"DOT\s+token")),
    "LTC": (_words("litecoin", flags=_I), _words("LTC", _pair("LTC"))),
    "TON": (
        _words("toncoin", r"ton\s+coin", r"ton\s+blockchain", r"the\s+open\s+network", flags=_I),
        _words(_pair("TON"), r"TON\s+(?:token|network|ecosystem)"),
    ),
    "SUI": (None, _words("Sui", "SUI", _pair("SUI"))),
}
# Matched first and blanked out, so "Bitcoin Cash" is not also read as Bitcoin.
_BLANK_FIRST: tuple[str, ...] = ("BCH",)


def tag_coins(title: str, summary: str = "", hints: Iterable[str] = ()) -> list[str]:
    """Symbols the article is about: tickers the source named first, then the text."""
    found: list[str] = []
    for hint in hints:
        symbol = hint.upper().strip()
        if _SYMBOL.match(symbol) and symbol not in found:
            found.append(symbol)
    text = f"{title}\n{summary}"
    for symbol, (names, ticker) in COIN_RULES.items():
        hit = False
        for pattern in (names, ticker):
            if pattern is not None and pattern.search(text):
                hit = True
                if symbol in _BLANK_FIRST:
                    text = pattern.sub(" ", text)
        if hit and symbol not in found:
            found.append(symbol)
    return found[:MAX_COINS]


# --- crypto relevance -------------------------------------------------------------------
# Crypto outlets also publish general markets, tech and AI stories (Nvidia stock, bank
# failures, chip exports). Only stories with a tagged coin or a crypto term are kept.
_CRYPTO_TERMS = re.compile(
    _L
    + "(?:"
    + "|".join(
        (
            r"crypto\w*",
            r"kripto\w*",
            r"\w*coin\w*",  # bitcoin, altcoin, stablecoin, coinbase, "coinler"
            r"token\w*",
            r"blockchain\w*",
            r"blok\s?zincir\w*",
            r"on-?chain",
            r"cross-?chain",
            r"defi",
            r"web3",
            r"nfts?",
            r"daos?",
            r"airdrop\w*",
            r"stak(?:e|ed|es|er|ers|ing)",
            r"validators?",
            r"satoshi",
            r"halving",
            r"mining",
            r"miners?",
            r"madencilik",
            r"wallets?",
            r"cüzdan\w*",
            r"dex",
            r"ethereum",
            r"ether",
            r"solana",
            r"ripple",
            r"xrp",
            r"cardano",
            r"polkadot",
            r"chainlink",
            r"tron",
            r"avalanche",
            r"shiba\s+inu",
            r"tether",
            r"usd[tc]",
            r"binance",
            r"kraken",
            r"bybit",
            r"okx",
            r"bitfinex",
            r"paribu",
            r"btcturk",
            r"hyperliquid",
            r"uniswap",
            r"metamask",
            r"pump\.fun",
            r"ftx",
            r"sbf",
            r"cz",
            r"justin\s+sun",
            r"saylor",
            r"microstrategy",
            r"zcash",
            r"monero",
            r"xmr",
            r"zec",
            r"btc",
            r"eth",
            r"sol",
            r"bnb",
            r"doge",
            r"shib",
            r"pepe",
        )
    )
    + ")"
    + _R,
    re.IGNORECASE,
)


def is_crypto_news(title: str, summary: str | None, coins: Sequence[str]) -> bool:
    """True for a story about crypto: a tagged coin, or a crypto term in the text."""
    if coins:
        return True
    return bool(_CRYPTO_TERMS.search(f"{title}\n{summary or ''}"))


# --- storing ----------------------------------------------------------------------------
def _fresh(raw: RawArticle, now: datetime) -> bool:
    return raw.published_at is None or raw.published_at >= now - MAX_AGE


def _row(raw: RawArticle, key: str, now: datetime) -> NewsArticle:
    published = raw.published_at
    if published is not None and published > now:
        published = now  # a feed clock running ahead must not sort above real news
    return NewsArticle(
        dedupe_key=key,
        source=raw.source[:80],
        title=raw.title[:300],
        url=raw.url if raw.url and len(raw.url) <= 800 else None,
        summary=raw.summary,
        published_at=published,
        fetched_at=now,
        coins=tag_coins(raw.title, raw.summary, raw.coin_hints),
        summary_tr="",
        analysis_model="",
    )


async def store_articles(
    session: AsyncSession, raws: Sequence[RawArticle], now: datetime | None = None
) -> list[NewsArticle]:
    """Adds the new, recent articles and returns them. Older than 48 h or seen: skipped."""
    now = now or utcnow()
    candidates: dict[str, RawArticle] = {}
    for raw in raws:
        if not raw.title.strip() or not _fresh(raw, now):
            continue
        key = dedupe_key(raw.title)
        if key and normalise_title(raw.title):
            candidates.setdefault(key, raw)  # the first outlet to deliver a story keeps it
    if not candidates:
        return []
    existing: set[str] = set()
    keys = list(candidates)
    for start in range(0, len(keys), 500):
        rows = await session.scalars(
            select(NewsArticle.dedupe_key).where(
                NewsArticle.dedupe_key.in_(keys[start : start + 500])
            )
        )
        existing.update(rows.all())
    new = [
        row
        for row in (_row(raw, key, now) for key, raw in candidates.items() if key not in existing)
        if is_crypto_news(row.title, row.summary, row.coins)
    ]
    if not new:
        return []
    session.add_all(new)
    try:
        await session.commit()
        return new
    except IntegrityError:
        # Another worker stored some of them meanwhile: add one by one, skip the clashes.
        await session.rollback()
    stored: list[NewsArticle] = []
    for row in new:
        fresh = _row(
            RawArticle(
                source=row.source,
                title=row.title,
                url=row.url,
                summary=row.summary,
                published_at=row.published_at,
                coin_hints=tuple(row.coins),
            ),
            row.dedupe_key,
            now,
        )
        session.add(fresh)
        try:
            await session.commit()
            stored.append(fresh)
        except IntegrityError:
            await session.rollback()
    return stored
