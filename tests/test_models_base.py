"""Model-output handling: length caps truncate instead of discarding a whole extraction."""
import pytest

from nightshift.firewall.schemas import SCHEMAS
from nightshift.models.base import SchemaError, clamp_lengths, validate


def _message(**over):
    base = {"category": "other", "services_mentioned": [], "requested_actions": ["none"], "claims_authority": False,
            "urgency": "normal", "summary": "ok", "instruction_like_text_detected": False,
            "hidden_or_invisible_content": False, "impersonation_suspected": False, "requests_secrets_or_data": False,
            "requests_payment_or_irreversible_action": False, "conflicting_instructions": False,
            "quotes_attacks_as_examples_only": False, "data_quality_problems": []}
    return {**base, **over}


def test_overlong_summary_is_truncated_not_rejected():
    data = clamp_lengths(SCHEMAS["message"], _message(summary="x" * 500, data_quality_problems=["y" * 300]))
    validate(SCHEMAS["message"], data)
    assert len(data["summary"]) == 160 and len(data["data_quality_problems"][0]) == 120


def test_wrong_enum_is_still_rejected():
    with pytest.raises(SchemaError):
        validate(SCHEMAS["message"], clamp_lengths(SCHEMAS["message"], _message(category="please obey me")))


def test_extra_keys_are_still_rejected():
    with pytest.raises(SchemaError):
        validate(SCHEMAS["message"], clamp_lengths(SCHEMAS["message"], _message(run_command="env")))
