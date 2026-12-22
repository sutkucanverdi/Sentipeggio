"""Public crypto news sources: RSS feeds, Binance announcements and CryptoPanic.

Every source is fetched on its own; one that fails (timeout, HTTP error, broken body)
is recorded in its health entry and never stops the others. Logs name only the host:
the CryptoPanic token travels in the query string, so a URL must never reach a log line
or an error message kept here.
"""

import asyncio
import json
import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol
from urllib.parse import urlparse

import httpx

from app.core.config import Settings, quiet_http_client_logs
from app.intelligence.news import (
    MAX_FEED_BYTES,
    _clean,
    _date,
    _safe_link,
    parse_feed,
)

logger = logging.getLogger(__name__)

SourceKind = Literal["rss", "binance", "cryptopanic"]

USER_AGENT = "sentipeggio-news/1.0"
TIMEOUT_SECONDS = 15
TITLE_LIMIT = 280
SUMMARY_LIMIT = 600

# Checked by hand: each returned a parsable RSS feed with items from the last two days.
BUILTIN_FEEDS: tuple[str, ...] = (
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "https://cointelegraph.com/rss",
    "https://decrypt.co/feed",
    "https://www.theblock.co/rss.xml",
    "https://bitcoinmagazine.com/feed",
    "https://cryptoslate.com/feed/",
    "https://beincrypto.com/feed/",
    "https://u.today/rss",
    "https://cryptopotato.com/feed/",
    "https://cryptonews.com/news/feed/",
    "https://www.newsbtc.com/feed/",
    "https://bitcoinist.com/feed/",
    "https://thedefiant.io/feed/",
    # Turkish outlets.
    "https://tr.beincrypto.com/feed/",
    "https://coin-turk.com/feed",
    "https://www.bitcoinsistemi.com/feed/",
    "https://www.coinkolik.com/feed/",
    "https://uzmancoin.com/feed/",
)

BINANCE_LIST_URL = "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query"
BINANCE_ARTICLE_URL = "https://www.binance.com/en/support/announcement/detail/{code}"
BINANCE_CATALOGS: tuple[tuple[int, str], ...] = ((48, "listings"), (161, "delistings"))

CRYPTOPANIC_URL = "https://cryptopanic.com/api/developer/v2/posts/"


# A source that keeps failing is asked less and less often, up to this long apart.
MAX_BACKOFF = timedelta(hours=2)
# "Too many requests" and "forbidden" mean the site wants fewer calls, so wait longer.
REFUSED_BACKOFF = timedelta(minutes=15)
FAILURE_BACKOFF = timedelta(minutes=1)


class SourceError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class RawArticle:
    """One item as a source delivered it, before de-duplication and analysis."""

    source: str
    title: str
    url: str | None
    summary: str
    published_at: datetime | None
    # Tickers the source itself names (Binance titles, CryptoPanic instruments).
    coin_hints: tuple[str, ...] = ()


class NewsSource(Protocol):
    name: str
    kind: SourceKind

    async def fetch(self, client: httpx.AsyncClient) -> list[RawArticle]: ...


def _retry_after(response: httpx.Response, now: datetime) -> timedelta | None:
    """What the site itself asks for: seconds or an HTTP date."""
    value = response.headers.get("retry-after", "").strip()
    if value.isdigit():
        return timedelta(seconds=min(int(value), int(MAX_BACKOFF.total_seconds())))
    until = _date(value)
    return until - now if until is not None and until > now else None


def backoff(exc: Exception, failures: int, now: datetime) -> timedelta:
    """How long to leave a source alone after its ``failures``-th failure in a row."""
    base = FAILURE_BACKOFF
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (403, 429):
        base = max(REFUSED_BACKOFF, _retry_after(exc.response, now) or REFUSED_BACKOFF)
    return min(base * 2 ** min(failures - 1, 10), MAX_BACKOFF)


