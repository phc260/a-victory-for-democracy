"""Committee sessions: full, degraded, and divided.

Who is seated depends on what this machine can reach, so the attachment tests say so
explicitly rather than reading the developer's PATH. Gemini is implemented and tested
here as a third member because the engine must handle a third seat correctly the
moment it is added — majority-with-dissent needs three to mean anything.
"""
import json

import pytest

from avfd.agents import ClaudeCodeAgent, CodexAgent, GeminiApiAgent, GeminiCliAgent
from avfd.agents import cli_common
from avfd.agents.prompting import challenge_prompt, committee_context_block, proposal_prompt, revision_prompt
from avfd.cli import default_agents
from avfd.engine import Committee, QuorumError
from avfd.gui import render_outcome_page, render_page
from avfd.models import (
    Capability,
    Chamber,
    Claim,
    CommitteeContext,
    CommitteeRoster,
    Position,
    TerminalStatus,
)
from avfd.voting import status_for, tally_votes
from fakes import FakeAgent, UnavailableFake

BUNDLE = "Bundle the model"
DOWNLOAD = "Download on first launch"


def trio(a=BUNDLE, b=BUNDLE, c=BUNDLE):
    """Three members, each with its own recommendation."""
    return [FakeAgent("claude", a), FakeAgent("codex", b), FakeAgent("gemini", c)]


def committee(agents, tmp_path, **kw):
    return Committee(agents, min_quorum=2, root=tmp_path, **kw)


# --- 1. the attached Committee -----------------------------------------------

CREDENTIALS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY")


@pytest.fixture
def no_credentials(monkeypatch):
    for key in CREDENTIALS:
        monkeypatch.delenv(key, raising=False)


@pytest.fixture
def installed(monkeypatch):
    """Control which CLIs this machine is taken to have, so attachment is testable."""
    def install(*commands):
        monkeypatch.setattr(cli_common, "have_command", lambda command: command in commands)
    return install


def test_a_provider_this_machine_lacks_is_not_attached(no_credentials, installed):
    """An unconfigured provider is not a missing member — it is simply not attached.

    Both ways of lacking one are the same fact: no credential, and no command on
    PATH, are absent capabilities rather than configuration errors. Nothing is
    reported as an empty seat for want of a provider this deployment never had.
    """
    installed("claude", "codex")
    agents = default_agents()

    assert [a.name for a in agents] == ["claude", "codex"]
    assert [a.label for a in agents] == ["Claude Code", "Codex"]
    assert all(a.chamber is Chamber.ENGINEERING for a in agents)


def test_a_credential_attaches_a_general_purpose_deliberator(monkeypatch, no_credentials, installed):
    """Seating a reasoning model is setting a key, not editing the protocol."""
    installed("claude", "codex")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    attached = {a.name: a for a in default_agents()}

    assert "gpt" in attached
    assert attached["gpt"].chamber is Chamber.GENERAL
    assert not attached["gpt"].profile.has_execution_environment, "no repository, no shell"


@pytest.fixture
def ant_says(monkeypatch):
    """Control what the local `ant` claims to be, since two tools share the name."""
    def banner(text):
        monkeypatch.setattr("avfd.agents.ant.probe_command", lambda *a, **k: text)
    return banner


def test_a_cli_deliberator_attaches_on_being_installed(no_credentials, installed, ant_says):
    """The deployment with a CLI entitlement and no API billing still has a chamber.

    A general-purpose member is one with no execution environment. How it is reached
    — an API call or a local command — decides nothing about which chamber it sits in.
    """
    installed("ant", "claude", "codex")
    ant_says("Anthropic CLI 1.2.3")
    attached = {a.name: a for a in default_agents()}

    assert "ant" in attached, "no credential is required to attach a CLI member"
    assert attached["ant"].chamber is Chamber.GENERAL
    assert not attached["ant"].profile.has_execution_environment, "no repository, no shell"


def test_a_build_tool_that_answers_to_ant_is_not_a_committee_member(no_credentials, installed, ant_says):
    """Apache Ant has carried that name since 2000, and cannot deliberate.

    Attaching it would produce a member that answers every prompt with a usage
    message, and a deployment that believes it has a general chamber when it has a
    build tool.
    """
    from avfd.agents.ant import AntCliAgent, Identity

    installed("ant", "claude", "codex")
    ant_says("Apache Ant(TM) version 1.10.13 compiled on January 4 2023")

    assert AntCliAgent().identity is Identity.APACHE
    assert "ant" not in {a.name for a in default_agents()}


