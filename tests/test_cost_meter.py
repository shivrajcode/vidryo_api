from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.auth import User
from app.modules.ai_layer.cost_meter import LimitsIn, scope_school, to_school_usage

SCHOOL = uuid4()


def u(role, school=SCHOOL):
    return User(id=uuid4(), school_id=school, role=role, full_name="X", preferred_language="en")


def test_super_admin_sees_all_or_any_school():
    assert scope_school(u("super_admin", None), None) is None
    other = uuid4()
    assert scope_school(u("super_admin", None), other) == other


def test_school_admin_only_own_school():
    assert scope_school(u("school_admin"), None) == SCHOOL
    with pytest.raises(HTTPException) as e:
        scope_school(u("school_admin"), uuid4())
    assert e.value.status_code == 403


@pytest.mark.parametrize("role", ["teacher", "parent", "student", "accountant", "staff"])
def test_other_roles_blocked(role):
    with pytest.raises(HTTPException):
        scope_school(u(role), None)


def _row(**kw):
    base = dict(
        school_id=str(SCHOOL), school_name="A", school_code="A", month="2026-12-01",
        total_requests=10, ai_calls=8, rule_based_calls=1, no_ai_calls=1, blocked_requests=0,
        error_requests=0, input_tokens=1000, output_tokens=200, total_cost_usd="4.20",
        avg_latency_ms=812.0, today_ai_calls=2, monthly_cost_limit_usd="5.00",
        monthly_request_limit=2000, daily_request_limit=200, alert_threshold_pct=80, hard_block=True,
    )
    return {**base, **kw}


def test_usage_percentages_and_state():
    s = to_school_usage(_row())
    assert s.pct_cost_limit == 84.0 and s.state == "warning"
    assert to_school_usage(_row(total_cost_usd="0.10")).state == "ok"
    assert to_school_usage(_row(today_ai_calls=200)).state == "over_limit"
    assert s.total_cost_usd == Decimal("4.20")


def test_limits_validation():
    ok = LimitsIn(monthly_cost_limit_usd="5", monthly_request_limit=100, daily_request_limit=10,
                  alert_threshold_pct=80)
    assert ok.to_limits().daily_request_limit == 10
    with pytest.raises(ValidationError):
        LimitsIn(monthly_cost_limit_usd="5", monthly_request_limit=10, daily_request_limit=50,
                 alert_threshold_pct=80)
    with pytest.raises(ValidationError):
        LimitsIn(monthly_cost_limit_usd="-1", monthly_request_limit=10, daily_request_limit=5,
                 alert_threshold_pct=80)
