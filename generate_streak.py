#!/usr/bin/python3
"""
Contribution streaks and a mini activity heatmap.

Uses the GraphQL contribution calendar (last ~year) to report the current
streak, the longest streak, and busiest day, and renders generated/streak.svg
as a week-by-week grid.
"""

from typing import Any, Dict, List

import gh_api
from svg_style import card

WIDTH = 460
CELL = 11
GAP = 3
WEEKS = 26


def fetch_calendar() -> List[Dict[str, Any]]:
    """
    Flatten the contribution calendar into a list of {date, count} entries.
    """
    query = """
    {
      viewer {
        contributionsCollection {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    data = gh_api.graphql(query)
    weeks = (
        data.get("viewer", {})
        .get("contributionsCollection", {})
        .get("contributionCalendar", {})
        .get("weeks", [])
    )
    return [day for week in weeks for day in week.get("contributionDays", [])]


def streaks(days: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Compute the current and longest run of consecutive active days.
    """
    longest = 0
    run = 0
    for day in days:
        run = run + 1 if day.get("contributionCount", 0) > 0 else 0
        longest = max(longest, run)

    # The current streak is the trailing run of active days
    current = 0
    for day in reversed(days):
        if day.get("contributionCount", 0) > 0:
            current += 1
        else:
            break
    busiest = max(days, key=lambda d: d.get("contributionCount", 0), default=None)
    return {
        "current": current,
        "longest": longest,
        "total": sum(d.get("contributionCount", 0) for d in days),
        "active_days": sum(1 for d in days if d.get("contributionCount", 0) > 0),
        "busiest": busiest,
    }


def bucket(count: int) -> int:
    """
    Map a contribution count onto a 0-4 shade.
    """
    if count <= 0:
        return 0
    if count < 3:
        return 1
    if count < 6:
        return 2
    if count < 11:
        return 3
    return 4


def render(days: List[Dict[str, Any]], stats: Dict[str, Any]) -> str:
    """
    Draw the heatmap plus headline streak numbers.
    """
    grid = days[-WEEKS * 7 :]
    # pad to whole weeks so columns line up
    pad = (7 - len(grid) % 7) % 7
    grid = [None] * pad + grid  # type: ignore[list-item]
    columns = len(grid) // 7

    x0, y0 = 24, 74
    cells = []
    for col in range(columns):
        for row in range(7):
            day = grid[col * 7 + row]
            count = day.get("contributionCount", 0) if day else 0
            cells.append(
                f'<rect class="cell-{bucket(count)}" '
                f'x="{x0 + col * (CELL + GAP)}" y="{y0 + row * (CELL + GAP)}" '
                f'width="{CELL}" height="{CELL}" rx="2" ry="2">'
                f"<title>{day.get('date', '')}: {count}</title></rect>"
                if day
                else ""
            )

    busiest = stats.get("busiest") or {}
    body = [
        f'<text class="value" x="20" y="54">'
        f'{stats["current"]}-day streak &#160;&#183;&#160; best {stats["longest"]} '
        f'&#183;&#160; {stats["total"]:,} contributions in the last year</text>',
        "\n".join(c for c in cells if c),
        f'<text class="muted" x="20" y="{y0 + 7 * (CELL + GAP) + 12}">'
        f'{stats["active_days"]} active days · busiest '
        f"{busiest.get('date', '?')} ({busiest.get('contributionCount', 0)})</text>",
    ]
    height = y0 + 7 * (CELL + GAP) + 34
    return card(WIDTH, height, "Contribution activity", "\n".join(body))


def main() -> None:
    days = fetch_calendar()
    if not days:
        raise RuntimeError("contribution calendar returned no days")
    gh_api.ensure_dir("generated")
    with open("generated/streak.svg", "w") as f:
        f.write(render(days, streaks(days)))
    print(f"generated/streak.svg written from {len(days)} calendar days")


if __name__ == "__main__":
    main()