"""Read-only connectors that turn public data into raw events."""

import logging
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

import httpx

from app.intelligence.detectors import DaoEvent, UnlockEvent
from app.models.enums import ProposalState

logger = logging.getLogger(__name__)

_FOR_CHOICES = {"for", "yes", "approve", "yae", "in favor"}
_CATEGORY_KEYWORDS = {
    "buyback": ("buyback", "buy back", "repurchase"),
    "revenue_share": ("revenue shar", "fee shar", "staker rewards", "distribute fees"),
    "fee_switch": ("fee switch",),
    "token_burn": ("burn",),
}

SNAPSHOT_QUERY = """
query Proposals($space: String!, $first: Int!) {
  proposals(first: $first, where: {space_in: [$space], state: "closed"},
            orderBy: "end", orderDirection: desc) {
    id title body choices scores scores_total quorum state end link
  }
}
"""


def classify_proposal(title: str, body: str = "") -> str:
    haystack = f"{title} {body}".lower()
    for category, keywords in _CATEGORY_KEYWORDS.items():
        if any(keyword in haystack for keyword in keywords):
            return category
    return "other"


def parse_snapshot_proposal(token_symbol: str, row: dict) -> DaoEvent | None:
    """Return None for votes that have no For/Against outcome to measure."""
    choices = [str(choice).strip().lower() for choice in row.get("choices") or []]
    scores = row.get("scores") or []
    total = row.get("scores_total") or 0
    for_index = next((i for i, choice in enumerate(choices) if choice in _FOR_CHOICES), None)
    if for_index is None or for_index >= len(scores) or not total:
        return None

    approval = Decimal(str(scores[for_index])) / Decimal(str(total))
    quorum = row.get("quorum") or 0
    passed = approval > Decimal("0.5") and scores.index(max(scores)) == for_index
    return DaoEvent(
        token_symbol=token_symbol,
        source="snapshot",
        proposal_id=str(row["id"]),
        title=str(row.get("title") or "")[:280],
        state=ProposalState.PASSED if passed else ProposalState.REJECTED,
        approval_ratio=approval,
        category=classify_proposal(str(row.get("title") or ""), str(row.get("body") or "")),
        quorum_met=total >= quorum,
    )


class SnapshotSource:
    def __init__(self, url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.url = url
        self._client = httpx.AsyncClient(timeout=20, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch(self, token_symbol: str, space: str, first: int = 20) -> list[DaoEvent]:
        response = await self._client.post(
            self.url,
            json={"query": SNAPSHOT_QUERY, "variables": {"space": space, "first": first}},
        )
        response.raise_for_status()
        rows = response.json().get("data", {}).get("proposals") or []
        parsed = (parse_snapshot_proposal(token_symbol, row) for row in rows)
        return [event for event in parsed if event is not None]


class DefiLlamaUnlockSource:
    """Emission schedules. Needs a paid DefiLlama key; without one it yields nothing."""

    def __init__(
        self, base_url: str, api_key: str, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._client = httpx.AsyncClient(timeout=20, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch(
        self,
        token_symbol: str,
        slug: str,
        price_usd: Decimal,
        now: datetime | None = None,
        market_cap_usd: Decimal | None = None,
    ) -> list[UnlockEvent]:
        if not self.api_key:
            logger.info("DEFILLAMA_API_KEY not set; skipping unlock data for %s", token_symbol)
            return []
        # The key is part of the URL path, and httpx puts the URL into its error messages,
        # so failures are re-raised without the original exception attached.
        try:
            response = await self._client.get(
                f"{self.base_url}/{self.api_key}/api/emission/{slug}"
            )
        except httpx.HTTPError as exc:
            raise httpx.HTTPError(
                f"DefiLlama emission request failed: {type(exc).__name__}"
            ) from None
        if response.status_code in (401, 402, 403):
            logger.warning("DefiLlama refused the emission request: %s", response.status_code)
            return []
        if not response.is_success:
            raise httpx.HTTPError(
                f"DefiLlama emission request failed: HTTP {response.status_code}"
            )
        return self.parse(
            response.json(), token_symbol, price_usd, now or datetime.now(UTC), market_cap_usd
        )

    @staticmethod
    def parse(
        payload: dict,
        token_symbol: str,
        price_usd: Decimal,
        now: datetime,
        market_cap_usd: Decimal | None = None,
    ) -> list[UnlockEvent]:
        events: list[UnlockEvent] = []
        for row in (payload.get("metadata") or {}).get("events") or []:
            try:
                unlock_at = datetime.fromtimestamp(int(row["timestamp"]), UTC)
                tokens = sum(Decimal(str(amount)) for amount in row.get("noOfTokens") or [])
            except (KeyError, TypeError, ValueError, InvalidOperation):
                continue
            if unlock_at < now or tokens <= 0:
                continue
            events.append(
                UnlockEvent(
                    token_symbol=token_symbol,
                    source="defillama",
                    observed_at=now,
                    unlock_at=unlock_at,
                    value_usd=tokens * price_usd,
                    category=str(row.get("category") or "unknown").lower(),
                    market_cap_usd=market_cap_usd,
                )
            )
        return events
