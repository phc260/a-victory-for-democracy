from __future__ import annotations
import asyncio
import os
from dataclasses import replace
from enum import StrEnum
from pathlib import Path
import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from avfd import __version__
from avfd.agents import (
    AntCliAgent,
    ClaudeApiAgent,
    ClaudeCodeAgent,
    CodexAgent,
    GeminiApiAgent,
    GeminiCliAgent,
    OpenAIAgent,
)
from avfd.agents.ant import Identity
from avfd.agents.cli_common import CommandBacked
from avfd.appointment import RECUSED, CommitteePolicy
from avfd.engine import Committee, QuorumError
from avfd.input import InputError, resolve_problem, summarize
from avfd.models import (
    Appointment,
    Chamber,
    CommitteeRoster,
    DisputeStatus,
    QuestionType,
    RatificationOutcome,
)
from avfd.notes import NOTE_JSON, NOTE_MARKDOWN, ImplementationNoteError, ratify_implementation_note
from avfd.question import Classification, classify, stated
from avfd.storage import case_path
from avfd.voting import SOLE_MEMBER

app = typer.Typer(help="A Victory for Democracy — adversarial multi-agent deliberation for tangled problems.")
console = Console()


class QuestionChoice(StrEnum):
    """How the question type is decided for one case."""
    AUTO = "auto"
    GENERAL = "general"
    ENGINEERING = "engineering"
    MIXED = "mixed"

    @property
    def question_type(self) -> QuestionType | None:
        return {
            QuestionChoice.GENERAL: QuestionType.GENERAL_DELIBERATION,
            QuestionChoice.ENGINEERING: QuestionType.ENGINEERING,
            QuestionChoice.MIXED: QuestionType.MIXED,
        }.get(self)


# The smallest Committee that may sit. One: a question that enfranchises a single
# attached member is answered by that member, and the record says it was a room of
# one (see `voting.status_for`). Raise it with --quorum to insist on a larger room.
MINIMUM_QUORUM = 1

# Members this deployment insists on. Empty by default: a provider that is not
# installed, or has no credential, is an absent capability rather than a
# misconfiguration, and AVFD sits with whoever is actually there. An operator who
# needs a particular member present says so —
#     AVFD_REQUIRED_MEMBERS=ant,codex
# — and a case that cannot seat one stops instead of quietly proceeding without it.
REQUIRED_MEMBERS_ENV = "AVFD_REQUIRED_MEMBERS"

# The standing appointment policy for this deployment.
#
#     Capability determines who may serve. Policy determines who does serve.
#
# Claude Code is the implementation agent. It is barred from a seat for two reasons
# that have nothing to do with what it can do: its context is wanted for the work
# rather than for the argument about the work, and an agent that wrote the code under
# review is the wrong agent to vote on whether the code is right. Neither reason
# stops it giving evidence, so it is summoned as a witness and named as an executor —
# it just does not vote on what it found.
#
# Not permanent, and not a property of the agent: `--allow-member claude` seats it for
# a case where the Prime Minister judges that appropriate.
CLAUDE_CODE_RESERVED = (
    "reserved for implementation work, and would be judging code it may have written; "
    "summoned as a witness rather than seated"
)
DEFAULT_POLICY = CommitteePolicy(excluded_members={"claude": CLAUDE_CODE_RESERVED})


def required_members() -> list[str]:
    return [name.strip() for name in os.environ.get(REQUIRED_MEMBERS_ENV, "").split(",") if name.strip()]


def all_adapters():
    """Every adapter AVFD knows how to attach, configured or not.

    General-purpose deliberators first: on a question of judgement they are the
    Committee, and the coding agents stand down.
    """
    return [
        AntCliAgent(),
        ClaudeApiAgent(),
        OpenAIAgent(),
        GeminiApiAgent(),
        ClaudeCodeAgent(),
        CodexAgent(),
        GeminiCliAgent(),
    ]


