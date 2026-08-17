from __future__ import annotations
import asyncio
from pathlib import Path
import typer
from rich.console import Console
from rich.table import Table
from avfd import __version__
from avfd.agents import ClaudeAgent, CodexAgent
from avfd.engine import Committee, QuorumError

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
    problem: str = typer.Argument(..., help="The tangled problem for the Committee to consider."),
    max_rounds: int = typer.Option(3, min=1, max=10, help="Hard deliberation limit."),
    root: Path = typer.Option(Path.cwd(), help="Directory in which .avfd case records are stored."),
):
    """Convene the Committee and submit a recommendation."""
    async def run():
        committee = Committee(default_agents(), max_rounds=max_rounds, min_quorum=2, root=root)
        try:
            report = await committee.consider(problem)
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


if __name__ == "__main__":
    app()