def test_an_unrecognized_command_named_ant_is_not_attached(no_credentials, installed, ant_says):
    """Silence is not identification. The benefit of the doubt goes to not sitting."""
    from avfd.agents.ant import AntCliAgent, Identity

    installed("ant")
    ant_says("")

    assert AntCliAgent().identity is Identity.UNRECOGNIZED
    assert "ant" not in {a.name for a in default_agents()}


def test_the_ant_adapter_speaks_the_developer_platform_interface(monkeypatch):
    """`ant` is an API client, not a `-p prompt` harness. The prompt goes as a message."""
    from avfd.agents.ant import AntCliAgent

    monkeypatch.setenv("AVFD_ANT_COMMAND", "/home/someone/go/bin/ant")
    monkeypatch.setenv("AVFD_ANT_MODEL", "claude-test-model")

    assert AntCliAgent().argv_for("who governs?") == [
        "/home/someone/go/bin/ant", "messages", "create",
        "--model", "claude-test-model",
        "--max-tokens", "8192",
        "--message", '{"role": "user", "content": "who governs?"}',
    ]


def test_an_api_error_from_ant_is_reported_as_what_the_provider_said():
    """A billing refusal is a fact an operator can act on; a parse error is not."""
    from avfd.agents.ant import reply_text
    from avfd.agents.api_common import ApiError

    envelope = (
        '{"type": "error", "error": {"type": "invalid_request_error", '
        '"message": "Your credit balance is too low to access the Anthropic API."}}'
    )
    with pytest.raises(ApiError, match="credit balance is too low"):
        reply_text(envelope)


def test_ant_reads_the_assistant_text_out_of_a_messages_envelope():
    from avfd.agents.ant import reply_text

    envelope = '{"content": [{"type": "text", "text": "{\\"recommendation\\": \\"Adopt X\\"}"}]}'
    assert reply_text(envelope) == '{"recommendation": "Adopt X"}'


def test_an_uninstalled_cli_is_absent_rather_than_misconfigured(no_credentials, installed):
    """Nothing fails merely because a provider is not installed."""
    installed("codex")
    assert [a.name for a in default_agents()] == ["codex"]


def test_the_coding_agents_carry_an_execution_environment():
    for agent in (ClaudeCodeAgent(), CodexAgent(), GeminiCliAgent()):
        assert agent.profile.has_execution_environment
        assert agent.can(Capability.TEST_EXECUTION) and agent.can(Capability.BENCHMARKING)
        assert agent.can(Capability.DELIBERATE), "a coding agent still deliberates"


def test_a_two_member_session_is_full_not_degraded():
    """An unseated member must not make every session look like a lost seat."""
    roster = CommitteeRoster(
        voting_members=["claude", "codex"],
        participating_members=["claude", "codex"],
        unavailable_members=[],
        minimum_quorum=2,
    )
    assert roster.attendance == "2/2"
    assert roster.degraded is False
    assert "DEGRADED" not in render_page("/?t=x", "", roster)
    assert "FULL" in render_page("/?t=x", "", roster)


def test_the_gemini_cli_is_ready_to_attach_without_further_change(no_credentials, installed):
    """Attaching the Gemini CLI later is installing it, nothing more."""
    gemini = GeminiCliAgent()
    assert gemini.name == "gemini-cli" and gemini.label == "Gemini CLI"
    assert gemini.chamber is Chamber.ENGINEERING

    installed("claude", "codex")
    assert gemini.name not in {a.name for a in default_agents()}

    installed("claude", "codex", "gemini")
    assert gemini.name in {a.name for a in default_agents()}


def test_the_gemini_cli_and_the_gemini_api_sit_in_different_chambers():
    """Same provider, different standing: the harness is what makes the difference."""
    assert GeminiCliAgent().chamber is Chamber.ENGINEERING
    assert GeminiApiAgent().chamber is Chamber.GENERAL


def test_the_gemini_adapter_uses_a_documented_non_interactive_form():
    import inspect
    source = inspect.getsource(GeminiCliAgent._ask)
    assert '"gemini", "-p"' in source.replace("'", '"'), "non-interactive prompt form"


@pytest.mark.asyncio
async def test_all_three_available(tmp_path):
    roster = await committee(trio(), tmp_path).survey()
    assert roster.voting_members == ["claude", "codex", "gemini"]
    assert roster.participating_members == ["claude", "codex", "gemini"]
    assert roster.unavailable_members == []
    assert roster.attendance == "3/3"
    assert roster.degraded is False
    assert roster.has_quorum