def default_agents():
    # Everything attached to AVFD. Configuration, not protocol — the deliberation
    # rules themselves never name a provider, and nothing here decides who votes:
    # that follows from each agent's capabilities and the question being asked.
    #
    # Attachment is what the machine actually has. An API deliberator with no
    # credential, and a CLI that is not installed, are both simply not attached,
    # rather than attached and permanently absent: an unconfigured provider is not a
    # missing member, and no session should be reported as degraded for want of a
    # provider this deployment never had. Install the CLI, or set ANTHROPIC_API_KEY,
    # OPENAI_API_KEY, or GEMINI_API_KEY, to seat one.
    return [a for a in all_adapters() if a.configured]


def check_required(roster: CommitteeRoster) -> list[str]:
    """Required members that are not participating in this case, if any."""
    return [name for name in required_members() if name not in roster.participating_members]


def no_committee(roster: CommitteeRoster) -> None:
    """Stop if no Committee can be formed for this question.

    Reported as a referral rather than as a fault. A question whose chamber cannot
    reach quorum has not failed — it has produced the honest answer that this
    deployment holds nobody appointed to hear it, which is the Prime Minister's to
    resolve by appointing someone or by authorising the other chamber to sit.
    """
    if roster.has_quorum:
        return
    console.print(
        f"[red]No Committee could be formed for a {roster.question_type} question: "
        f"{len(roster.participating_members)}/{roster.minimum_quorum} participating.[/red]"
    )
    console.print(
        "[yellow]The matter is referred to the Prime Minister. Appoint a member with "
        "--allow-member, or authorise the other chamber with --allow-fallback.[/yellow]"
    )
    raise typer.Exit(2)


def require(roster: CommitteeRoster) -> None:
    """Stop the case if a member this deployment insists on is not there.

    Only members the operator named. An absent provider nobody required is a
    capability this deployment does not have, and the Committee sits without it.
    """
    absent = check_required(roster)
    if absent:
        console.print(
            f"[red]Required member(s) not participating: {', '.join(absent)}. "
            f"Set {REQUIRED_MEMBERS_ENV} to change what this deployment insists on.[/red]"
        )
        raise typer.Exit(2)


def attachment(adapter) -> str:
    """Whether an adapter is attached, and — where it is not — what is missing.

    A provider AVFD cannot reach is a capability this deployment does not have. The
    doctor says which one, so the operator can install a CLI or set a credential
    rather than reading an absence as a fault.
    """
    if adapter.configured:
        return "yes"
    if isinstance(adapter, AntCliAgent):
        # The one adapter whose command name is shared with an unrelated tool. Say
        # which of the three states this machine is in, since the fix differs: install
        # it, point AVFD elsewhere, or nothing at all.
        colour = "yellow" if adapter.identity is Identity.APACHE else "dim"
        return f"[{colour}]{adapter.identity}[/{colour}]"
    missing = "not installed" if isinstance(adapter, CommandBacked) else "no credential"
    return f"[dim]{missing}[/dim]"


def render_limit(value: int | None) -> str:
    """How a ceiling reads in the terminal.

    Only `None` is unbounded. Zero is a limit, and the strictest one there is — no
    witness may be called — so folding it in with `None` would print the tightest
    ceiling as the absence of one. Open Government cuts both ways: a limit that did
    not hold must not read as one, and a limit that did must not read as unbounded.
    """
    return "unbounded" if value is None else str(value)


def standing(policy: CommitteePolicy, adapter) -> str:
    """Whether policy lets this agent hold a seat, and what it is instead if not."""
    if policy.appointed(adapter.name):
        return "[yellow]appointed[/yellow]"
    if policy.may_sit(adapter.name):
        return "eligible"
    witness = " · witness" if adapter.profile.has_execution_environment else ""
    return f"[cyan]not appointed{witness}[/cyan]"


def policy_for(
    allow: list[str] | None,
    recuse: list[str] | None,
    *,
    summon: list[str] | None = None,
    allow_fallback: bool = False,
) -> CommitteePolicy:
    """The standing policy, as the Prime Minister has amended it for this case."""
    policy = DEFAULT_POLICY.with_appointments(
        allow=allow, recuse={name: RECUSED for name in (recuse or [])}, summon=summon,
    )
    return replace(policy, allow_fallback=allow_fallback) if allow_fallback else policy


