"""Price tracking agent — periodically scrapes routes and fires alerts."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from rich.console import Console
from rich.table import Table

from namaskar.alerts import AlertConfig, Notifier
from namaskar.api import SeatsAeroClient
from namaskar.db import Database

console = Console()


@dataclass
class WatchedRoute:
    origin: str
    destination: str
    cabin: str
    start_date: str
    end_date: str

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "WatchedRoute":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


class PriceTrackerAgent:
    """
    Scrapes a list of watched routes, stores availability to the DB,
    compares prices against thresholds, and fires alerts on good deals.

    This agent does NOT require Claude API calls — it runs deterministically.
    Pair it with FlightSearchAgent for natural-language analysis on top.
    """

    def __init__(
        self,
        db: Database,
        routes: list[WatchedRoute] | None = None,
        alert_config: AlertConfig | None = None,
        poll_interval_seconds: int = 3600,
    ) -> None:
        self._db = db
        self._api = SeatsAeroClient()
        self._notifier = Notifier(alert_config or AlertConfig())
        self._routes = routes or []
        self._poll_interval = poll_interval_seconds

    def add_route(self, route: WatchedRoute) -> None:
        self._routes.append(route)

    def scrape_once(self) -> list[dict[str, Any]]:
        """Run a single scrape pass across all watched routes. Returns all deals found."""
        all_deals: list[dict[str, Any]] = []

        for route in self._routes:
            console.print(
                f"[cyan]Scraping[/cyan] {route.origin}→{route.destination} "
                f"({route.cabin}) {route.start_date}→{route.end_date}"
            )
            try:
                result = self._api.search_availability(
                    origin=route.origin,
                    destination=route.destination,
                    start_date=route.start_date,
                    end_date=route.end_date,
                    cabin=route.cabin,
                )
                rows = result.get("data", [])
                console.print(f"  [dim]{len(rows)} results[/dim]")

                self._db.save_search(
                    origin=route.origin,
                    destination=route.destination,
                    cabin=route.cabin,
                    start_date=route.start_date,
                    end_date=route.end_date,
                    results=rows,
                )

                for row in rows:
                    deal = self._normalise(route, row)
                    if deal:
                        all_deals.append(deal)
                        self._maybe_alert(deal)

            except Exception as exc:
                console.print(f"  [red]Error: {exc}[/red]")

        return all_deals

    def run_loop(self, iterations: int | None = None) -> None:
        """Poll continuously, scraping every poll_interval_seconds."""
        i = 0
        while True:
            console.rule(f"[bold]Scrape pass {i + 1}[/bold]")
            deals = self.scrape_once()
            self._print_deals_table(deals)
            i += 1
            if iterations is not None and i >= iterations:
                break
            console.print(f"[dim]Sleeping {self._poll_interval}s until next pass…[/dim]")
            time.sleep(self._poll_interval)

    def get_best_prices_report(self) -> None:
        """Print a summary table of best prices per route from the DB."""
        table = Table(title="Best Prices (all time)")
        table.add_column("Route")
        table.add_column("Cabin")
        table.add_column("Date")
        table.add_column("Program")
        table.add_column("Min Points", justify="right")
        table.add_column("Last Seen")

        for route in self._routes:
            rows = self._db.get_best_prices(route.origin, route.destination, route.cabin)
            for r in rows:
                table.add_row(
                    f"{route.origin}→{route.destination}",
                    route.cabin,
                    r["flight_date"],
                    r["source"] or "?",
                    f"{r['min_points']:,}" if r["min_points"] else "?",
                    r["last_seen"][:10],
                )

        console.print(table)

    def _normalise(self, route: WatchedRoute, row: dict[str, Any]) -> dict[str, Any] | None:
        points = row.get("MileageCost") or row.get("points") or row.get("YMileageCost")
        if not points:
            return None
        return {
            "origin": route.origin,
            "destination": route.destination,
            "cabin": route.cabin,
            "flight_date": row.get("Date") or row.get("date") or row.get("FlightDate", ""),
            "source": row.get("Source") or row.get("source") or row.get("Program"),
            "points": int(points),
            "cash_fees": row.get("TaxesFees") or row.get("cash_fees") or 0,
            "seats": row.get("Seats") or row.get("AvailableSeats"),
        }

    def _maybe_alert(self, deal: dict[str, Any]) -> None:
        points = deal["points"]
        if not self._notifier.should_alert(deal["cabin"], points):
            return
        if self._db.already_alerted(
            deal["origin"], deal["destination"], deal["cabin"],
            deal["flight_date"], points,
        ):
            return
        self._notifier.send(deal)
        self._db.record_alert(
            deal["origin"], deal["destination"], deal["cabin"],
            deal["flight_date"], deal.get("source"), points,
        )

    def _print_deals_table(self, deals: list[dict[str, Any]]) -> None:
        if not deals:
            console.print("[dim]No deals found this pass.[/dim]")
            return
        table = Table(title=f"Deals found ({len(deals)})")
        table.add_column("Route")
        table.add_column("Cabin")
        table.add_column("Date")
        table.add_column("Program")
        table.add_column("Points", justify="right")
        table.add_column("Fees $", justify="right")
        table.add_column("Seats", justify="right")
        for d in sorted(deals, key=lambda x: (x["points"] or 0)):
            table.add_row(
                f"{d['origin']}→{d['destination']}",
                d["cabin"],
                d["flight_date"],
                d.get("source") or "?",
                f"{d['points']:,}" if d.get("points") else "?",
                f"{d['cash_fees']:.0f}" if d.get("cash_fees") else "0",
                str(d.get("seats") or "?"),
            )
        console.print(table)

    def close(self) -> None:
        self._api.close()

    def __enter__(self) -> "PriceTrackerAgent":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
