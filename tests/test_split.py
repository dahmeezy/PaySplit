import random
from datetime import datetime, timedelta

import pytest

from app.engine.split import Rule, SplitError, overall_status, split

T0 = datetime(2026, 1, 1)


def rule(rule_id, kind, value, priority=1, minutes=0):
    """Helper: minutes = how long after T0 the rule was created."""
    return Rule(rule_id, kind, value, priority, T0 + timedelta(minutes=minutes))


def allocated(result):
    return {line.rule_id: line.allocated for line in result.lines}


def test_brief_example():
    rules = [
        rule("tithe", "percent", 1_000, priority=1),
        rule("mother", "fixed", 10_000_000, priority=2),
        rule("brother", "fixed", 5_000_000, priority=3),
        rule("savings", "fixed", 20_000_000, priority=4),
    ]
    result = split(60_000_000, rules)
    assert [line.allocated for line in result.lines] == [6_000_000, 10_000_000, 5_000_000, 20_000_000]
    assert result.remaining == 19_000_000
    assert result.status == "successful"


def test_priority_order_beats_list_order():
    rules = [rule("low", "fixed", 800, priority=5), rule("high", "fixed", 800, priority=1)]
    result = split(1_000, rules)
    assert [line.rule_id for line in result.lines] == ["high", "low"]
    assert allocated(result) == {"high": 800, "low": 0}


def test_same_priority_earlier_created_rule_runs_first():
    rules = [
        rule("newer", "fixed", 800, priority=2, minutes=10),
        rule("older", "fixed", 800, priority=2, minutes=1),
    ]
    result = split(1_000, rules)
    assert [line.rule_id for line in result.lines] == ["older", "newer"]


def test_unaffordable_rule_is_skipped_and_next_rule_still_runs():
    rules = [
        rule("a", "fixed", 600, priority=1),
        rule("b", "fixed", 600, priority=2),
        rule("c", "fixed", 300, priority=3),
    ]
    result = split(1_000, rules)
    b = result.lines[1]
    assert b.status == "skipped"
    assert b.reason == "insufficient_funds"
    assert b.requested == 600
    assert b.available == 400
    assert b.allocated == 0
    assert allocated(result) == {"a": 600, "b": 0, "c": 300}
    assert result.remaining == 100
    assert result.status == "partially_completed"


def test_percent_uses_original_income():
    rules = [rule("fixed", "fixed", 500, priority=1), rule("half", "percent", 5_000, priority=2)]
    result = split(1_000, rules)
    assert result.lines[1].requested == 500
    assert allocated(result) == {"fixed": 500, "half": 500}
    assert result.remaining == 0


def test_percent_is_skipped_when_not_enough_left():
    rules = [rule("fixed", "fixed", 600, priority=1), rule("half", "percent", 5_000, priority=2)]
    result = split(1_000, rules)
    assert result.lines[1].requested == 500
    assert result.lines[1].status == "skipped"
    assert result.lines[1].reason == "insufficient_funds"
    assert result.remaining == 400


def test_nothing_allocated_is_failed():
    result = split(100, [rule("a", "fixed", 500)])
    assert result.status == "failed"
    assert result.remaining == 100


def test_no_rules_is_failed_with_everything_remaining():
    result = split(1_000, [])
    assert result.lines == []
    assert result.status == "failed"
    assert result.remaining == 1_000


def test_zero_amount_rule_is_skipped():
    result = split(50, [rule("tiny", "percent", 100)])  # 1% of 50 kobo = 0
    assert result.lines[0].status == "skipped"
    assert result.lines[0].reason == "zero_amount"
    assert result.status == "failed"


def test_percent_rounds_down():
    result = split(100_001, [rule("a", "percent", 1_000)])
    assert result.lines[0].allocated == 10_000
    assert result.remaining == 90_001


def test_zero_income_is_failed():
    result = split(0, [rule("a", "percent", 1_000), rule("b", "fixed", 100)])
    assert result.total_allocated == 0
    assert result.status == "failed"


def test_remainder_kind_is_rejected():
    with pytest.raises(SplitError):
        split(1_000, [rule("rest", "remainder", 0)])


def test_negative_income_is_rejected():
    with pytest.raises(SplitError):
        split(-1, [rule("a", "percent", 1_000)])


def test_overall_status_helper():
    assert overall_status(["allocated", "allocated"]) == "successful"
    assert overall_status(["allocated", "skipped"]) == "partially_completed"
    assert overall_status(["allocated", "failed"]) == "partially_completed"
    assert overall_status(["skipped", "failed"]) == "failed"
    assert overall_status(["allocated", "pending"]) == "pending"


def test_money_always_reconciles():
    random.seed(42)
    for _ in range(1_000):
        income = random.randint(0, 10_000_000_000)
        rules = [
            rule(
                str(i),
                random.choice(["fixed", "percent"]),
                random.randint(0, 5_000_000_000) if i % 2 else random.randint(0, 10_000),
                priority=random.randint(1, 10),
                minutes=i,
            )
            for i in range(random.randint(0, 8))
        ]
        result = split(income, rules)
        assert result.total_allocated + result.remaining == income
        assert sum(line.allocated for line in result.lines) == result.total_allocated
        assert 0 <= result.total_allocated <= income


def test_blocked_rule_is_skipped_and_others_still_run():
    rules = [rule("mum", "fixed", 500, priority=1), rule("save", "fixed", 300, priority=2)]
    result = split(1_000, rules, blocked_rule_ids=frozenset({"mum"}))
    assert (result.lines[0].status, result.lines[0].reason) == ("skipped", "kyc_required")
    assert result.lines[0].requested == 500
    assert allocated(result) == {"mum": 0, "save": 300}
    assert result.status == "partially_completed"


def test_limit_skips_rules_that_would_go_over_it():
    rules = [
        rule("a", "fixed", 400, priority=1),
        rule("b", "fixed", 400, priority=2),  # 800 > limit 500
        rule("c", "fixed", 100, priority=3),  # 500 = limit, still fits
    ]
    result = split(1_000, rules, limit=500)
    assert [(l.status, l.reason) for l in result.lines] == [
        ("allocated", None), ("skipped", "limit_exceeded"), ("allocated", None),
    ]
    assert result.total_allocated == 500
    assert result.remaining == 500
