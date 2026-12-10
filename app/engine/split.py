from dataclasses import dataclass

BASIS_POINTS_TOTAL = 10_000
VALID_KINDS = {"fixed", "percent", "remainder"}


class SplitError(Exception):
    """Raised when a split cannot be done safely."""


@dataclass(frozen=True)
class Rule:
    destination_id: str
    kind: str  # "fixed" | "percent" | "remainder"
    value: int  # kobo for fixed, basis points for percent, ignored for remainder


@dataclass(frozen=True)
class Allocation:
    destination_id: str
    amount: int  # kobo


@dataclass(frozen=True)
class SplitResult:
    allocations: list[Allocation]
    unallocated: int  # kobo left over when there is no remainder rule


def split(income: int, rules: list[Rule]) -> SplitResult:
    if income < 0:
        raise SplitError("Income cannot be negative")

    remainder_rules = [r for r in rules if r.kind == "remainder"]
    if len(remainder_rules) > 1:
        raise SplitError("Only one remainder rule is allowed")

    total_percent = 0
    for rule in rules:
        if rule.kind not in VALID_KINDS:
            raise SplitError(f"Unknown rule kind: {rule.kind}")
        if rule.kind != "remainder" and rule.value < 0:
            raise SplitError("Rule values cannot be negative")
        if rule.kind == "percent":
            total_percent += rule.value
    if total_percent > BASIS_POINTS_TOTAL:
        raise SplitError("Percentage rules add up to more than 100%")

    allocations: list[Allocation] = []
    total = 0
    for rule in rules:
        if rule.kind == "fixed":
            amount = rule.value
        elif rule.kind == "percent":
            amount = income * rule.value // BASIS_POINTS_TOTAL
        else:
            continue
        allocations.append(Allocation(rule.destination_id, amount))
        total += amount

    if total > income:
        raise SplitError("Rules add up to more than the income")

    leftover = income - total
    if remainder_rules:
        allocations.append(Allocation(remainder_rules[0].destination_id, leftover))
        unallocated = 0
    else:
        unallocated = leftover

    return SplitResult(allocations=allocations, unallocated=unallocated)