# --- 5/6. outcome semantics --------------------------------------------------

@pytest.mark.asyncio
async def test_three_nil_is_unanimous(tmp_path):
    report = await committee(trio(BUNDLE, BUNDLE, BUNDLE), tmp_path).consider("problem")
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert report.tally.unanimous is True
    assert report.tally.dissenting_members == []


@pytest.mark.asyncio
async def test_two_one_is_a_majority_with_preserved_dissent(tmp_path):
    report = await committee(trio(BUNDLE, DOWNLOAD, BUNDLE), tmp_path).consider("problem")

    assert report.status is TerminalStatus.MAJORITY_RECOMMENDATION_WITH_DISSENT
    assert report.tally.majority_members == ["claude", "gemini"]
    assert report.tally.dissenting_members == ["codex"]
    assert report.tally.majority_recommendation == BUNDLE
    assert report.tally.dissenting_recommendations == {"codex": DOWNLOAD}


@pytest.mark.asyncio
async def test_the_dissenter_is_not_edited_out_of_the_record(tmp_path):
    report = await committee(trio(BUNDLE, DOWNLOAD, BUNDLE), tmp_path).consider("problem")
    assert report.recommendations["codex"] == DOWNLOAD, "the dissent survives verbatim"
    assert "codex" in report.participating_agents


def test_three_way_disagreement_is_split_not_a_majority():
    tally = tally_votes({"claude": "A", "codex": "B", "gemini": "C"})
    assert tally.majority_members == []
    assert status_for(tally) is TerminalStatus.SPLIT_RECOMMENDATION


def test_an_even_split_is_not_a_majority():
    tally = tally_votes({"claude": "A", "codex": "B"})
    assert status_for(tally) is TerminalStatus.SPLIT_RECOMMENDATION


def test_wording_differences_do_not_manufacture_dissent():
    tally = tally_votes({"claude": "Bundle it", "codex": "  bundle   IT ", "gemini": "Bundle it"})
    assert tally.unanimous is True


@pytest.mark.asyncio
async def test_insufficient_evidence_is_still_the_members_to_declare(tmp_path):
    agents = trio(BUNDLE, DOWNLOAD, BUNDLE)
    for agent in agents:
        agent.status = TerminalStatus.INSUFFICIENT_EVIDENCE
    report = await committee(agents, tmp_path).consider("problem")
    assert report.status is TerminalStatus.INSUFFICIENT_EVIDENCE


@pytest.mark.asyncio
async def test_the_round_limit_reports_the_motion_that_carried(tmp_path):
    """At the ceiling the disposition is read off the votes, and is deterministic."""
    agents = trio()
    for agent in agents:
        agent.ready = False
    report = await committee(agents, tmp_path, max_rounds=2).consider("problem")

    assert report.rounds == 2 and report.terminated_at_limit is True
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert report.tally.majority_recommendation == BUNDLE


@pytest.mark.asyncio
async def test_a_divided_committee_at_the_limit_refers_upward(tmp_path):
    """Nothing carried, so nothing is reported as carried."""
    agents = trio(BUNDLE, DOWNLOAD, "Ship neither")
    for agent in agents:
        agent.ready = False
    report = await committee(agents, tmp_path, max_rounds=2).consider("problem")

    assert report.terminated_at_limit is True
    assert report.status is TerminalStatus.REFERRED_TO_PRIME_MINISTER
    assert report.tally.majority_members == []


# --- 7/8. degraded and lost quorum ------------------------------------------

@pytest.mark.asyncio
async def test_gemini_absent_gives_a_degraded_two_of_three_session(tmp_path):
    agents = [FakeAgent("claude", BUNDLE), FakeAgent("codex", BUNDLE), UnavailableFake("gemini", BUNDLE)]
    report = await committee(agents, tmp_path).consider("problem")

    assert report.committee.attendance == "2/3"
    assert report.committee.degraded is True
    assert report.committee.voting_members == ["claude", "codex", "gemini"]
    assert report.participating_agents == ["claude", "codex"]


@pytest.mark.asyncio
async def test_a_degraded_agreement_is_not_recorded_as_a_full_committee_finding(tmp_path):
    """2/2 among those present must remain distinguishable from 3/3."""
    degraded = await committee(
        [FakeAgent("claude", BUNDLE), FakeAgent("codex", BUNDLE), UnavailableFake("gemini", BUNDLE)],
        tmp_path / "a",
    ).consider("problem")
    full = await committee(trio(), tmp_path / "b").consider("problem")

    assert degraded.status is full.status is TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert degraded.committee.degraded is True and full.committee.degraded is False
    assert degraded.committee.attendance == "2/3" and full.committee.attendance == "3/3"