def chamber_of(roster: CommitteeRoster, name: str) -> str:
    chamber = roster.member_chambers.get(name)
    return str(chamber) if chamber else "—"


def print_roster(console: Console, roster: CommitteeRoster, *, title: str = "Committee in session") -> None:
    """Show membership and participation. Both are reported; neither is inferred."""
    table = Table(title=f"{title} — {roster.question_type}")
    table.add_column("Committee member")
    table.add_column("Chamber")
    table.add_column("Status")
    for name in roster.voting_members:
        participating = name in roster.participating_members
        mark = "[green]●[/green]" if participating else "[dim]○[/dim]"
        status = "Participating" if participating else "[dim]Unavailable[/dim]"
        table.add_row(f"{mark} {roster.label(name)}", chamber_of(roster, name), status)
    for name, reason in roster.excluded_members.items():
        # A witness is not simply an absence: it holds a standing in this case, and
        # the Committee needs to know it is there to be asked.
        if name in roster.witnesses:
            status = f"[cyan]Witness[/cyan] [dim](non-voting) — {reason}[/dim]"
            mark = f"[cyan]◇[/cyan] {roster.label(name)}"
        else:
            status = f"[dim]Not seated — {reason}[/dim]"
            mark = f"[dim]· {roster.label(name)}[/dim]"
        table.add_row(mark, chamber_of(roster, name), status)
    console.print(table)

    if roster.franchise_note:
        for line in roster.franchise_note.splitlines():
            console.print(f"[dim]{line}[/dim]")
    if roster.franchise_fallback:
        console.print("[yellow]COMMITTEE STATUS: FALLBACK MEMBERSHIP[/yellow]")
    if roster.degraded and roster.has_quorum:
        console.print("[yellow]COMMITTEE STATUS: DEGRADED[/yellow]")
    if roster.sole_member:
        console.print("[yellow]COMMITTEE STATUS: SOLE MEMBER[/yellow]")
        console.print(f"[dim]{SOLE_MEMBER}[/dim]")
    if roster.appointed_members:
        console.print(
            "[yellow]Appointed by the Prime Minister against standing policy: "
            f"{', '.join(roster.labels(roster.appointed_members))}[/yellow]"
        )
    if roster.witnesses:
        waiting = [w for w in roster.witnesses if w not in roster.summoned_witnesses]
        if waiting:
            console.print(
                f"[dim]Witnesses available: {', '.join(roster.labels(waiting))} — "
                f"not called, and not invoked unless they are.[/dim]"
            )
        if roster.summoned_witnesses:
            console.print(
                f"[cyan]Witnesses summoned: "
                f"{', '.join(roster.labels(roster.summoned_witnesses))} — "
                f"evidence only, no vote.[/cyan]"
            )
    if roster.executors:
        nomination = ", ".join(roster.labels(roster.executors))
        if roster.executor_conflict:
            console.print(
                f"[yellow]Suggested executor: {nomination} — also voting on this case. "
                f"No other agent present can implement it, so this nomination wants "
                f"your approval.[/yellow]"
            )
        else:
            console.print(f"[dim]Suggested executor: {nomination} — carries the decision out.[/dim]")
    console.print(f"Attendance: {roster.attendance}")
    if roster.question_type is QuestionType.MIXED:
        seats = ", ".join(f"{c}: {len(roster.chamber_members(c))}" for c in (Chamber.GENERAL, Chamber.ENGINEERING))
        console.print(f"Joint committee: {seats}")
    if not roster.has_quorum:
        console.print(f"[red]Quorum: {len(roster.participating_members)}/{roster.minimum_quorum} — NOT MET[/red]")


