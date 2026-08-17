from __future__ import annotations
import asyncio
from pathlib import Path
import typer
from rich.console import Console
from rich.table import Table
from avfd import __version__
from avfd.agents import ClaudeAgent, CodexAgent, GeminiAgent
from avfd.engine import Committee, QuorumError
from avfd.input import InputError, resolve_problem, summarize
from avfd.models import CommitteeRoster, RatificationOutcome
from avfd.notes import NOTE_JSON, NOTE_MARKDOWN, ImplementationNoteError, ratify_implementation_note
from avfd.storage import case_path

app = typer.Typer(help="A Victory for Democracy — adversarial multi-agent deliberation for tangled problems.")
console = Console()


def default_agents():
    # The seated Committee. Configuration, not protocol — the deliberation rules
    # themselves never name a provider.
    #
    # Gemini is implemented and ready (see agents/gemini.py) but is not seated
    # while there is no subscription: seating it would report every session as a
    # degraded 2/3 rather than a full Committee of two. To seat it, add
    # GeminiAgent() here — nothing else needs to change.
    return [ClaudeAgent(), CodexAgent()]


def print_roster(console: Console, roster: CommitteeRoster, *, title: str = "Committee in session") -> None:
    """Show membership and participation. Both are reported; neither is inferred."""
    table = Table(title=title)
    table.add_column("Committee member")
    table.add_column("Status")
    for name in roster.voting_members:
        participating = name in roster.participating_members
        mark = "[green]●[/green]" if participating else "[dim]○[/dim]"
        status = "Participating" if participating else "[dim]Unavailable[/dim]"
        table.add_row(f"{mark} {roster.label(name)}", status)
    console.print(table)

    if roster.degraded and roster.has_quorum:
        console.print("[yellow]COMMITTEE STATUS: DEGRADED[/yellow]")
    console.print(f"Attendance: {roster.attendance}")
    if not roster.has_quorum:
        console.print(f"[red]Quorum: {len(roster.participating_members)}/{roster.minimum_quorum} — NOT MET[/red]")


def print_outcome(console: Console, report) -> None:
    """Report the result, with dissent kept in view rather than summarized away."""
    roster = report.committee
    label = roster.label if roster else (lambda n: n)
    console.print(f"\n[bold]{report.status}[/bold]")
    console.print(f"Case: {report.case_id} | Rounds: {report.rounds}")
    if roster and roster.degraded:
        console.print(
            f"[yellow]Degraded session — attendance {roster.attendance}. "
            f"This is not a finding of the full Committee.[/yellow]"
        )

    tally = report.tally
    if tally and tally.majority_members and tally.dissenting_members:
        console.print("\n[bold]Majority:[/bold] " + ", ".join(label(m) for m in tally.majority_members))
        console.print("[bold]Dissent:[/bold] " + ", ".join(label(m) for m in tally.dissenting_members))
        console.print(f"\n[bold]Majority recommendation:[/bold]\n{tally.majority_recommendation}")
        for member, recommendation in tally.dissenting_recommendations.items():
            console.print(f"\n[bold]Dissenting recommendation ({label(member)}):[/bold]\n{recommendation}")
        if report.dissent_objections:
            console.print("\n[bold]Material objections raised by dissent:[/bold]")
            for objection in report.dissent_objections:
                console.print(f"- {objection}")
    else:
        for agent, recommendation in report.recommendations.items():
            console.print(f"[bold]{label(agent)}[/bold]: {recommendation}")


@app.command()
def doctor():
    """Check committee member availability and quorum."""
    committee = Committee(default_agents(), min_quorum=2)
    roster = asyncio.run(committee.survey())
    console.print(f"[bold]A Victory for Democracy v{__version__}[/bold]")
    print_roster(console, roster, title="Committee roster")


@app.command()
def consider(
    problem: str = typer.Argument(None, help="The tangled problem for the Committee to consider."),
    file: Path = typer.Option(None, "--file", "-f", help="Read the problem from a file ('-' for stdin)."),
    gui: bool = typer.Option(False, "--gui", "-g", help="Compose the problem in a window."),
    max_rounds: int = typer.Option(3, min=1, max=10, help="Hard deliberation limit."),
    root: Path = typer.Option(Path.cwd(), help="Directory in which .avfd case records are stored."),
):
    """Convene the Committee and submit a recommendation.

    With no problem given on an interactive terminal, a composer window opens.
    """
    committee = Committee(default_agents(), max_rounds=max_rounds, min_quorum=2, root=root)

    # Survey before composing: a member being absent should be known before you
    # spend effort writing the problem, not after.
    roster = asyncio.run(committee.survey())
    print_roster(console, roster)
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
