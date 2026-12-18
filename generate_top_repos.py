#!/usr/bin/python3
"""
Top repositories leaderboard.

Answers "which repos are getting the most hits?" by ranking owned repositories
on GitHub traffic (last 14 days, the only window the API exposes) alongside
stars and forks. Rendered to generated/top_repos.svg.
"""

import os
from typing import Any, Dict, List

import gh_api
from svg_style import card

WIDTH = 460
ROW_H = 22
MAX_ROWS = 8


def fetch_rows() -> List[Dict[str, Any]]:
    """
    Collect traffic + star counts for every owned repository.
    """
    rows: List[Dict[str, Any]] = []
    for repo in gh_api.owned_repos():
        name = repo.get("name", "?")
        views = gh_api.rest(f"repos/{repo['full_name']}/traffic/views") or {}
        clones = gh_api.rest(f"repos/{repo['full_name']}/traffic/clones") or {}
        rows.append(
            {
                "name": name,
                "stars": repo.get("stargazers_count", 0),
                "forks": repo.get("forks_count", 0),
                "views": views.get("count", 0),
                "uniques": views.get("uniques", 0),
                "clones": clones.get("count", 0),
            }
        )
    return rows


def render(rows: List[Dict[str, Any]], metric: str, metric_label: str) -> str:
    """
    Draw the leaderboard card.
    """
    height = 64 + ROW_H * min(len(rows), MAX_ROWS) + 26
    ranked = sorted(rows, key=lambda r: -r[metric])[:MAX_ROWS]
    peak = max((r[metric] for r in ranked), default=0) or 1

    body = []
    y = 52
    for row in ranked:
        bar_w = int(150 * row[metric] / peak)
        body.append(
            f'<text class="label" x="20" y="{y}">{row["name"][:24]}</text>'
            f'<rect class="bar-track" x="180" y="{y - 9}" width="150" height="10" />'
            f'<rect class="bar" x="180" y="{y - 9}" width="{max(bar_w, 1)}" height="10" />'
            f'<text class="value" x="340" y="{y}">{row[metric]:,}</text>'
            f'<text class="muted" x="392" y="{y}">{row["stars"]}★</text>'
        )
        y += ROW_H

    body.append(
        f'<text class="muted" x="20" y="{y + 6}">'
        f'{metric_label} · last 14 days · ★ = stars</text>'
    )
    return card(WIDTH, height, "Top repositories", "\n".join(body))


def main() -> None:
    rows = fetch_rows()
    if not rows:
        raise RuntimeError("no owned repositories found")
    # Views are usually tiny compared to clones (bots and package managers
    # clone far more often than humans browse), so rank on clones by default
    # and fall back to views when nothing has been cloned.
    metric, label = ("clones", "clones") if sum(r["clones"] for r in rows) else ("views", "views")
    gh_api.ensure_dir("generated")
    with open("generated/top_repos.svg", "w") as f:
        f.write(render(rows, metric, label))
    print(f"generated/top_repos.svg written from {len(rows)} repos (ranked by {metric})")


if __name__ == "__main__":
    main()