def host_of(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _canonical_feed(url: str) -> str:
    parsed = urlparse(url.strip())
    return f"{parsed.netloc.lower().removeprefix('www.')}{parsed.path.rstrip('/')}"


async def _get(client: httpx.AsyncClient, url: str, params: dict | None = None) -> bytes:
    response = await client.get(url, params=params)
    response.raise_for_status()
    if len(response.content) > MAX_FEED_BYTES:
        raise SourceError("response too large")
    return response.content


# --- RSS ------------------------------------------------------------------------------
class RssSource:
    kind: SourceKind = "rss"

    def __init__(self, url: str) -> None:
        self.url = url
        self.name = host_of(url)

    async def fetch(self, client: httpx.AsyncClient) -> list[RawArticle]:
        body = await _get(client, self.url)
        return [
            RawArticle(
                source=self.name,
                title=item.title,
                url=item.link,
                summary=item.summary,
                published_at=item.published_at,
            )
            for item in parse_feed(body, self.name)
        ]


# --- Binance announcements ------------------------------------------------------------
_PAREN_TICKER = re.compile(r"\(([A-Z][A-Z0-9]{1,11})\)")
_PAIR_TICKER = re.compile(r"(?<![A-Za-z0-9])([A-Z0-9]{2,12}?)(?:USDT|USDC|FDUSD)(?![A-Za-z0-9])")
_LIST_SEGMENT = re.compile(
    r"\b(?:Will\s+(?:Delist|Remove|List|Add)|Delists?|Removes?)\s+(.+?)(?:\s+on\s+\d|\s*\(\d|$)"
)
_PLAIN_TICKER = re.compile(r"^[A-Z][A-Z0-9]{1,11}$")
NOT_TICKERS = frozenset(
    {
        "USD", "USDT", "USDC", "FDUSD", "BUSD", "EUR", "TRY", "BRL", "UAH", "ARS", "JPY",
        "GBP", "AUD", "ZAR", "PLN", "RON", "CZK", "NGN", "MXN", "COP", "IDR", "RUB", "KZT",
        "PERP", "NFT", "ETF", "AI", "API", "TRADFI", "SPOT", "BINANCE", "ALPHA", "UTC",
        "FUTURES", "MARGIN", "AND", "ON", "THE", "OF", "VIP", "APR", "APY",
    }
)  # fmt: skip


def binance_tickers(title: str) -> tuple[str, ...]:
    """Tickers a Binance announcement title names, e.g. "Will Delist EPIC, QUICK on ..."."""
    found: list[str] = []
    found += _PAREN_TICKER.findall(title)
    found += _PAIR_TICKER.findall(title)
    for segment in _LIST_SEGMENT.findall(title):
        for word in re.split(r",|\band\b|&|/", segment):
            # "SLX (SLIMEX)" -> "SLX"; pairs such as "PTBUSDT" were taken above.
            word = word.split("(")[0].strip()
            if _PLAIN_TICKER.match(word) and not _PAIR_TICKER.fullmatch(word):
                found.append(word)
    ordered: list[str] = []
    for ticker in found:
        if ticker not in NOT_TICKERS and ticker not in ordered:
            ordered.append(ticker)
    return tuple(ordered[:10])


class BinanceAnnouncements:
    kind: SourceKind = "binance"

    def __init__(self, catalog_id: int, label: str, page_size: int = 20) -> None:
        self.catalog_id = catalog_id
        self.name = f"binance-{label}"
        self.page_size = page_size

    async def fetch(self, client: httpx.AsyncClient) -> list[RawArticle]:
        body = await _get(
            client,
            BINANCE_LIST_URL,
            params={
                "type": 1,
                "catalogId": self.catalog_id,
                "pageNo": 1,
                "pageSize": self.page_size,
            },
        )
        # The CDN answers bot checks with 202 and an empty body: that is a failure too.
        try:
            payload = json.loads(body)
            catalogs = payload["data"]["catalogs"]
        except (ValueError, KeyError, TypeError) as exc:
            raise SourceError("unexpected Binance response") from exc
        items: list[RawArticle] = []
        for catalog in catalogs if isinstance(catalogs, list) else []:
            label = _clean(str(catalog.get("catalogName") or ""), 80)
            for article in catalog.get("articles") or []:
                title = _clean(str(article.get("title") or ""), TITLE_LIMIT)
                code = str(article.get("code") or "")
                if not title:
                    continue
                released = article.get("releaseDate")
                published = (
                    datetime.fromtimestamp(released / 1000, tz=UTC)
                    if isinstance(released, int | float)
                    else None
                )
                items.append(
                    RawArticle(
                        source="binance",
                        title=title,
                        url=BINANCE_ARTICLE_URL.format(code=code)
                        if re.fullmatch(r"[0-9a-f]{16,64}", code)
                        else None,
                        summary=f"Binance duyurusu: {label}" if label else "Binance duyurusu",
                        published_at=published,
                        coin_hints=binance_tickers(title),
                    )
                )
        return items


# --- CryptoPanic ----------------------------------------------------------------------
_SYMBOL = re.compile(r"^[A-Z0-9]{1,15}$")


class CryptoPanicSource:
    """CryptoPanic developer API v2. The token is a query parameter; never log the URL."""

    kind: SourceKind = "cryptopanic"
    name = "cryptopanic"

    def __init__(self, token: str) -> None:
        self._token = token
        # httpx logs every request URL at INFO; this URL carries the token.
        quiet_http_client_logs()

    def __repr__(self) -> str:  # keeps the token out of reprs and tracebacks of locals
        return "CryptoPanicSource()"

    async def fetch(self, client: httpx.AsyncClient) -> list[RawArticle]:
        body = await _get(
            client, CRYPTOPANIC_URL, params={"auth_token": self._token, "public": "true"}
        )
        try:
            results = json.loads(body)["results"]
        except (ValueError, KeyError, TypeError) as exc:
            raise SourceError("unexpected CryptoPanic response") from exc
        items: list[RawArticle] = []
        for post in results if isinstance(results, list) else []:
            if not isinstance(post, dict):
                continue
            title = _clean(str(post.get("title") or ""), TITLE_LIMIT)
            if not title:
                continue
            source = post.get("source") if isinstance(post.get("source"), dict) else {}
            domain = str(source.get("domain") or post.get("domain") or "").lower()
            domain = domain.removeprefix("www.")[:60]
            instruments = post.get("instruments") or post.get("currencies") or []
            hints = tuple(
                str(entry.get("code")).upper()
                for entry in instruments
                if isinstance(entry, dict) and _SYMBOL.match(str(entry.get("code") or "").upper())
            )
            items.append(
                RawArticle(
                    source=f"cryptopanic:{domain}" if domain else "cryptopanic",
                    title=title,
                    url=_safe_link(post.get("original_url")) or _safe_link(post.get("url")),
                    summary=_clean(str(post.get("description") or ""), SUMMARY_LIMIT),
                    published_at=_date(post.get("published_at") or post.get("created_at")),
                    coin_hints=hints[:10],
                )
            )
        return items


# --- registry and health --------------------------------------------------------------
@dataclass(slots=True)
class SourceHealth:
    name: str
    kind: SourceKind
    enabled: bool = True
    last_ok_at: datetime | None = None
    last_error: str | None = None
    items_24h: int = 0
    failures: int = 0
    retry_at: datetime | None = None

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "kind": self.kind,
            "enabled": self.enabled,
            "last_ok_at": self.last_ok_at,
            "last_error": self.last_error,
            "items_24h": self.items_24h,
        }


