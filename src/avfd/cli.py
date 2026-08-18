from __future__ import annotations
import asyncio
from enum import StrEnum
from pathlib import Path
import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from avfd import __version__
from avfd.agents import (
    ClaudeApiAgent,
    ClaudeCodeAgent,
    CodexAgent,
    GeminiApiAgent,
    GeminiCliAgent,
    OpenAIAgent,
)
from avfd.engine import Committee, QuorumError
from avfd.input import InputError, resolve_problem, summarize
from avfd.models import (
    Chamber,
    CommitteeRoster,
    DisputeStatus,
    QuestionType,
    RatificationOutcome,
)
from avfd.notes import NOTE_JSON, NOTE_MARKDOWN, ImplementationNoteError, ratify_implementation_note
from avfd.question import Classification, classify, stated
from avfd.storage import case_path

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


def all_adapters():
    """Every adapter AVFD knows how to attach, configured or not.

    General-purpose deliberators first: on a question of judgement they are the
    Committee, and the coding agents stand down.
    """
    return [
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
    # An API deliberator with no credential in the environment is not attached at
    # all, rather than attached and permanently absent: an unconfigured provider is
    # not a missing member. Set ANTHROPIC_API_KEY, OPENAI_API_KEY, or GEMINI_API_KEY
    # to seat one.
    #
    # The Gemini CLI adapter is complete and tested but left unattached while there
    # is no subscription; attaching an absent member would report every engineering
    # session as degraded. Add GeminiCliAgent() to seat it — nothing else changes.
    attached = [a for a in all_adapters() if not isinstance(a, GeminiCliAgent)]
    return [a for a in attached if a.configured]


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
        table.add_row(f"[dim]· {roster.label(name)}[/dim]", chamber_of(roster, name), f"[dim]Not seated — {reason}[/dim]")
    console.print(table)

    if roster.franchise_note:
        for line in roster.franchise_note.splitlines():
            console.print(f"[dim]{line}[/dim]")
    if roster.franchise_fallback:
        console.print("[yellow]COMMITTEE STATUS: FALLBACK MEMBERSHIP[/yellow]")
    if roster.degraded and roster.has_quorum:
        console.print("[yellow]COMMITTEE STATUS: DEGRADED[/yellow]")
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
):
    """Check who is attached, what each member can do, and which questions it may vote on."""
    console.print(f"[bold]A Victory for Democracy v{__version__}[/bold]")

    capabilities = Table(title="Attached agents")
    capabilities.add_column("Agent")
    capabilities.add_column("Chamber")
    capabilities.add_column("Capabilities")
    capabilities.add_column("Attached")
    for adapter in all_adapters():
        capabilities.add_row(
            adapter.label,
            str(adapter.chamber),
            ", ".join(str(c) for c in adapter.profile.capabilities),
            "yes" if adapter.configured else "[dim]not configured[/dim]",
        )
    console.print(capabilities)

    committee = Committee(default_agents(), min_quorum=2)
    for question_type in ([question.question_type] if question.question_type else list(QuestionType)):
        roster = asyncio.run(committee.survey(question_type))
        print_roster(console, roster, title="Committee roster")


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
    root: Path = typer.Option(Path.cwd(), help="Directory in which .avfd case records are stored."),
):
    """Convene the Committee and submit a recommendation.

    Membership depends on the question. A design, policy, or risk question is heard by
    the general-purpose deliberators; a question about what the code actually does is
    heard by the members that can run it; a question containing both sits before a
    joint Committee.

    With no problem given on an interactive terminal, a composer window opens.
    """
    committee = Committee(default_agents(), max_rounds=max_rounds, min_quorum=2, root=root)

    # Survey before composing: a member being absent should be known before you
    # spend effort writing the problem, not after. With --question-type auto the
    # question is not known yet, so the default committee is shown provisionally and
    # confirmed once the problem has been read.
    provisional = question.question_type or QuestionType.GENERAL_DELIBERATION
    roster = asyncio.run(committee.survey(provisional))
    print_roster(console, roster)
    if question is QuestionChoice.AUTO:
        console.print("[dim]Provisional — membership is confirmed once the problem has been read.[/dim]")
    if not roster.has_quorum:
        console.print(
            f"[red]Committee quorum not met: "
            f"{len(roster.participating_members)}/{roster.minimum_quorum} participating[/red]"
        )
        raise typer.Exit(2)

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
        if not roster.has_quorum:
            console.print(
                f"[red]Committee quorum not met for a {classification.question_type} question: "
                f"{len(roster.participating_members)}/{roster.minimum_quorum} participating[/red]"
            )
            raise typer.Exit(2)

    async def run():
        try:
            report = await committee.consider(statement, roster=roster)
        except QuorumError as exc:
            console.print(f"[red]{exc}[/red]")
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
