"""Crypto headlines from public RSS feeds, with no API key.

Feeds are fetched at most once per cache window and parsed defensively: documents that
declare a DOCTYPE or entities are refused (no entity expansion), bodies are capped, and
only http(s) links are kept so the panel never renders a script link.
"""

import html
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx

DEFAULT_FEEDS: tuple[str, ...] = (
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "https://cointelegraph.com/rss",
    "https://decrypt.co/feed",
)
MAX_FEED_BYTES = 2_000_000

COIN_PATTERNS: dict[str, re.Pattern[str]] = {
    "BTC": re.compile(r"\b(bitcoin|btc)\b", re.IGNORECASE),
    "ETH": re.compile(r"\b(ethereum|ether|eth)\b", re.IGNORECASE),
    "SOL": re.compile(r"\b(solana|sol)\b", re.IGNORECASE),
}

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_ATOM = "{http://www.w3.org/2005/Atom}"


class FeedError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class NewsItem:
    title: str
    link: str | None
    source: str
    published_at: datetime | None
    summary: str


def _clean(text: str | None, limit: int) -> str:
    if not text:
        return ""
    # Decode before stripping, then repeat for doubly encoded feed markup.
    plain = _TAG.sub(" ", html.unescape(text))
    plain = _SPACE.sub(" ", _TAG.sub(" ", html.unescape(plain))).strip()
    return plain if len(plain) <= limit else plain[: limit - 1].rstrip() + "…"


def _safe_link(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    parsed = urlparse(value)
    return value if parsed.scheme in {"http", "https"} and parsed.netloc else None


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_feed(body: bytes, source: str) -> list[NewsItem]:
    if len(body) > MAX_FEED_BYTES:
        raise FeedError("feed too large")
    lowered = body.lower()
    if b"<!doctype" in lowered or b"<!entity" in lowered:
        raise FeedError("feed declares a DOCTYPE or entities")
    try:
        # Safe without defusedxml: with no DTD there is nothing to expand, and
        # ElementTree never fetches external resources.
        root = ET.fromstring(body)  # noqa: S314
    except ET.ParseError as exc:
        raise FeedError("feed is not valid XML") from exc
    items: list[NewsItem] = []
    for node in root.iter("item"):
        title = _clean(node.findtext("title"), 200)
        if title:
            items.append(
                NewsItem(
                    title=title,
                    link=_safe_link(node.findtext("link")),
                    source=source,
                    published_at=_date(node.findtext("pubDate")),
                    summary=_clean(node.findtext("description"), 400),
                )
            )
    for node in root.iter(f"{_ATOM}entry"):
        title = _clean(node.findtext(f"{_ATOM}title"), 200)
        link = node.find(f"{_ATOM}link")
        if title:
            items.append(
                NewsItem(
                    title=title,
                    link=_safe_link(link.get("href") if link is not None else None),
                    source=source,
                    published_at=_date(
                        node.findtext(f"{_ATOM}updated") or node.findtext(f"{_ATOM}published")
                    ),
                    summary=_clean(node.findtext(f"{_ATOM}summary"), 400),
                )
            )
    return items


def mentions(symbol: str, item: NewsItem) -> bool:
    pattern = COIN_PATTERNS.get(symbol.upper())
    return bool(pattern and (pattern.search(item.title) or pattern.search(item.summary)))


class NewsFeed:
    def __init__(
        self,
        feeds: tuple[str, ...] = DEFAULT_FEEDS,
        transport: httpx.AsyncBaseTransport | None = None,
        cache_seconds: float = 600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._feeds = feeds
        self._transport = transport
        self._cache_seconds = cache_seconds
        self._clock = clock
        self._cached: tuple[float, list[NewsItem]] | None = None
        self.last_errors: list[str] = []

    async def _fetch_all(self) -> list[NewsItem]:
        items: list[NewsItem] = []
        errors: list[str] = []
        async with httpx.AsyncClient(
            timeout=10,
            transport=self._transport,
            follow_redirects=True,
            headers={"user-agent": "sentipeggio"},
        ) as client:
            for url in self._feeds:
                source = urlparse(url).netloc.removeprefix("www.")
                try:
                    response = await client.get(url)
                    response.raise_for_status()
                    items += parse_feed(response.content, source)
                except (httpx.HTTPError, FeedError) as exc:
                    errors.append(f"{source}: {type(exc).__name__}")
        self.last_errors = errors
        return items

    async def all_items(self) -> list[NewsItem]:
        if self._cached and self._clock() - self._cached[0] < self._cache_seconds:
            return self._cached[1]
        items = await self._fetch_all()
        # An empty answer (all feeds down) is cached too, so a dead feed is not hammered.
        self._cached = (self._clock(), items)
        return items

    async def latest(
        self, symbol: str, hours: int = 48, limit: int = 12, now: datetime | None = None
    ) -> list[NewsItem]:
        now = now or datetime.now(UTC)
        since = now - timedelta(hours=hours)
        seen: set[str] = set()
        picked: list[NewsItem] = []
        for item in await self.all_items():
            if not mentions(symbol, item):
                continue
            if item.published_at is not None and item.published_at < since:
                continue
            key = item.title.lower()
            if key in seen:
                continue
            seen.add(key)
            picked.append(item)
        picked.sort(key=lambda item: item.published_at or since, reverse=True)
        return picked[:limit]
