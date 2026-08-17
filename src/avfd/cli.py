from __future__ import annotations
import asyncio
from pathlib import Path
import typer
from rich.console import Console
from rich.table import Table
from avfd import __version__
from avfd.agents import ClaudeAgent, CodexAgent
from avfd.engine import Committee, QuorumError
from avfd.input import InputError, resolve_problem, summarize
from avfd.models import RatificationOutcome
from avfd.notes import NOTE_JSON, NOTE_MARKDOWN, ImplementationNoteError, ratify_implementation_note
from avfd.storage import case_path

app = typer.Typer(help="A Victory for Democracy — adversarial multi-agent deliberation for tangled problems.")
console = Console()


def default_agents():
    return [ClaudeAgent(), CodexAgent()]


@app.command()
def doctor():
    """Check committee member availability and quorum."""
    async def run():
        agents = default_agents()
        table = Table(title=f"A Victory for Democracy v{__version__}")
        table.add_column("Committee member")
        table.add_column("Status")
        available = 0
        for agent in agents:
            ok = await agent.available()
            available += int(ok)
            table.add_row(agent.name, "available" if ok else "unavailable")
        console.print(table)
        console.print(f"Quorum: {available}/2 — {'READY' if available >= 2 else 'NOT READY'}")
    asyncio.run(run())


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
    def compose(initial: str) -> str | None:
        # Imported lazily so no command pays for the composer unless it is used.
        from avfd.gui import compose_problem
        return compose_problem(initial)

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
        committee = Committee(default_agents(), max_rounds=max_rounds, min_quorum=2, root=root)
        try:
            report = await committee.consider(statement)
        except QuorumError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(2)
        console.print(f"\n[bold]{report.status}[/bold]")
        console.print(f"Case: {report.case_id} | Rounds: {report.rounds}")
        for agent, rec in report.recommendations.items():
            console.print(f"[bold]{agent}[/bold]: {rec}")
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
