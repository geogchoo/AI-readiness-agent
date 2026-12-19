"""Drives the Streamlit app end to end with stubbed agents (no API calls)."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from readiness import config


def test_app_review_and_approve(stub_agents, monkeypatch):
    monkeypatch.setattr(config, "missing_settings", lambda: [])
    at = AppTest.from_file(str(config.ROOT_DIR / "app.py"), default_timeout=60).run()
    assert not at.exception

    at.text_input[0].input("Acme")
    at.button[0].click().run()  # form submit: runs until the approval interrupt
    assert not at.exception
    assert any("review before saving" in s.value for s in at.subheader)

    at.text_input[1].input("gc").run()
    at.button[1].click().run()  # approve
    assert not at.exception
    assert stub_agents["written"]["reviewer"] == "gc"
    assert at.success and "saved" in at.success[0].value