def print_classification(console: Console, classification: Classification) -> None:
    """Say which committee is being convened, and on what reading."""
    console.print(f"[bold]Question type:[/bold] {classification.question_type}")
    console.print(f"[dim]{classification.rationale}[/dim]")
    if classification.automatic and not classification.confident:
        console.print(
            "[dim]Read from the wording, not from the substance. "
            "Override with --question-type if this is the wrong committee.[/dim]"
        )


def print_evidence(console: Console, report) -> None:
    """List the artifacts the Committee was shown, attributed to whoever produced them."""
    if not report.evidence:
        return
    roster = report.committee
    label = roster.label if roster else (lambda n: n)
    console.print("\n[bold]Evidence on the record:[/bold]")
    for item in report.evidence:
        # No square brackets around the kind or stance: rich reads a lowercase
        # bracketed word as a style tag and eats it.
        console.print(
            f"- [bold]{item.id}[/bold] · {escape(str(item.kind))} · {label(item.agent)} "
            f"(round {item.round}, {escape(str(item.stance))})"
        )
        console.print(f"  {escape(item.finding)}")
        if item.command:
            console.print(f"  [dim]$ {escape(item.command)}[/dim]")
        if item.bears_on or item.answers:
            bears = ", ".join(item.bears_on)
            addressed = " ".join(filter(None, [
                f"bears on {bears}" if bears else "",
                f"answers {item.answers}" if item.answers else "",
            ]))
            console.print(f"  [dim]{escape(addressed)}[/dim]")


def print_disputes(console: Console, report) -> None:
    """What the Committee established it disagreed about, and what became of it."""
    if not report.disputed_questions:
        return
    console.print("\n[bold]Disputed questions:[/bold]")
    for question in report.disputed_questions:
        settled = question.status is DisputeStatus.RESOLVED
        mark = "[green]✓[/green]" if settled else "[yellow]○[/yellow]"
        console.print(f"{mark} [bold]{question.id}[/bold] {escape(question.question)}")
        console.print(f"  [dim]{escape(str(question.status))}[/dim]")

    unresolved = report.unresolved_questions
    if unresolved:
        console.print(
            f"\n[yellow]{len(unresolved)} of {len(report.disputed_questions)} disputed "
            f"questions were not settled by this deliberation.[/yellow]"
        )


def print_changes(console: Console, report) -> None:
    """Who changed their mind, and on what. Changing it under evidence is the point."""
    changed = report.minds_changed
    if not changed:
        return
    roster = report.committee
    label = roster.label if roster else (lambda n: n)
    console.print("\n[bold]Positions changed:[/bold]")
    for change in changed:
        console.print(
            f"- {escape(label(change.agent))} (round {change.round}): "
            f"{escape(change.previous_recommendation)} → {escape(change.revised_recommendation)}"
        )
        console.print(
            f"  [dim]confidence {change.confidence_before} → {change.confidence_after} "
            f"({escape(str(change.shift))})[/dim]"
        )
        if change.reason:
            console.print(f"  [dim]{escape(change.reason)}[/dim]")
        if change.prompted_by:
            console.print(f"  [dim]prompted by {escape(', '.join(change.prompted_by))}[/dim]")