@pytest.mark.asyncio
async def test_two_members_unavailable_loses_quorum(tmp_path):
    agents = [FakeAgent("claude", BUNDLE), UnavailableFake("codex", BUNDLE), UnavailableFake("gemini", BUNDLE)]
    with pytest.raises(QuorumError):
        await committee(agents, tmp_path).consider("problem")


@pytest.mark.asyncio
async def test_an_availability_check_that_raises_is_treated_as_absent(tmp_path):
    class Exploding(FakeAgent):
        async def available(self):
            raise RuntimeError("gemini: auth token expired")

    roster = await committee(
        [FakeAgent("claude", BUNDLE), FakeAgent("codex", BUNDLE), Exploding("gemini", BUNDLE)], tmp_path
    ).survey()
    assert roster.unavailable_members == ["gemini"]
    assert roster.has_quorum


# --- 9. a subprocess failure mid-deliberation -------------------------------

@pytest.mark.asyncio
async def test_a_member_failing_mid_case_does_not_crash_the_deliberation(tmp_path):
    class Failing(FakeAgent):
        async def propose(self, context, problem):
            raise RuntimeError("gemini CLI exited 1: quota exceeded")

    agents = [FakeAgent("claude", BUNDLE), FakeAgent("codex", BUNDLE), Failing("gemini", BUNDLE)]
    report = await committee(agents, tmp_path).consider("problem")

    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert report.participating_agents == ["claude", "codex"]
    assert report.committee.degraded is True
    assert "gemini" in report.committee.unavailable_members


@pytest.mark.asyncio
async def test_failures_below_quorum_still_stop_the_committee(tmp_path):
    class Failing(FakeAgent):
        async def propose(self, context, problem):
            raise RuntimeError("CLI exited 1")

    agents = [FakeAgent("claude", BUNDLE), Failing("codex", BUNDLE), Failing("gemini", BUNDLE)]
    with pytest.raises(QuorumError):
        await committee(agents, tmp_path).consider("problem")


# --- 2/3/4. what each phase sees --------------------------------------------

def roster_of(participating=("claude", "codex", "gemini"), unavailable=()):
    return CommitteeRoster(
        voting_members=[*participating, *unavailable],
        participating_members=list(participating),
        unavailable_members=list(unavailable),
        minimum_quorum=2,
        display_names={"claude": "Claude Code", "codex": "Codex", "gemini": "Gemini"},
    )


def ctx(identity="codex", **kw):
    return CommitteeContext(case_id="C1", identity=identity, roster=roster_of(**kw))


def test_context_uses_the_product_names():
    block = committee_context_block(ctx())
    assert "Voting Committee:\n- Claude Code\n- Codex\n- Gemini" in block
    assert "Your identity:\n- Codex" in block
    assert "Your role:\n- Voting Committee Member" in block
    assert "Authority:\n- Advisory only" in block
    assert "Unavailable:\n- None" in block
    assert "The Committee advises.\nThe Prime Minister decides." in block


def test_a_degraded_context_says_so_to_the_members():
    block = committee_context_block(ctx(participating=("claude", "codex"), unavailable=("gemini",)))
    assert "COMMITTEE STATUS: DEGRADED" in block
    assert "Attendance:\n- 2/3" in block
    assert "not agreement of the full Committee" in block.replace("\n", " ")


def test_proposal_knows_the_roster_but_not_the_positions():
    prompt = proposal_prompt(ctx(), "the problem")
    assert "Claude Code" in prompt and "Gemini" in prompt
    assert "Form your initial position independently" in prompt
    assert "OTHER COMMITTEE POSITIONS" not in prompt
    assert BUNDLE not in prompt and DOWNLOAD not in prompt


def test_challenge_names_each_member_and_shows_its_position():
    positions = {
        "claude": Position(recommendation=BUNDLE),
        "codex": Position(recommendation=DOWNLOAD),
        "gemini": Position(recommendation=BUNDLE, claims=[Claim(statement="s", reasoning="r", confidence=0.5)]),
    }
    prompt = challenge_prompt(ctx(identity="codex"), "the problem", positions)
    body = prompt.split("OTHER COMMITTEE POSITIONS")[1]

    assert "Claude Code:" in body and BUNDLE in body
    assert "Gemini:" in body
    assert DOWNLOAD not in body, "a member is not shown its own position as another's"


