import random

import pytest

from app.engine.split import Rule, SplitError, split


def test_brief_example():
    rules = [
        Rule("savings-10", "percent", 1_000),
        Rule("mother", "fixed", 10_000_000),
        Rule("brother", "fixed", 5_000_000),
        Rule("savings", "fixed", 20_000_000),
    ]
    result = split(60_000_000, rules)
    assert [a.amount for a in result.allocations] == [
        6_000_000,
        10_000_000,
        5_000_000,
        20_000_000,
    ]
    assert result.unallocated == 19_000_000


def test_awkward_amount_rounds_down_and_keeps_leftover():
    result = split(100_001, [Rule("a", "percent", 1_000)])
    assert result.allocations[0].amount == 10_000
    assert result.unallocated == 90_001


def test_over_allocation_is_rejected():
    with pytest.raises(SplitError):
        split(1_000, [Rule("a", "fixed", 800), Rule("b", "fixed", 300)])


def test_percentages_over_100_are_rejected():
    with pytest.raises(SplitError):
        split(1_000, [Rule("a", "percent", 6_000), Rule("b", "percent", 5_000)])


def test_remainder_rule_gets_the_leftover():
    result = split(1_000, [Rule("a", "fixed", 100), Rule("rest", "remainder", 0)])
    assert result.allocations[-1].amount == 900
    assert result.unallocated == 0


def test_two_remainder_rules_are_rejected():
    with pytest.raises(SplitError):
        split(1_000, [Rule("a", "remainder", 0), Rule("b", "remainder", 0)])


def test_negative_income_is_rejected():
    with pytest.raises(SplitError):
        split(-1, [Rule("a", "percent", 1_000)])


def test_zero_income_does_not_crash():
    result = split(0, [Rule("a", "percent", 1_000), Rule("rest", "remainder", 0)])
    assert [a.amount for a in result.allocations] == [0, 0]
    assert result.unallocated == 0


@pytest.mark.parametrize(
    "rules",
    [
        [Rule("a", "percent", 1_000), Rule("b", "fixed", 1_000)],
        [Rule("a", "percent", 3_333), Rule("b", "percent", 3_333), Rule("c", "remainder", 0)],
    ],
)
def test_allocations_plus_unallocated_always_equal_income(rules):
    for _ in range(1_000):
        income = random.randint(1_000, 10_000_000_000)
        result = split(income, rules)
        total = sum(a.amount for a in result.allocations) + result.unallocated
        assert total == income 