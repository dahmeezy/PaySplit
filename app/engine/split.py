from dataclasses import dataclass
from datetime import datetime

BASIS_POINTS_TOTAL = 10_000
VALID_KINDS = {"fixed", "percent"}

# Line statuses
ALLOCATED = "allocated"
SKIPPED = "skipped"

# Skip reasons
INSUFFICIENT_FUNDS = "insufficient_funds"
ZERO_AMOUNT = "zero_amount"
KYC_REQUIRED = "kyc_required"
LIMIT_EXCEEDED = "limit_exceeded"

# Overall split statuses
SUCCESSFUL = "successful"
PARTIALLY_COMPLETED = "partially_completed"
FAILED = "failed"
PENDING = "pending"


class SplitError(Exception):
    """Raised when a split cannot be done safely."""


@dataclass(frozen=True)
class Rule:
    rule_id: str
    kind: str  # "fixed" | "percent"
    value: int  # kobo for fixed, basis points for percent
    priority: int  # 1 is highest, 10 is lowest
    created_at: datetime  # breaks ties: earlier rule runs first


@dataclass(frozen=True)
class Line:
    rule_id: str
    priority: int
    requested: int  # kobo the rule asked for
    available: int  # kobo left when this rule's turn came
    allocated: int  # kobo actually given (0 if skipped)
    status: str  # "allocated" | "skipped"
    reason: str | None  # why it was skipped


@dataclass(frozen=True)
class SplitResult:
    income: int
    lines: list[Line]
    total_allocated: int
    remaining: int  # stays in the salary collection account
    status: str


def overall_status(line_statuses: list[str]) -> str:
    """Status of the whole split from the status of each line.
    Line statuses can be "allocated"/"successful", "skipped", "failed" or "pending"."""
    if PENDING in line_statuses:
        return PENDING
    succeeded = sum(1 for s in line_statuses if s in (ALLOCATED, SUCCESSFUL))
    if succeeded == 0:
        return FAILED
    if succeeded == len(line_statuses):
        return SUCCESSFUL
    return PARTIALLY_COMPLETED


def split(
    income: int,
    rules: list[Rule],
    blocked_rule_ids: frozenset[str] = frozenset(),
    limit: int | None = None,
) -> SplitResult:
    """blocked_rule_ids: rules that may not run yet (e.g. payouts before KYC).
    limit: most that may be allocated in this split in total (None = no limit)."""
    if income < 0:
        raise SplitError("Income cannot be negative")
    for rule in rules:
        if rule.kind not in VALID_KINDS:
            raise SplitError(f"Unknown rule kind: {rule.kind}")
        if rule.value < 0:
            raise SplitError("Rule values cannot be negative")

    ordered = sorted(rules, key=lambda r: (r.priority, r.created_at))

    lines: list[Line] = []
    available = income
    for rule in ordered:
        if rule.kind == "fixed":
            requested = rule.value
        else:
            # Always on the original income, rounded down.
            requested = income * rule.value // BASIS_POINTS_TOTAL

        allocated_so_far = income - available
        if rule.rule_id in blocked_rule_ids:
            status, reason, allocated = SKIPPED, KYC_REQUIRED, 0
        elif requested == 0:
            status, reason, allocated = SKIPPED, ZERO_AMOUNT, 0
        elif requested > available:
            status, reason, allocated = SKIPPED, INSUFFICIENT_FUNDS, 0
        elif limit is not None and allocated_so_far + requested > limit:
            status, reason, allocated = SKIPPED, LIMIT_EXCEEDED, 0
        else:
            status, reason, allocated = ALLOCATED, None, requested

        lines.append(Line(rule.rule_id, rule.priority, requested, available, allocated, status, reason))
        available -= allocated

    total_allocated = income - available
    return SplitResult(
        income=income,
        lines=lines,
        total_allocated=total_allocated,
        remaining=available,
        status=overall_status([line.status for line in lines]),
    )