def print_outcome(console: Console, report) -> None:
    """Report the result, with dissent kept in view rather than summarized away."""
    roster = report.committee
    label = roster.label if roster else (lambda n: n)
    console.print(f"\n[bold]{report.status}[/bold]")
    console.print(f"Case: {report.case_id} | Rounds: {report.rounds} | Question: {report.question_type}")
    if report.terminated_at_limit:
        console.print(
            f"[yellow]Concluded at the round limit ({report.rounds}). The Committee did not "
            f"agree to conclude; this is what it held when the time ran out.[/yellow]"
        )
    if report.tally and report.tally.abstaining_members:
        stated = ", ".join(
            f"{escape(label(m))} ({escape(str(d))})" for m, d in report.tally.abstentions.items()
        )
        console.print(f"[dim]Voting for no motion: {stated}[/dim]")
    if roster and roster.degraded:
        console.print(
            f"[yellow]Degraded session — attendance {roster.attendance}. "
            f"This is not a finding of the full Committee.[/yellow]"
        )
    if roster and roster.franchise_fallback:
        console.print(
            "[yellow]Fallback membership — the preferred Committee for this kind of "
            "question could not be formed.[/yellow]"
        )
    if roster and roster.sole_member:
        console.print(f"[yellow]{SOLE_MEMBER}[/yellow]")

    if report.motions:
        console.print("\n[bold]Motions before the Committee:[/bold]")
        for motion in report.motions:
            carried = report.tally and motion.id == report.tally.majority_motion
            mark = "[green]✓[/green]" if carried else " "
            supporters = ", ".join(escape(label(m)) for m in motion.supported_by) or "—"
            console.print(f"{mark} [bold]{motion.id}[/bold] {escape(motion.text)}")
            console.print(f"  [dim]supported by {supporters}[/dim]")

    tally = report.tally
    if tally and tally.majority_members and tally.dissenting_members:
        console.print("\n[bold]Majority:[/bold] " + ", ".join(escape(label(m)) for m in tally.majority_members))
        console.print("[bold]Dissent:[/bold] " + ", ".join(escape(label(m)) for m in tally.dissenting_members))
        console.print(f"\n[bold]Majority recommendation:[/bold]\n{escape(tally.majority_recommendation or '')}")
        for member, recommendation in tally.dissenting_recommendations.items():
            console.print(
                f"\n[bold]Dissenting recommendation ({escape(label(member))}):[/bold]\n{escape(recommendation)}"
            )
        if report.dissent_objections:
            console.print("\n[bold]Material objections raised by dissent:[/bold]")
            for objection in report.dissent_objections:
                console.print(f"- {escape(objection)}")
    else:
        for agent, recommendation in report.recommendations.items():
            console.print(f"[bold]{escape(label(agent))}[/bold]: {escape(recommendation)}")

    if report.confidence:
        console.print(
            f"\n[dim]Stated confidence behind this recommendation: {report.confidence} "
            f"(the members' own average, not a probability)[/dim]"
        )
    print_disputes(console, report)
    print_changes(console, report)
    print_evidence(console, report)
    if report.unfalsifiable_claims:
        console.print(
            f"\n[dim]{len(report.unfalsifiable_claims)} claim(s) were advanced with no "
            f"stated way to refute them.[/dim]"
        )
    if not report.opening_intact:
        console.print("\n[red]The sealed opening positions no longer match their digests.[/red]")


@app.command()
def doctor(
    question: QuestionChoice = typer.Option(
        QuestionChoice.AUTO, "--question-type", "-q",
        help="Show the Committee that would sit on this kind of question.",
    ),
    quorum: int = typer.Option(
        MINIMUM_QUORUM, "--quorum", min=1,
        help="Smallest Committee that may sit. Raise it to insist on a larger room.",
    ),
    allow_member: list[str] = typer.Option(
        None, "--allow-member",
        help="Appoint an agent standing policy would not seat. Repeatable.",
    ),
):
    """Check who is attached, what each member can do, and which questions it may vote on."""
    console.print(f"[bold]A Victory for Democracy v{__version__}[/bold]")

    capabilities = Table(title="Attached agents")
    capabilities.add_column("Agent")
    capabilities.add_column("Chamber")
    capabilities.add_column("Capabilities")
    capabilities.add_column("Attached")
    capabilities.add_column("Standing")
    policy = policy_for(allow_member, None)
    for adapter in all_adapters():
        capabilities.add_row(
            adapter.label,
            str(adapter.chamber),
            ", ".join(str(c) for c in adapter.profile.capabilities),
            attachment(adapter),
            standing(policy, adapter),
        )
    console.print(capabilities)
    console.print(
        "[dim]Capability determines who may serve. Policy determines who does serve.[/dim]"
    )
    limits = policy.limits
    console.print(
        f"[dim]Limits: max_rounds={limits.max_rounds}"
        f", max_witness_calls={render_limit(limits.max_witness_calls)}"
        f"; witnesses attend on summons"
        f"; fallback to the other chamber {'authorised' if policy.allow_fallback else 'not authorised'}."
        f"[/dim]"
    )

    if required_members():
        console.print(
            f"[dim]Required members ({REQUIRED_MEMBERS_ENV}): "
            f"{', '.join(required_members())}[/dim]"
        )

    committee = Committee(default_agents(), min_quorum=quorum, policy=policy)
    for question_type in ([question.question_type] if question.question_type else list(QuestionType)):
        roster = asyncio.run(committee.survey(question_type))
        print_roster(console, roster, title="Committee roster")
        for name in check_required(roster):
            # Named as a shortfall, not as an error: doctor reports, it does not refuse.
            console.print(f"[yellow]Required member not participating: {name}[/yellow]")


