"""
Tests for admin AI provider health check without student data (Issue #1313).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.admin_provider_health import check_ai_provider_health


def test_provider_health_check_uses_no_student_data():
    captured_prompts = []

    def mock_probe(prompt):
        captured_prompts.append(prompt)
        return "OK"

    res = check_ai_provider_health(provider="gemini", api_key="example-key", probe_fn=mock_probe)
    assert res["healthy"] is True
    assert res["contains_student_data"] is False
    assert len(captured_prompts) == 1
    assert "Health check probe" in captured_prompts[0]


def test_missing_api_key_reports_unhealthy():
    res = check_ai_provider_health(provider="gemini", api_key="")
    assert res["healthy"] is False
    assert res["contains_student_data"] is False
