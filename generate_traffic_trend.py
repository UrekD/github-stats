#!/usr/bin/python3
"""
Traffic trend over time.

GitHub only exposes 14 days of traffic, so the useful signal is to snapshot the
totals on every scheduled run and keep them. Each run appends today's numbers to
data/traffic-history.json (keyed by date, so re-running the same day just
overwrites) and redraws generated/traffic-trend.svg from that history.
"""

import datetime as dt
import json
import os
from typing import Any, Dict, List

import gh_api
from svg_style import card

HISTORY_PATH = "data/traffic-history.json"
WIDTH = 460
CHART_H = 90


def snapshot(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    """
    Totals for the current run across all owned repositories.
    """
    return {
        "views": sum(r["views"] for r in rows),
        "uniques": sum(r["uniques"] for r in rows),
        "clones": sum(r["clones"] for r in rows),
    }


def load_history() -> Dict[str, Dict[str, int]]:
    if not os.path.isfile(HISTORY_PATH):
        return {}
    with open(HISTORY_PATH) as f:
        return json.load(f)


def save_history(history: Dict[str, Dict[str, int]]) -> None:
    gh_api.ensure_dir(os.path.dirname(HISTORY_PATH))
    with open(HISTORY_PATH, "w") as f:
        json.dump(history, f, indent=1, sort_keys=True)
        f.write("\n")


def render(history: Dict[str, Dict[str, int]], days: int = 30) -> str:
    """
    Draw two sparklines (views and clones) over the recorded history.
    """
    keys = sorted(history)[-days:]
    height = 168
    if len(keys) < 2:
        body = [
            '<text class="label" x="20" y="70">Collecting history - '
            "come back after a few scheduled runs.</text>"
        ]
        return card(WIDTH, height, "Traffic trend", "\n".join(body))

    points = [(k, history[k].get("views", 0), history[k].get("clones", 0)) for k in keys]
    x0, x1 = 30, WIDTH - 30
    y0, y1 = 55, 55 + CHART_H
    # Dates at y1+18, legend at y1+38, scale note at y1+54 must all sit inside
    # the viewport, so grow the card to fit them plus a bottom margin.
    height = y1 + 65

    def polyline(index: int) -> str:
        # Each series is scaled to its own peak: clones routinely exceed views
        # by an order of magnitude, and a shared scale flattens the smaller one.
        peak_i = max(p[index] for p in points) or 1
        step = (x1 - x0) / max(len(points) - 1, 1)
        return " ".join(
            f"{x0 + i * step:.1f},{y1 - int(CHART_H * p[index] / peak_i)}"
            for i, p in enumerate(points)
        )

    body = [
        f'<line class="grid-line" x1="{x0}" y1="{y1}" x2="{x1}" y2="{y1}" />',
        f'<polyline fill="none" stroke="#216e39" stroke-width="2" '
        f'points="{polyline(2)}" />',
        f'<polyline fill="none" stroke="#0366d6" stroke-width="2" '
        f'points="{polyline(1)}" />',
        f'<text class="muted" x="{x0}" y="{y1 + 18}">{keys[0]}</text>',
        f'<text class="muted" x="{x1}" y="{y1 + 18}" text-anchor="end">{keys[-1]}</text>',
        f'<text class="label" x="{x0}" y="{y1 + 38}">'
        f'<tspan fill="#0366d6">&#9644;</tspan> views (peak {max(p[1] for p in points):,})&#160;&#160;'
        f'<tspan fill="#216e39">&#9644;</tspan> clones (peak {max(p[2] for p in points):,})</text>',
        '<text class="muted" x="' + str(x0) + '" y="' + str(y1 + 54) + '">'
        'each line scaled to its own peak</text>',
    ]
    return card(WIDTH, height, "Traffic trend", "\n".join(body))


def main() -> None:
    rows = []
    for repo in gh_api.owned_repos():
        views = gh_api.rest(f"repos/{repo['full_name']}/traffic/views") or {}
        clones = gh_api.rest(f"repos/{repo['full_name']}/traffic/clones") or {}
        rows.append(
            {
                "views": views.get("count", 0),
                "uniques": views.get("uniques", 0),
                "clones": clones.get("count", 0),
            }
        )

    history = load_history()
    today = dt.date.today().isoformat()
    history[today] = snapshot(rows)
    save_history(history)

    gh_api.ensure_dir("generated")
    with open("generated/traffic-trend.svg", "w") as f:
        f.write(render(history))
    print(
        f"recorded {today} ({history[today]}) - {len(history)} day(s) of history, "
        "generated/traffic-trend.svg written"
    )


if __name__ == "__main__":
    main()