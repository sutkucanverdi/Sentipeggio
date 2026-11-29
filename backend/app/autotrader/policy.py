"""When a trade idea may go straight to the exchange and when the user must approve it."""

from dataclasses import dataclass
from decimal import Decimal

from app.models import RiskProfile

APPROVAL_MODES = ("auto", "always", "threshold")


@dataclass(frozen=True, slots=True)
class ApprovalVerdict:
    needs_approval: bool
    reason: str  # short code kept on the decision row


def estimated_margin(equity: Decimal | None, profile: RiskProfile) -> Decimal | None:
    """Margin the risk engine would put on the trade: equity x capital share per trade."""
    if equity is None or equity <= 0:
        return None
    return (Decimal(equity) * Decimal(profile.max_capital_per_trade)).quantize(Decimal("0.01"))


def approval_verdict(
    profile: RiskProfile, leverage: int, margin: Decimal | None
) -> ApprovalVerdict:
    mode = profile.approval_mode
    if mode == "auto":
        return ApprovalVerdict(False, "auto")
    if mode == "threshold":
        if leverage > profile.approval_above_leverage:
            return ApprovalVerdict(True, "leverage_above_limit")
        if margin is None:
            # Without a margin estimate the size is unknown: ask rather than guess.
            return ApprovalVerdict(True, "margin_unknown")
        if margin > Decimal(profile.approval_above_margin_usd):
            return ApprovalVerdict(True, "margin_above_limit")
        return ApprovalVerdict(False, "within_limits")
    # "always" and anything unexpected: ask.
    return ApprovalVerdict(True, "always")