@app.command()
def consider(
    problem: str = typer.Argument(None, help="The tangled problem for the Committee to consider."),
    file: Path = typer.Option(None, "--file", "-f", help="Read the problem from a file ('-' for stdin)."),
    gui: bool = typer.Option(False, "--gui", "-g", help="Compose the problem in a window."),
    question: QuestionChoice = typer.Option(
        QuestionChoice.AUTO, "--question-type", "-q",
        help="Which committee hears the question. 'auto' reads it from the problem statement.",
    ),
    max_rounds: int = typer.Option(3, min=1, max=10, help="Hard deliberation limit."),
    quorum: int = typer.Option(
        MINIMUM_QUORUM, "--quorum", min=1,
        help="Smallest Committee that may sit. Raise it to insist on a larger room.",
    ),
    allow_member: list[str] = typer.Option(
        None, "--allow-member",
        help="Appoint an agent standing policy would not seat, for this case. Repeatable.",
    ),
    recuse: list[str] = typer.Option(
        None, "--recuse",
        help="Withdraw a member's seat for this case — it may still give evidence. Repeatable.",
    ),
    summon: list[str] = typer.Option(
        None, "--summon",
        help="Call a witness to attend from the opening round. Repeatable.",
    ),
    allow_fallback: bool = typer.Option(
        False, "--allow-fallback",
        help="Authorise seating the other chamber if the right one cannot reach quorum.",
    ),
    root: Path = typer.Option(Path.cwd(), help="Directory in which .avfd case records are stored."),
):
    """Convene the Committee and submit a recommendation.

    Membership depends on the question. A design, policy, or risk question is heard by
    the general-purpose deliberators; a question about what the code actually does is
    heard by the members that can run it; a question containing both sits before a
    joint Committee.

    Whoever is actually attached sits. A question that enfranchises one member is
    heard by that member and reported as a room of one; no member is seated merely
    to make the Committee a more comfortable size.

    Capability is not entitlement. An agent standing policy does not appoint holds no
    seat however capable it is, and is offered to the Committee as a witness instead:
    it answers the disputed questions with artifacts and takes no part in the vote.
    Seat one for this case with --allow-member, or withdraw a seat with --recuse.

    With no problem given on an interactive terminal, a composer window opens.
    """
    committee = Committee(
        default_agents(), max_rounds=max_rounds, min_quorum=quorum, root=root,
        policy=policy_for(allow_member, recuse, summon=summon, allow_fallback=allow_fallback),
    )

    # Survey before composing: a member being absent should be known before you
    # spend effort writing the problem, not after. With --question-type auto the
    # question is not known yet, so the default committee is shown provisionally and
    # confirmed once the problem has been read.
    provisional = question.question_type or QuestionType.GENERAL_DELIBERATION
    roster = asyncio.run(committee.survey(provisional))
    print_roster(console, roster)
    if question is QuestionChoice.AUTO:
        console.print("[dim]Provisional — membership is confirmed once the problem has been read.[/dim]")
    else:
        # A stated question type makes this roster final, so a shortfall can be
        # reported before any effort is spent writing the problem. Under `auto` it
        # cannot: the provisional committee may not be the one that sits, and a
        # committee that cannot be formed for a *general* question says nothing about
        # the engineering one the problem may turn out to be.
        no_committee(roster)
        require(roster)

    def compose(initial: str) -> str | None:
        # Imported lazily so no command pays for the composer unless it is used.
        from avfd.gui import compose_problem
        return compose_problem(initial, roster=roster)

    try:
        # A problem given alongside --gui seeds the window rather than being discarded,
        # so you can start a thought in the shell and finish it in the editor.
        statement = resolve_problem(
            problem, file=file, use_gui=gui, compose=compose, initial=problem or ""
        )
    except InputError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2)

    if statement is None:
        console.print("[yellow]Cancelled. The Committee was not convened.[/yellow]")
        raise typer.Exit(0)

    console.print(f"[dim]Problem: {summarize(statement)}[/dim]")

    classification = (
        classify(statement) if question is QuestionChoice.AUTO else stated(question.question_type)
    )
    print_classification(console, classification)

    # The question turned out to belong to a different committee than the one shown.
    # Re-form it rather than letting the wrong room answer.
    if classification.question_type is not roster.question_type:
        roster = asyncio.run(committee.survey(classification.question_type))
        print_roster(console, roster, title="Committee convened")

    # One gate, whichever path reached it: the Committee that will actually hear the
    # question must be able to sit, and must hold whoever this deployment insists on.
    no_committee(roster)
    require(roster)

    async def run():
        try:
            report = await committee.consider(statement, roster=roster)
        except QuorumError as exc:
            # The message now carries whatever the adapter raised, which is text an
            # agent produced: escaped, or rich eats the bracketed half of it.
            console.print(f"[red]{escape(str(exc))}[/red]")
            if exc.case_path is not None:
                console.print(
                    f"[dim]The proceeding stopped here. Record: {exc.case_path}"
                    f" (see membership.json for who left, when, and why)[/dim]"
                )
            raise typer.Exit(2)
        print_outcome(console, report)

        # A static outcome page, so the final voting alignment can be read in the
        # browser rather than scrolled past in a terminal.
        from avfd.gui import render_outcome_page
        page = case_path(root, report.case_id) / "outcome.html"
        page.write_text(render_outcome_page(report), encoding="utf-8")
        console.print(f"\n[dim]Outcome page: {page}[/dim]")
        if gui:
            typer.launch(page.as_uri())

        console.print("\n[italic]The Committee advises. The Prime Minister decides.[/italic]")
        console.print("A victory for democracy.")
    asyncio.run(run())


