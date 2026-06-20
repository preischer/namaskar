"""SQLite persistence layer for flight availability snapshots."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


class Database:
    def __init__(self, path: str | Path = "namaskar.db") -> None:
        self.path = Path(path)
        self._conn = sqlite3.connect(str(self.path))
        self._conn.row_factory = sqlite3.Row
        self._bootstrap()

    def _bootstrap(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS searches (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                origin      TEXT NOT NULL,
                destination TEXT NOT NULL,
                cabin       TEXT NOT NULL,
                start_date  TEXT,
                end_date    TEXT,
                scraped_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS availability (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                search_id   INTEGER REFERENCES searches(id),
                flight_date TEXT NOT NULL,
                source      TEXT,          -- mileage program (e.g. "united")
                points      INTEGER,
                cash_fees   REAL,
                seats       INTEGER,
                raw         TEXT,          -- full JSON for the result row
                seen_at     TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS price_history (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                origin      TEXT NOT NULL,
                destination TEXT NOT NULL,
                cabin       TEXT NOT NULL,
                flight_date TEXT NOT NULL,
                source      TEXT,
                points      INTEGER,
                recorded_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alerts_sent (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                origin      TEXT NOT NULL,
                destination TEXT NOT NULL,
                cabin       TEXT NOT NULL,
                flight_date TEXT NOT NULL,
                source      TEXT,
                points      INTEGER,
                sent_at     TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS ix_avail_route
                ON availability(origin||destination||cabin);
        """)
        self._conn.commit()

    def save_search(
        self,
        origin: str,
        destination: str,
        cabin: str,
        start_date: str | None,
        end_date: str | None,
        results: list[dict[str, Any]],
    ) -> int:
        now = datetime.utcnow().isoformat()
        cur = self._conn.execute(
            "INSERT INTO searches (origin, destination, cabin, start_date, end_date, scraped_at) "
            "VALUES (?,?,?,?,?,?)",
            (origin, destination, cabin, start_date, end_date, now),
        )
        search_id = cur.lastrowid

        for row in results:
            points = row.get("MileageCost") or row.get("points") or row.get("YMileageCost")
            fees = row.get("TaxesFees") or row.get("cash_fees")
            seats = row.get("Seats") or row.get("AvailableSeats")
            source = row.get("Source") or row.get("source") or row.get("Program")
            flight_date = row.get("Date") or row.get("date") or row.get("FlightDate", "")

            self._conn.execute(
                "INSERT INTO availability "
                "(search_id, flight_date, source, points, cash_fees, seats, raw, seen_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (search_id, flight_date, source, points, fees, seats, json.dumps(row), now),
            )
            self._conn.execute(
                "INSERT INTO price_history "
                "(origin, destination, cabin, flight_date, source, points, recorded_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (origin, destination, cabin, flight_date, source, points, now),
            )

        self._conn.commit()
        return search_id

    def get_price_history(
        self,
        origin: str,
        destination: str,
        cabin: str,
        flight_date: str | None = None,
    ) -> list[dict[str, Any]]:
        query = (
            "SELECT * FROM price_history WHERE origin=? AND destination=? AND cabin=?"
        )
        params: list[Any] = [origin, destination, cabin]
        if flight_date:
            query += " AND flight_date=?"
            params.append(flight_date)
        query += " ORDER BY recorded_at DESC"
        rows = self._conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def get_best_prices(
        self,
        origin: str,
        destination: str,
        cabin: str,
    ) -> list[dict[str, Any]]:
        """Return lowest points price per date across all recordings."""
        rows = self._conn.execute(
            "SELECT flight_date, source, MIN(points) as min_points, MAX(recorded_at) as last_seen "
            "FROM price_history WHERE origin=? AND destination=? AND cabin=? AND points IS NOT NULL "
            "GROUP BY flight_date ORDER BY flight_date",
            (origin, destination, cabin),
        ).fetchall()
        return [dict(r) for r in rows]

    def already_alerted(
        self,
        origin: str,
        destination: str,
        cabin: str,
        flight_date: str,
        points: int,
    ) -> bool:
        row = self._conn.execute(
            "SELECT id FROM alerts_sent WHERE origin=? AND destination=? AND cabin=? "
            "AND flight_date=? AND points<=?",
            (origin, destination, cabin, flight_date, points),
        ).fetchone()
        return row is not None

    def record_alert(
        self,
        origin: str,
        destination: str,
        cabin: str,
        flight_date: str,
        source: str | None,
        points: int,
    ) -> None:
        self._conn.execute(
            "INSERT INTO alerts_sent (origin, destination, cabin, flight_date, source, points, sent_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (origin, destination, cabin, flight_date, source, points, datetime.utcnow().isoformat()),
        )
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
