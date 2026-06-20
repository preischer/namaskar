"""Claude agent that searches for award flight availability via tool use."""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from typing import Any

import anthropic
from rich.console import Console

from namaskar.api import SeatsAeroClient
from namaskar.db import Database

console = Console()

SYSTEM_PROMPT = """You are a flight deal analyst specializing in award travel.
You have access to the Seats.aero API to search for award flight availability.
When searching, always:
1. Check multiple cabin classes if the user hasn't specified
2. Look for the lowest points cost options
3. Note which mileage programs offer the best value
4. Summarize findings clearly with dates, programs, points costs, and seat counts
5. Highlight exceptional deals (low points, multiple seats, premium cabins)
Be concise but thorough. Always check availability before making claims."""

TOOLS = [
    {
        "name": "search_availability",
        "description": (
            "Search for award flight availability on Seats.aero. "
            "Returns available seats with points costs from various mileage programs."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "IATA origin airport code (e.g. JFK)"},
                "destination": {"type": "string", "description": "IATA destination airport code (e.g. LHR)"},
                "start_date": {"type": "string", "description": "Start of search window (YYYY-MM-DD)"},
                "end_date": {"type": "string", "description": "End of search window (YYYY-MM-DD)"},
                "cabin": {
                    "type": "string",
                    "enum": ["economy", "premium-economy", "business", "first"],
                    "description": "Cabin class to search",
                },
                "take": {
                    "type": "integer",
                    "description": "Number of results to return (default 50, max 50)",
                    "default": 50,
                },
            },
            "required": ["origin", "destination", "start_date", "end_date", "cabin"],
        },
    },
    {
        "name": "get_cached_flights",
        "description": "Get recently cached award availability for a route (faster, no date range needed).",
        "input_schema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "IATA origin airport code"},
                "destination": {"type": "string", "description": "IATA destination airport code"},
                "cabin": {
                    "type": "string",
                    "enum": ["economy", "premium-economy", "business", "first"],
                },
            },
            "required": ["origin", "destination", "cabin"],
        },
    },
]


class FlightSearchAgent:
    """Agentic loop that uses Claude + Seats.aero tools to find award flights."""

    def __init__(
        self,
        db: Database | None = None,
        model: str = "claude-sonnet-4-6",
        max_turns: int = 10,
    ) -> None:
        self._anthropic = anthropic.Anthropic(
            api_key=os.environ.get("ANTHROPIC_API_KEY")
        )
        self._api = SeatsAeroClient()
        self._db = db
        self._model = model
        self._max_turns = max_turns

    def run(self, query: str) -> str:
        """Run the agent with a natural language query and return its final answer."""
        console.print(f"\n[bold cyan]Agent query:[/bold cyan] {query}\n")
        messages: list[dict[str, Any]] = [{"role": "user", "content": query}]

        for turn in range(self._max_turns):
            response = self._anthropic.messages.create(
                model=self._model,
                max_tokens=4096,
                system=SYSTEM_PROMPT,
                tools=TOOLS,
                messages=messages,
            )

            messages.append({"role": "assistant", "content": response.content})

            if response.stop_reason == "end_turn":
                answer = next(
                    (b.text for b in response.content if hasattr(b, "text")), ""
                )
                console.print(f"\n[bold green]Agent answer:[/bold green]\n{answer}")
                return answer

            if response.stop_reason != "tool_use":
                break

            tool_results = []
            for block in response.content:
                if block.type != "tool_use":
                    continue

                console.print(f"[dim]→ tool: {block.name}({json.dumps(block.input, separators=(',', ':'))})[/dim]")
                result = self._dispatch(block.name, block.input)
                console.print(f"[dim]← {len(result.get('data', result)) if isinstance(result, dict) else '?'} results[/dim]")

                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": block.id,
                    "content": json.dumps(result),
                })

            messages.append({"role": "user", "content": tool_results})

        return "Agent reached max turns without a final answer."

    def _dispatch(self, name: str, inputs: dict[str, Any]) -> Any:
        if name == "search_availability":
            result = self._api.search_availability(**inputs)
            if self._db:
                rows = result.get("data", [])
                self._db.save_search(
                    origin=inputs["origin"],
                    destination=inputs["destination"],
                    cabin=inputs["cabin"],
                    start_date=inputs.get("start_date"),
                    end_date=inputs.get("end_date"),
                    results=rows,
                )
            return result
        elif name == "get_cached_flights":
            return self._api.get_cached_flights(**inputs)
        else:
            return {"error": f"Unknown tool: {name}"}

    def close(self) -> None:
        self._api.close()

    def __enter__(self) -> "FlightSearchAgent":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
