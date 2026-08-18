"""A window to type a problem statement into.

Served as a local page rather than drawn with a desktop toolkit: the browser gives
real system fonts and antialiased text, needs no system packages, and looks the same
everywhere. Stdlib only.

Deliberately thin: show a text box, return a string or None. All precedence and
validation logic lives in avfd.input, so this module can be swapped for another
front-end without touching the CLI.
"""
from __future__ import annotations

import html
import json
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlparse

HINT = "the decision you face, constraints that are not negotiable, and what you have already ruled out"

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Compose a problem — A Victory for Democracy</title>
<style>
  :root {{
    color-scheme: light dark;
    --bg: #f4f5f7; --panel: #fff; --text: #17191c; --muted: #5f6570;
    --border: #d9dce1; --accent: #1a56db; --accent-fg: #fff; --shadow: rgba(15,20,30,.08);
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #131519; --panel: #1c1f24; --text: #e7e9ec; --muted: #9aa1ab;
      --border: #2f343b; --accent: #3b82f6; --accent-fg: #0a1020; --shadow: rgba(0,0,0,.3);
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; min-height: 100vh; background: var(--bg); color: var(--text);
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, Ubuntu, Cantarell,
                 "Noto Sans", "Helvetica Neue", Arial, sans-serif;
    font-size: 16px; line-height: 1.5;
    display: flex; align-items: center; justify-content: center; padding: 2rem 1.25rem;
  }}
  main {{
    width: 100%; max-width: 820px; background: var(--panel);
    border: 1px solid var(--border); border-radius: 14px;
    box-shadow: 0 1px 3px var(--shadow), 0 8px 24px var(--shadow);
    padding: 1.75rem;
  }}
  h1 {{ margin: 0 0 .35rem; font-size: 1.3rem; font-weight: 600; letter-spacing: -.01em; }}
  .sub {{ margin: 0 0 1.25rem; color: var(--muted); font-size: .92rem; }}
  textarea {{
    width: 100%; min-height: 52vh; resize: vertical;
    padding: 1rem 1.1rem; border: 1px solid var(--border); border-radius: 10px;
    background: var(--bg); color: var(--text);
    font-family: inherit; font-size: 1.02rem; line-height: 1.65;
  }}
  textarea:focus {{ outline: 2px solid var(--accent); outline-offset: 1px; border-color: transparent; }}
  textarea::placeholder {{ color: var(--muted); opacity: .8; }}
  footer {{ display: flex; align-items: center; gap: 1rem; margin-top: 1rem; }}
  .count {{ color: var(--muted); font-size: .88rem; font-variant-numeric: tabular-nums; }}
  .spacer {{ flex: 1; }}
  /* Keep the two buttons together as one group; the hint yields space first. */
  .actions {{ display: flex; gap: .6rem; flex: 0 0 auto; }}
  .keys {{ flex: 0 1 auto; white-space: nowrap; overflow: hidden; }}
  @media (max-width: 640px) {{
    .keys {{ display: none; }}
    footer {{ flex-wrap: wrap; }}
  }}
  button {{
    font: inherit; font-size: .95rem; padding: .6rem 1.15rem; border-radius: 8px;
    border: 1px solid var(--border); background: transparent; color: var(--text); cursor: pointer;
  }}
  button:hover {{ border-color: var(--muted); }}
  button.primary {{ background: var(--accent); color: var(--accent-fg); border-color: transparent; font-weight: 550; }}
  button.primary:hover {{ filter: brightness(1.08); }}
  button:disabled {{ opacity: .5; cursor: default; }}
  kbd {{
    font: inherit; font-size: .8rem; padding: .1rem .4rem; border: 1px solid var(--border);
    border-bottom-width: 2px; border-radius: 5px; color: var(--muted);
  }}
  .done {{ text-align: center; padding: 2.5rem 1rem; }}
  .done h1 {{ margin-bottom: .5rem; }}
  .roster {{
    margin: 0 0 1.1rem; padding: .85rem 1rem; border: 1px solid var(--border);
    border-radius: 10px; background: var(--bg);
  }}
  .roster h2 {{ margin: 0 0 .6rem; font-size: .82rem; font-weight: 600; letter-spacing: .04em;
                text-transform: uppercase; color: var(--muted); }}
  .roster ul {{ list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: .4rem 1.5rem; }}
  .roster li {{ display: flex; align-items: center; gap: .5rem; font-size: .92rem; }}
  .dot {{ width: .6rem; height: .6rem; border-radius: 50%; flex: 0 0 auto; }}
  .in .dot {{ background: #22a06b; }}
  .out {{ color: var(--muted); }}
  .out .dot {{ background: transparent; border: 1.5px solid var(--muted); }}
  .roster .quorum {{ margin: .7rem 0 0; font-size: .86rem; color: var(--muted); }}
  .badge {{
    font-size: .68rem; font-weight: 700; letter-spacing: .06em; padding: .15rem .45rem;
    border-radius: 5px; margin-left: .5rem; vertical-align: middle;
  }}
  .badge.full {{ background: rgba(34,160,107,.16); color: #22a06b; }}
  .badge.degraded {{ background: rgba(214,146,17,.18); color: #d69211; }}
  .badge.lost {{ background: rgba(214,60,60,.18); color: #d63c3c; }}
</style>
</head>
<body>
<main id="app">
  <h1>Compose a problem</h1>
  <p class="sub">The Committee advises. The Prime Minister decides.</p>
  {roster}
  <textarea id="text" autofocus spellcheck="true"
    placeholder="Describe {hint}.">{initial}</textarea>
  <footer>
    <span class="count" id="count"></span>
    <span class="spacer"></span>
    <span class="count keys"><kbd>Esc</kbd> cancel &nbsp; <kbd>Ctrl</kbd>+<kbd>Enter</kbd> submit</span>
    <div class="actions">
      <button id="cancel">Cancel</button>
      <button id="submit" class="primary">Convene the Committee</button>
    </div>
  </footer>
</main>
<script>
  const url = {url};
  const ta = document.getElementById('text');
  const count = document.getElementById('count');
  const app = document.getElementById('app');
  let sent = false;

  function tally() {{
    const v = ta.value.trim();
    const words = v ? v.split(/\\s+/).length : 0;
    count.textContent = v.length + ' characters, ' + words + ' words';
    document.getElementById('submit').disabled = words === 0;
  }}

  function finish(title, note) {{
    app.className = 'done';
    app.innerHTML = '<div class="done"><h1>' + title + '</h1><p class="sub">' + note + '</p></div>';
  }}

  async function send(action) {{
    if (sent) return;
    sent = true;
    try {{
      await fetch(url, {{
        method: 'POST',
        headers: {{'Content-Type': 'application/json'}},
        body: JSON.stringify({{action: action, text: ta.value}})
      }});
    }} catch (e) {{ /* the server stops as soon as it has the answer */ }}
    finish(action === 'submit' ? 'Received' : 'Cancelled',
           'You can close this tab and return to your terminal.');
  }}

  document.getElementById('submit').onclick = () => send('submit');
  document.getElementById('cancel').onclick = () => send('cancel');
  document.addEventListener('keydown', (e) => {{
    if (e.key === 'Escape') send('cancel');
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) send('submit');
  }});
  ta.addEventListener('input', tally);
  tally();
  ta.setSelectionRange(ta.value.length, ta.value.length);
  ta.focus();
</script>
</body>
</html>
"""


def render_roster(roster) -> str:
    """Show who will actually vote on this case, and why, before a word is written."""
    if roster is None:
        return ""
    items = []
    for name in roster.voting_members:
        participating = name in roster.participating_members
        css = "in" if participating else "out"
        status = "Participating" if participating else "Unavailable"
        chamber = roster.member_chambers.get(name)
        where = f" &middot; {html.escape(str(chamber))}" if chamber else ""
        items.append(
            f'<li class="{css}"><span class="dot"></span>'
            f"<strong>{html.escape(roster.label(name))}</strong> <span>{status}{where}</span></li>"
        )
    # Attached members the question type or the appointment policy does not seat.
    # Shown, with the reason: a member that is not voting on this case should be
    # visibly absent, not missing — and a witness should be visibly present.
    for name, reason in roster.excluded_members.items():
        standing = "Witness (non-voting)" if name in roster.witnesses else "Not seated"
        items.append(
            f'<li class="out"><span class="dot"></span>'
            f"<strong>{html.escape(roster.label(name))}</strong> "
            f"<span>{standing} &mdash; {html.escape(reason)}</span></li>"
        )
    if not roster.has_quorum:
        badge = '<span class="badge lost">QUORUM LOST</span>'
    elif roster.franchise_fallback:
        badge = '<span class="badge degraded">FALLBACK</span>'
    elif roster.degraded:
        badge = '<span class="badge degraded">DEGRADED</span>'
    elif roster.sole_member:
        # Not "FULL": a room of one is at full strength and still not a Committee.
        badge = '<span class="badge degraded">SOLE MEMBER</span>'
    else:
        badge = '<span class="badge full">FULL</span>'
    note = (
        f'<p class="quorum">{html.escape(roster.franchise_note)}</p>'
        if roster.franchise_note else ""
    )
    if roster.witnesses:
        note += (
            '<p class="quorum">Witnesses the Committee may summon: '
            f'{html.escape(", ".join(roster.labels(roster.witnesses)))} '
            "&mdash; evidence only, no vote.</p>"
        )
    if roster.appointed_members:
        note += (
            '<p class="quorum">Appointed by the Prime Minister against standing policy: '
            f'{html.escape(", ".join(roster.labels(roster.appointed_members)))}</p>'
        )
    return (
        f'<div class="roster"><h2>Committee in session {badge}</h2>'
        f'<p class="quorum">Question type: {html.escape(str(roster.question_type))}</p>'
        f'<ul>{"".join(items)}</ul>'
        f"{note}"
        f'<p class="quorum">Attendance: {roster.attendance}</p></div>'
    )


def render_page(url: str, initial: str = "", roster=None) -> str:
    """Build the composer page. `initial` is escaped, never interpolated raw."""
    return PAGE.format(
        url=json.dumps(url),
        initial=html.escape(initial),
        hint=HINT,
        roster=render_roster(roster),
    )


OUTCOME_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{status} — case {case_id}</title>
<style>{css}</style>
</head>
<body>
<main>
  <h1>{status_label}</h1>
  <p class="sub">Case {case_id} &middot; {rounds} round(s) &middot; {question_type}</p>
  {roster}
  {alignment}
  {body}
  {disputes}
  {changes}
  {evidence}
  <p class="sub" style="margin-top:1.5rem">The Committee advises. The Prime Minister decides.</p>
</main>
</body>
</html>
"""


def _outcome_css() -> str:
    """Reuse the composer's styling so both pages read as one product."""
    return PAGE.split("<style>")[1].split("</style>")[0].replace("{{", "{").replace("}}", "}")


def _block(title: str, body: str) -> str:
    return f'<div class="roster"><h2>{title}</h2>{body}</div>'


def render_disputes(report) -> str:
    """The questions underneath the question, and what became of each.

    Given its own section on the page: what a deliberation failed to settle is as
    much of a finding as what it settled, and is easier to act on when it is named.
    """
    questions = getattr(report, "disputed_questions", None)
    if not questions:
        return ""
    roster = report.committee
    label = roster.label if roster else (lambda n: n)
    rows = []
    for question in questions:
        settled = str(question.status) == "resolved"
        mark = "✓" if settled else "○"
        css = "in" if settled else "out"
        raised = ", ".join(html.escape(label(m)) for m in question.raised_by)
        tests = (
            "<br><em>" + html.escape("; ".join(question.proposed_tests)) + "</em>"
            if question.proposed_tests else ""
        )
        rows.append(
            f'<li class="{css}"><span>{mark}</span><span>'
            f"<strong>[{html.escape(question.id)}]</strong> {html.escape(question.question)}<br>"
            f"<span class='muted'>{html.escape(str(question.status))}"
            f"{' &middot; raised by ' + raised if raised else ''}</span>{tests}"
            f"</span></li>"
        )
    unresolved = len(report.unresolved_questions)
    note = (
        f"<p class='sub'>{unresolved} of {len(questions)} disputed questions were not "
        f"settled by this deliberation.</p>"
        if unresolved else ""
    )
    return f"<h2>Disputed questions</h2><ul class='docket'>{''.join(rows)}</ul>{note}"


def render_changes(report) -> str:
    """Who moved, and why. A change of mind under evidence is a result, not a wobble."""
    changed = getattr(report, "minds_changed", None)
    if not changed:
        return ""
    roster = report.committee
    label = roster.label if roster else (lambda n: n)
    rows = []
    for change in changed:
        reason = f"<br>{html.escape(change.reason)}" if change.reason else ""
        prompted = (
            "<br><span class='muted'>prompted by "
            + html.escape(", ".join(change.prompted_by)) + "</span>"
            if change.prompted_by else ""
        )
        rows.append(
            f"<li><strong>{html.escape(label(change.agent))}</strong> "
            f"&middot; round {change.round}<br>"
            f"{html.escape(change.previous_recommendation)} &rarr; "
            f"{html.escape(change.revised_recommendation)}<br>"
            f"<span class='muted'>confidence {change.confidence_before} &rarr; "
            f"{change.confidence_after} ({html.escape(str(change.shift))})</span>"
            f"{reason}{prompted}</li>"
        )
    return f"<h2>Positions changed</h2><ul>{''.join(rows)}</ul>"


def render_evidence(report) -> str:
    """The artifacts the Committee was shown, attributed and reproducible.

    Kept on the outcome page rather than buried in the case directory: a conclusion
    that rests on a benchmark should be readable next to the benchmark.
    """
    evidence = getattr(report, "evidence", None)
    if not evidence:
        return ""
    roster = report.committee
    label = roster.label if roster else (lambda n: n)
    rows = []
    for item in evidence:
        command = (
            f'<br><code>$ {html.escape(item.command)}</code>' if item.command else ""
        )
        result = f"<br>{html.escape(item.result)}" if item.result else ""
        # What it is fastened to: the claims it tests and the question it answers.
        attached = " &middot; ".join(filter(None, [
            "bears on " + html.escape(", ".join(item.bears_on)) if item.bears_on else "",
            "answers " + html.escape(item.answers) if item.answers else "",
        ]))
        rows.append(
            f"<li><strong>{html.escape(item.id)}</strong> "
            f"&middot; {html.escape(label(item.agent))} "
            f"&middot; {html.escape(str(item.kind))} "
            f"&middot; {html.escape(str(item.stance))} "
            f"&middot; round {item.round}<br>"
            f"{html.escape(item.finding)}{command}{result}"
            + (f"<br><span class='muted'>{attached}</span>" if attached else "")
            + "</li>"
        )
    summary = getattr(report, "evidence_summary", None)
    counted = (
        f"<p class='sub'>{summary.total} artifact(s): {summary.supporting} supporting, "
        f"{summary.undercutting} undercutting, {summary.inconclusive} inconclusive; "
        f"{summary.reproducible} with a command you can re-run.</p>"
        if summary and summary.total else ""
    )
    return f"<h2>Evidence on the record</h2><ul>{''.join(rows)}</ul>{counted}"


def render_outcome_page(report) -> str:
    """Render the final voting alignment: who agreed, who dissented, and on what."""
    roster = report.committee
    label = roster.label if roster else (lambda n: n)
    tally = report.tally

    alignment = ""
    if tally and tally.majority_members and tally.dissenting_members:
        majority = ", ".join(html.escape(label(m)) for m in tally.majority_members)
        dissent = ", ".join(html.escape(label(m)) for m in tally.dissenting_members)
        alignment = _block(
            "Voting alignment",
            f"<p><strong>Majority:</strong> {majority}</p>"
            f"<p><strong>Dissent:</strong> {dissent}</p>",
        )
    elif tally and tally.unanimous:
        members = ", ".join(html.escape(label(m)) for m in tally.majority_members)
        alignment = _block("Voting alignment", f"<p><strong>Unanimous:</strong> {members}</p>")

    parts = []
    if tally and tally.majority_recommendation:
        parts.append(
            f"<h2>Majority recommendation</h2><p>{html.escape(tally.majority_recommendation)}</p>"
        )
    for member, recommendation in (tally.dissenting_recommendations if tally else {}).items():
        parts.append(
            f"<h2>Dissenting recommendation — {html.escape(label(member))}</h2>"
            f"<p>{html.escape(recommendation)}</p>"
        )
    if not parts:
        for member, recommendation in report.recommendations.items():
            parts.append(f"<h2>{html.escape(label(member))}</h2><p>{html.escape(recommendation)}</p>")
    if report.dissent_objections:
        items = "".join(f"<li>{html.escape(o)}</li>" for o in report.dissent_objections)
        parts.append(f"<h2>Material objections raised by dissent</h2><ul>{items}</ul>")

    return OUTCOME_PAGE.format(
        css=_outcome_css() + "\n  h2 { font-size: 1rem; margin: 1.4rem 0 .4rem; }\n"
            "  main { max-width: 820px; margin: 2rem auto; }\n  ul { padding-left: 1.2rem; }\n"
            "  code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .88em; }\n"
            "  li { margin: .5rem 0; }\n  .muted { color: var(--muted); font-size: .9em; }\n"
            "  ul.docket { list-style: none; padding-left: 0; }\n"
            "  ul.docket li { display: flex; gap: .6rem; align-items: baseline; }\n"
            "  ul.docket .out > span:first-child { color: var(--muted); }",
        status=html.escape(str(report.status)),
        status_label=html.escape(str(report.status).replace("_", " ").title()),
        case_id=html.escape(report.case_id),
        rounds=report.rounds,
        question_type=html.escape(str(report.question_type)),
        roster=render_roster(roster),
        alignment=alignment,
        body="".join(parts),
        disputes=render_disputes(report),
        changes=render_changes(report),
        evidence=render_evidence(report),
    )


def _announce(url: str) -> None:
    print(f"Composer opened at {url}", file=sys.stderr)


def _launch(url: str) -> None:
    _announce(url)
    webbrowser.open(url)


def compose_problem(
    initial: str = "", *, launch: Callable[[str], object] | None = None, roster=None
) -> str | None:
    """Serve a composer page on loopback and wait. Returns the text, or None if cancelled.

    `launch` receives the URL; injected in tests instead of opening a browser.
    """
    token = secrets.token_urlsafe(16)
    state: dict[str, str | None] = {"text": None}
    done = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def _authorized(self) -> bool:
            given = parse_qs(urlparse(self.path).query).get("t", [""])[0]
            return secrets.compare_digest(given, token)

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self._authorized():
                self._send(403, b"forbidden", "text/plain; charset=utf-8")
                return
            page = render_page(f"/?t={token}", initial, roster).encode("utf-8")
            self._send(200, page, "text/html; charset=utf-8")

        def do_POST(self):
            if not self._authorized():
                self._send(403, b"forbidden", "text/plain; charset=utf-8")
                return
            length = int(self.headers.get("Content-Length") or 0)
            try:
                payload = json.loads(self.rfile.read(length) or b"{}")
            except json.JSONDecodeError:
                self._send(400, b"bad request", "text/plain; charset=utf-8")
                return
            state["text"] = payload.get("text", "") if payload.get("action") == "submit" else None
            self._send(200, b'{"ok":true}', "application/json")
            self.wfile.flush()
            done.set()

        def log_message(self, *args):  # keep the terminal clean
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_port}/?t={token}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        (launch or _launch)(url)
        # Poll so Ctrl+C stays responsive while waiting for the browser.
        while not done.wait(0.2):
            pass
    except KeyboardInterrupt:
        return None
    finally:
        server.shutdown()
        server.server_close()
    return state["text"]
