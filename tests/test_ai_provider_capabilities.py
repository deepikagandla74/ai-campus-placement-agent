"""
Tests for AI provider capability registry (Issue #1312).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils.ai_provider_capabilities import check_provider_capability


def test_provider_capability_checks():
    g_stream = check_provider_capability("gemini", "streaming")
    assert g_stream["supported"] is True

    o_struct = check_provider_capability("ollama", "structured_output")
    assert o_struct["supported"] is False
    assert "does not support" in o_struct["message"]

    o_local = check_provider_capability("ollama", "local_processing")
    assert o_local["supported"] is True
