"""CLI for namaskar flight intelligence agents."""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from pathlib import Path

import click
from dotenv import load_dotenv
from rich.console import Console

load_dotenv()

console = Console()


def _require_env(key: str) -> str:
    val = os.environ.get(key)
    if not val:
        console.print(f"[red]Missing env var: {key}[/red]")
        console.print(f"Set it in .env or export it before running.")
        sys.exit(1)
    return val


@click.group()
def cli() -> None:
    """Namaskar — Seats.aero flight intelligence agents."""


@cli.command()
@click.argument("query")
@click.option("--db", default="namaskar.db", help="SQLite database path")
def search(query: str, db: str) -> None:
    """Ask the Claude agent a natural-language flight question.

    Example: namaskar search "Find business class award seats from JFK to LHR in January 2027"
    """
    _require_env("SEATS_AERO_API_KEY")
    _require_env("ANTHROPIC_API_KEY")

    from namaskar.agents import FlightSearchAgent
    from namaskar.db import Database

    with Database(db) as database, FlightSearchAgent(db=database) as agent:
        agent.run(query)


@cli.command()
@click.option("--origin", "-o", required=True, help="Origin airport (IATA)")
@click.option("--destination", "-d", required=True, help="Destination airport (IATA)")
@click.option("--cabin", "-c", default="business",
              type=click.Choice(["economy", "premium-economy", "business", "first"]),
              help="Cabin class")
@click.option("--days", default=90, help="Days ahead to search from today")
@click.option("--interval", default=3600, help="Poll interval in seconds")
@click.option("--once", is_flag=True, default=False, help="Run a single scrape pass then exit")
@click.option("--db", default="namaskar.db", help="SQLite database path")
def track(
    origin: str,
    destination: str,
    cabin: str,
    days: int,
    interval: int,
    once: bool,
    db: str,
) -> None:
    """Track prices for a route and alert when thresholds are met.

    Example: namaskar track -o JFK -d LHR -c business --days 180 --once
    """
    _require_env("SEATS_AERO_API_KEY")

    from namaskar.agents import PriceTrackerAgent
    from namaskar.agents.price_tracker import WatchedRoute
    from namaskar.db import Database

    start = date.today().isoformat()
    end = (date.today() + timedelta(days=days)).isoformat()
    route = WatchedRoute(
        origin=origin.upper(),
        destination=destination.upper(),
        cabin=cabin,
        start_date=start,
        end_date=end,
    )

    with Database(db) as database, PriceTrackerAgent(db=database) as tracker:
        tracker.add_route(route)
        if once:
            deals = tracker.scrape_once()
            tracker._print_deals_table(deals)
        else:
            tracker.run_loop(poll_interval_seconds=interval)


@cli.command()
@click.option("--origin", "-o", required=True)
@click.option("--destination", "-d", required=True)
@click.option("--cabin", "-c", default="business",
              type=click.Choice(["economy", "premium-economy", "business", "first"]))
@click.option("--db", default="namaskar.db")
def history(origin: str, destination: str, cabin: str, db: str) -> None:
    """Show price history and best prices for a route from the local database."""
    from namaskar.agents import PriceTrackerAgent
    from namaskar.agents.price_tracker import WatchedRoute
    from namaskar.db import Database

    route = WatchedRoute(
        origin=origin.upper(), destination=destination.upper(),
        cabin=cabin, start_date="", end_date="",
    )
    with Database(db) as database, PriceTrackerAgent(db=database) as tracker:
        tracker.add_route(route)
        tracker.get_best_prices_report()


@cli.command()
@click.option("--db", default="namaskar.db")
def routes(db: str) -> None:
    """List all available routes from Seats.aero."""
    _require_env("SEATS_AERO_API_KEY")
    from namaskar.api import SeatsAeroClient
    from rich.table import Table

    with SeatsAeroClient() as client:
        data = client.list_routes()
        rows = data.get("routes", data.get("data", []))
        table = Table(title=f"Available routes ({len(rows)})")
        if rows:
            for key in list(rows[0].keys())[:6]:
                table.add_column(str(key))
            for r in rows[:100]:
                table.add_row(*[str(r.get(k, "")) for k in list(rows[0].keys())[:6]])
        console.print(table)