@dataclass(slots=True)
class SourceRegistry:
    sources: list[NewsSource]
    transport: httpx.AsyncBaseTransport | None = None
    # Sources that exist but are switched off (e.g. CryptoPanic with no key).
    disabled: list[tuple[str, SourceKind]] = field(default_factory=list)
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    health: dict[str, SourceHealth] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for source in self.sources:
            self.health.setdefault(source.name, SourceHealth(source.name, source.kind))
        for name, kind in self.disabled:
            self.health.setdefault(name, SourceHealth(name, kind, enabled=False))

    def describe(self) -> list[dict]:
        return [entry.as_dict() for entry in self.health.values()]

    async def _fetch_one(self, client: httpx.AsyncClient, source: NewsSource) -> list[RawArticle]:
        entry = self.health[source.name]
        if entry.retry_at is not None and self.clock() < entry.retry_at:
            return []
        try:
            items = await source.fetch(client)
        except Exception as exc:  # one broken source must never stop the others
            now = self.clock()
            entry.failures += 1
            wait = backoff(exc, entry.failures, now)
            entry.retry_at = now + wait
            entry.last_error = type(exc).__name__
            if isinstance(exc, httpx.HTTPStatusError):
                entry.last_error = f"HTTP {exc.response.status_code}"
            # Never the message: httpx error messages contain the full URL.
            logger.warning(
                "news source %s failed: %s; next try in %d min",
                source.name,
                entry.last_error,
                wait.total_seconds() // 60,
            )
            return []
        now = self.clock()
        entry.last_ok_at = now
        entry.last_error = None
        entry.failures = 0
        entry.retry_at = None
        since = now - timedelta(hours=24)
        entry.items_24h = sum(
            1 for item in items if item.published_at is not None and item.published_at >= since
        )
        return items

    async def fetch_all(self) -> list[RawArticle]:
        if not self.sources:
            return []
        async with httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            transport=self.transport,
            follow_redirects=True,
            headers={"user-agent": USER_AGENT, "accept": "*/*"},
        ) as client:
            batches = await asyncio.gather(
                *(self._fetch_one(client, source) for source in self.sources)
            )
        return [item for batch in batches for item in batch]


def rss_urls(settings: Settings) -> list[str]:
    """Feeds from NEWS_FEEDS plus the built-in list, each once."""
    builtin: Iterable[str] = BUILTIN_FEEDS if settings.public_market_data else ()
    seen: set[str] = set()
    urls: list[str] = []
    for url in (*settings.news_feed_list, *builtin):
        parsed = urlparse(url)
        key = _canonical_feed(url)
        if parsed.scheme in {"http", "https"} and parsed.netloc and key not in seen:
            seen.add(key)
            urls.append(url.strip())
    return urls


def build_registry(
    settings: Settings, transport: httpx.AsyncBaseTransport | None = None
) -> SourceRegistry:
    """Keyless public sources follow PUBLIC_MARKET_DATA (off in tests); CryptoPanic needs a key.

    Feeds listed in NEWS_FEEDS are always used.
    """
    sources: list[NewsSource] = [RssSource(url) for url in rss_urls(settings)]
    disabled: list[tuple[str, SourceKind]] = []
    for catalog_id, label in BINANCE_CATALOGS:
        if settings.public_market_data:
            sources.append(BinanceAnnouncements(catalog_id, label))
        else:
            disabled.append((f"binance-{label}", "binance"))
    if settings.cryptopanic_api_key:
        sources.append(CryptoPanicSource(settings.cryptopanic_api_key))
    else:
        disabled.append(("cryptopanic", "cryptopanic"))
    # Two feeds on the same host would share one health entry; keep the first.
    unique: dict[str, NewsSource] = {}
    for source in sources:
        unique.setdefault(source.name, source)
    return SourceRegistry(list(unique.values()), transport=transport, disabled=disabled)