@app.command("implementation-note")
def implementation_note(
    case_id: str = typer.Argument(..., help="Case whose unanimous recommendation should be written up."),
    root: Path = typer.Option(Path.cwd(), help="Directory in which .avfd case records are stored."),
):
    """Draft an Implementation Note for a unanimous case and put it to one ratification vote."""
    async def run():
        try:
            record = await ratify_implementation_note(default_agents(), case_id, root=root)
        except ImplementationNoteError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(2)

        ratified = record.outcome is RatificationOutcome.RATIFIED
        colour = "green" if ratified else "yellow"
        console.print(f"\n[bold {colour}]{record.outcome}[/bold {colour}]")
        console.print(f"Case: {record.case_id} | Drafted by: {record.note.provenance.drafted_by}")
        for review in record.reviews:
            verdict = "approved" if review.is_approval else "objected"
            console.print(f"[bold]{review.agent}[/bold]: {verdict}")
            for objection in review.objections:
                console.print(f"  - {objection}")

        case_dir = case_path(root, record.case_id)
        console.print(f"\nRecord: {case_dir / NOTE_JSON}")
        if ratified:
            console.print(f"Note:   {case_dir / NOTE_MARKDOWN}")
        else:
            console.print("[yellow]The note was not ratified. No revision round is attempted.[/yellow]")

        console.print("\n[italic]The Committee advises. The Prime Minister decides.[/italic]")
        if not ratified:
            raise typer.Exit(1)
    asyncio.run(run())


if __name__ == "__main__":
    app()
