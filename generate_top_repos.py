#!/usr/bin/python3
"""
Top repositories by unique cloners.

Ranks owned repositories on *unique* cloners within GitHub's 14-day traffic
window. Raw clone counts are deliberately not used to rank: bots, AI crawlers
and CI runners inflate them enormously (one repo showed 4,258 clones from 682
cloners while drawing 2 page views). Repositories whose traffic looks
automated are left off the card entirely.

Tunables (env):
  TOP_REPOS_MAX_RATIO  clones-per-unique-cloner above which a repo is treated
                        as repetitive automation (default 10)
  TOP_REPOS_MIN_VIEWS  page views below which zero-traffic cloning counts as
                        automation (default 1)
  TOP_REPOS_MIN_CLONES minimum clones for that zero-view rule to apply
                        (default 50)
  TOP_REPOS_MAX_CLONE_VIEW_FACTOR  clones-to-views multiple above which a repo
                        is treated as machine traffic; humans browse before
                        they clone, so a large gap means crawlers (default 50)
"""

import os
from typing import Any, Dict, List, Tuple

import gh_api
from svg_style import card

WIDTH = 480
ROW_H = 22
MAX_ROWS = 8


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def fetch_rows() -> List[Dict[str, Any]]:
    """
    Collect traffic for every owned repository. Traffic endpoints need admin
    access, so contributed-to repositories are not included.
    """
    rows: List[Dict[str, Any]] = []
    for repo in gh_api.owned_repos():
        views = gh_api.rest(f"repos/{repo['full_name']}/traffic/views") or {}
        clones = gh_api.rest(f"repos/{repo['full_name']}/traffic/clones") or {}
        rows.append(
            {
                "name": repo.get("name", "?"),
                "stars": repo.get("stargazers_count", 0),
                "views": views.get("count", 0),
                "clones": clones.get("count", 0),
                "uniques": clones.get("uniques", 0),
            }
        )
    return rows


def split_human_automation(
    rows: List[Dict[str, Any]]
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Partition repositories into human-ish traffic, automated traffic, and repos
    with no recorded traffic at all.
    """
    max_ratio = _env_int("TOP_REPOS_MAX_RATIO", 10)
    min_views = _env_int("TOP_REPOS_MIN_VIEWS", 1)
    min_clones = _env_int("TOP_REPOS_MIN_CLONES", 50)
    max_clone_view = _env_int("TOP_REPOS_MAX_CLONE_VIEW_FACTOR", 50)

    human: List[Dict[str, Any]] = []
    automated: List[Dict[str, Any]] = []
    quiet: List[Dict[str, Any]] = []
    for row in rows:
        uniques = row["uniques"]
        # Only meaningful when something was actually cloned
        row["ratio"] = row["clones"] / uniques if uniques else 0.0
        if not row["clones"] and not row["views"]:
            quiet.append(row)
            continue
        repetitive = uniques and row["ratio"] > max_ratio
        silent_bot = row["views"] < min_views and row["clones"] >= min_clones
        # People browse a repo far more often than they clone it, so a huge
        # clones-to-views gap means machines rather than visitors
        cloned_not_browsed = row["clones"] >= max_clone_view * max(row["views"], 1)
        if repetitive or silent_bot or cloned_not_browsed:
            automated.append(row)
        else:
            human.append(row)
    return human, automated, quiet


def render(rows: List[Dict[str, Any]], dropped: List[Dict[str, Any]]) -> str:
    """
    Draw the leaderboard card.
    """
    height = 64 + ROW_H * min(len(rows), MAX_ROWS) + 34
    ranked = sorted(rows, key=lambda r: -r["uniques"])[:MAX_ROWS]
    peak = max((r["uniques"] for r in ranked), default=0) or 1

    body = []
    y = 52
    for row in ranked:
        bar_w = int(140 * row["uniques"] / peak)
        ratio = f"{row['ratio']:.1f}x" if row["uniques"] else "-"
        body.append(
            f'<text class="label" x="20" y="{y}">{row["name"][:22]}</text>'
            f'<rect class="bar-track" x="170" y="{y - 9}" width="140" height="10" />'
            f'<rect class="bar" x="170" y="{y - 9}" width="{max(bar_w, 1)}" height="10" />'
            f'<text class="value" x="320" y="{y}">{row["uniques"]:,}</text>'
            f'<text class="muted" x="368" y="{y}">{row["views"]:,}v</text>'
            f'<text class="muted" x="420" y="{y}">{ratio}</text>'
        )
        y += ROW_H

    notes = [f"unique cloners · last 14 days · v = views · x = clones per cloner"]
    if dropped:
        notes.append(
            f"{len(dropped)} repo(s) omitted as automated traffic"
            f" (> {_env_int('TOP_REPOS_MAX_CLONE_VIEW_FACTOR', 50)}x clones vs views,"
            f" > {_env_int('TOP_REPOS_MAX_RATIO', 10)}x clones per cloner,"
            f" or clones with no views)"
        )
    body.append(
        f'<text class="muted" x="20" y="{y + 8}">{notes[0]}</text>'
    )
    if len(notes) > 1:
        body.append(f'<text class="muted" x="20" y="{y + 22}">{notes[1]}</text>')
    return card(WIDTH, height, "Top repositories", "\n".join(body))


def main() -> None:
    rows = fetch_rows()
    if not rows:
        raise RuntimeError("no owned repositories found")
    human, automated, quiet = split_human_automation(rows)
    gh_api.ensure_dir("generated")
    with open("generated/top_repos.svg", "w") as f:
        f.write(render(human, automated))
    names = ", ".join(r["name"] for r in sorted(automated, key=lambda r: -r["clones"])[:5])
    print(
        f"generated/top_repos.svg written: {len(human)} human-traffic repo(s), "
        f"{len(automated)} omitted as automated ({names or 'none'}), "
        f"{len(quiet)} with no traffic"
    )


if __name__ == "__main__":
    main()