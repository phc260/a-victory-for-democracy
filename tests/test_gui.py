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


# --- the committee roster ---------------------------------------------------

def roster(participating=("claude", "codex"), unavailable=("gemini",), quorum=2):
    from avfd.models import CommitteeRoster
    return CommitteeRoster(
        voting_members=[*participating, *unavailable],
        participating_members=list(participating),
        unavailable_members=list(unavailable),
        minimum_quorum=quorum,
    )


def test_the_page_shows_who_will_actually_vote():
    page = render_page("/?t=x", "", roster())

    assert "Committee in session" in page
    assert "Participating" in page and "Unavailable" in page
    panel = page.split('class="roster"')[1].split("</div>")[0]
    assert "claude" in panel and "codex" in panel and "gemini" in panel
    assert "Quorum: 2 / 2" in panel


def test_an_unavailable_member_is_marked_as_such():
    page = render_page("/?t=x", "", roster())
    entries = page.split('class="roster"')[1].split("</ul>")[0]
    gemini = [line for line in entries.split("<li") if "gemini" in line][0]
    claude = [line for line in entries.split("<li") if "claude" in line][0]
    assert 'class="out"' in gemini and "Unavailable" in gemini
    assert 'class="in"' in claude and "Participating" in claude


def test_a_lost_quorum_is_visible_on_the_page():
    page = render_page("/?t=x", "", roster(participating=("claude",), unavailable=("codex", "gemini")))
    assert "Quorum: 1 / 2 — not met" in page


def test_member_names_are_escaped():
    page = render_page("/?t=x", "", roster(participating=("<script>",), unavailable=()))
    assert "<script>" not in page.split('class="roster"')[1].split("</div>")[0]


def test_the_page_is_unchanged_when_no_roster_is_supplied():
    assert 'class="roster"' not in render_page("/?t=x")
