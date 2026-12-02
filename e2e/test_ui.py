"""Phase 6: Playwright end-to-end tests.

Setup (once):  pip install pytest-playwright  &&  python -m playwright install chromium
Run (backend must be running on :8080 with the built frontend, or pass --base-url):
    python -m pytest e2e -q --base-url http://localhost:8080
Live voice test (needs Google Cloud + a 16 kHz WAV question):
    set SAATHI_TEST_WAV=eval\\noise\\q01_te_snr10.wav   (PowerShell: $env:SAATHI_TEST_WAV="...")
    python -m pytest e2e -q -m live --base-url http://localhost:8080
"""
import os
import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

WAV = os.environ.get("SAATHI_TEST_WAV", "")


def test_operator_screen_loads(page: Page, base_url):
    page.goto(base_url)
    expect(page.get_by_role("button", name="Start talking")).to_be_visible()
    expect(page.get_by_text("Sources used")).to_be_visible()


def test_dashboard_loads(page: Page, base_url):
    page.goto(base_url + "/#dashboard")
    expect(page.get_by_text("Avg response")).to_be_visible()
    expect(page.get_by_text("Alerts sent")).to_be_visible()


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args):
    args = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"]
    if WAV:
        args.append(f"--use-file-for-fake-audio-capture={Path(WAV).resolve()}")
    return {**browser_type_launch_args, "args": args}


@pytest.mark.live
@pytest.mark.skipif(not WAV, reason="set SAATHI_TEST_WAV to a 16 kHz question recording")
def test_spoken_question_gets_cited_answer(page: Page, base_url):
    page.goto(base_url)
    page.get_by_role("button", name="Start talking").click()
    # the agent should search the SOPs and speak a reply with a response time on screen
    expect(page.get_by_text("Searched SOPs").first).to_be_visible(timeout=30000)
    expect(page.locator(".msg.agent").first).to_be_visible(timeout=30000)
    expect(page.locator(".lat strong")).to_have_text(re.compile(r"\d+\.\d+ s"), timeout=30000)