def test_revision_retains_committee_context():
    prompt = revision_prompt(ctx(), "the problem", Position(recommendation=BUNDLE), [])
    assert prompt.startswith("COMMITTEE CONTEXT")
    assert "Voting Committee:" in prompt
    assert "You remain a voting Committee member." in prompt
    assert "Unresolved disagreement is preferable to artificial consensus." in prompt


# --- 10/11. persistence ------------------------------------------------------

@pytest.mark.asyncio
async def test_attendance_is_persisted_with_the_case(tmp_path):
    agents = [FakeAgent("claude", BUNDLE), FakeAgent("codex", BUNDLE), UnavailableFake("gemini", BUNDLE)]
    report = await committee(agents, tmp_path).consider("problem")
    case_dir = tmp_path / ".avfd" / "cases" / report.case_id

    saved = json.loads((case_dir / "case.json").read_text())["committee"]
    assert saved["voting_members"] == ["claude", "codex", "gemini"]
    assert saved["attendance"] == "2/3" and saved["degraded"] is True

    persisted = json.loads((case_dir / "report.json").read_text())
    assert persisted["committee"]["attendance"] == "2/3"
    assert persisted["status"] == "UNANIMOUS_RECOMMENDATION"


@pytest.mark.asyncio
async def test_the_dissent_is_persisted(tmp_path):
    report = await committee(trio(BUNDLE, DOWNLOAD, BUNDLE), tmp_path).consider("problem")
    saved = json.loads(
        (tmp_path / ".avfd" / "cases" / report.case_id / "report.json").read_text()
    )
    assert saved["status"] == "MAJORITY_RECOMMENDATION_WITH_DISSENT"
    assert saved["tally"]["dissenting_members"] == ["codex"]
    assert saved["tally"]["dissenting_recommendations"] == {"codex": DOWNLOAD}


def test_a_v010_report_without_tally_or_roster_still_loads(tmp_path):
    """Records written before three-member semantics remain readable."""
    from avfd.notes import load_report

    case_dir = tmp_path / ".avfd" / "cases" / "20260101T000000Z"
    case_dir.mkdir(parents=True)
    (case_dir / "report.json").write_text(json.dumps({
        "case_id": "20260101T000000Z", "problem": "p", "status": "UNANIMOUS_RECOMMENDATION",
        "rounds": 1, "participating_agents": ["claude", "codex"],
        "recommendations": {"claude": "X", "codex": "X"}, "rationale": "r",
    }), encoding="utf-8")

    report = load_report(tmp_path, "20260101T000000Z")
    assert report.committee is None and report.tally is None
    assert report.participating_agents == ["claude", "codex"]


# --- 12. the GUI shows full vs degraded -------------------------------------

def test_the_composer_marks_a_full_committee():
    page = render_page("/?t=x", "", roster_of())
    assert "FULL" in page
    assert "Attendance: 3/3" in page
    for label in ("Claude Code", "Codex", "Gemini"):
        assert label in page


def test_the_composer_marks_a_degraded_committee():
    page = render_page("/?t=x", "", roster_of(participating=("claude", "codex"), unavailable=("gemini",)))
    assert "DEGRADED" in page
    assert "Attendance: 2/3" in page
    panel = page.split('class="roster"')[1].split("</div>")[0]
    assert "Unavailable" in panel


@pytest.mark.asyncio
async def test_the_outcome_page_shows_the_voting_alignment(tmp_path):
    report = await committee(trio(BUNDLE, DOWNLOAD, BUNDLE), tmp_path).consider("problem")
    report.committee.display_names = {"claude": "Claude Code", "codex": "Codex", "gemini": "Gemini"}
    page = render_outcome_page(report)

    assert "Majority Recommendation With Dissent" in page
    assert "Claude Code" in page and "Gemini" in page
    assert "Dissent:" in page and "Codex" in page
    assert BUNDLE in page and DOWNLOAD in page


@pytest.mark.asyncio
async def test_the_outcome_page_shows_a_degraded_session(tmp_path):
    agents = [FakeAgent("claude", BUNDLE), FakeAgent("codex", BUNDLE), UnavailableFake("gemini", BUNDLE)]
    report = await committee(agents, tmp_path).consider("problem")
    page = render_outcome_page(report)

    assert "DEGRADED" in page
    assert "Attendance: 2/3" in page
