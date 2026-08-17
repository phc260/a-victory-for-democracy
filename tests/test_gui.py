"""Tests for the browser composer. These drive the real server over loopback."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from avfd.gui import compose_problem, render_page


def post(url, payload):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status


def acting(fn):
    """Run `fn(url)` in a thread once the composer hands us its URL."""
    def launch(url):
        threading.Thread(target=fn, args=(url,), daemon=True).start()
    return launch


# --- the round trip ---------------------------------------------------------

def test_submitted_text_comes_back():
    result = compose_problem(launch=acting(lambda url: post(url, {"action": "submit", "text": "a tangled problem"})))
    assert result == "a tangled problem"


def test_multiline_text_survives_intact():
    problem = "First paragraph.\n\nSecond: $HOME `backticks` and an apostrophe's quote."
    result = compose_problem(launch=acting(lambda url: post(url, {"action": "submit", "text": problem})))
    assert result == problem


def test_cancel_returns_none():
    result = compose_problem(launch=acting(lambda url: post(url, {"action": "cancel", "text": "discard me"})))
    assert result is None


def test_the_page_is_served_with_the_prefill():
    seen = {}

    def fetch(url):
        with urllib.request.urlopen(url, timeout=5) as response:
            seen["body"] = response.read().decode()
        post(url, {"action": "cancel"})

    compose_problem("seeded text", launch=acting(fetch))
    assert "seeded text" in seen["body"]
    assert "<textarea" in seen["body"]


# --- the loopback token -----------------------------------------------------

def test_a_wrong_token_is_refused():
    codes = {}

    def probe(url):
        bad = url.split("?")[0] + "?t=guessed"
        try:
            urllib.request.urlopen(bad, timeout=5)
        except urllib.error.HTTPError as exc:
            codes["get"] = exc.code
        try:
            post(bad, {"action": "submit", "text": "injected"})
        except urllib.error.HTTPError as exc:
            codes["post"] = exc.code
        post(url, {"action": "cancel"})  # release the composer

    result = compose_problem(launch=acting(probe))
    assert codes == {"get": 403, "post": 403}
    assert result is None, "a request without the token must not be able to submit"


def test_the_server_binds_loopback_only():
    seen = {}
    compose_problem(launch=acting(lambda url: (seen.setdefault("url", url), post(url, {"action": "cancel"}))))
    assert seen["url"].startswith("http://127.0.0.1:")


# --- page rendering ---------------------------------------------------------

def test_prefill_is_escaped_not_interpolated():
    page = render_page("/?t=x", "</textarea><script>alert(1)</script>")
    assert "<script>alert(1)</script>" not in page
    assert "&lt;/textarea&gt;" in page


def test_page_styles_for_both_colour_schemes():
    page = render_page("/?t=x")
    assert "prefers-color-scheme: dark" in page
    assert "system-ui" in page, "must use the real system font stack"


@pytest.mark.parametrize("fragment", ["Convene the Committee", "Cancel", "Ctrl", "Esc"])
def test_page_offers_the_expected_controls(fragment):
    assert fragment in render_page("/?t=x")
