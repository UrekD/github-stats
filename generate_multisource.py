#!/usr/bin/python3
"""
Cross-platform contribution heatmap.

GitHub's profile already renders its own contribution graph, so this card exists
to show activity GitHub cannot see: the Flint GitLab instance and the
self-hosted git.urek.eu instance, merged into one map of squares. Each square is
one day, shaded by the combined contribution count across every reachable
source.

Each source is optional. A source without working access is listed with its
status instead of failing the whole card, so the workflow can run before every
credential exists.

Env:
  ACCESS_TOKEN / GITHUB_TOKEN  GitHub token (required)
  GITLAB_TOKEN                 Read-only API token for the GitLab instance
  UREK_TOKEN                   Token for git.urek.eu
  GITLAB_URL                   default https://gitlab.flint.si
  UREK_URL                     default https://git.urek.eu
  MULTISOURCE_DAYS             lookback window in days, default 90
"""

import datetime as dt
import os
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

import gh_api
from svg_style import card

WIDTH = 440
CELL = 11
GAP = 3
WEEKDAYS = ("Mon", "Wed", "Fri")


def _get(url: str, token: str, **params: Any) -> Optional[Any]:
    """
    GET a JSON endpoint, returning None when unavailable.
    """
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = requests.get(url, headers=headers, params=params or None, timeout=30)
    except requests.RequestException as e:
        print(f"{url} unreachable: {e!r}")
        return None
    if r.status_code in (401, 403):
        print(f"{url} returned {r.status_code} - token missing or too weak")
        return None
    if r.status_code == 404:
        return None
    try:
        r.raise_for_status()
        return r.json()
    except (requests.HTTPError, ValueError) as e:
        print(f"{url} bad response: {e!r}")
        return None


def _day(value: Optional[str]) -> Optional[str]:
    """
    Normalise an ISO timestamp to a YYYY-MM-DD key.
    """
    return value[:10] if value else None


def github_activity(since: dt.date, login: str) -> Dict[str, Any]:
    """
    Commits per day on owned repositories inside the window.

    The commits endpoint filters by author server-side. Capped at 100 commits
    per repo, and owned repos only - commits in other people's repositories are
    not visible through this path.
    """
    token = os.getenv("ACCESS_TOKEN") or os.getenv("GITHUB_TOKEN") or ""
    by_day: Dict[str, int] = {}
    repos = 0
    for repo in gh_api.owned_repos():
        page = _get(
            f"https://api.github.com/repos/{repo['full_name']}/commits",
            token,
            author=login,
            since=f"{since.isoformat()}T00:00:00Z",
            per_page=100,
        )
        if not isinstance(page, list) or not page:
            continue
        repos += 1
        for commit in page:
            day = _day(commit.get("commit", {}).get("author", {}).get("date"))
            if day:
                by_day[day] = by_day.get(day, 0) + 1
    return {"by_day": by_day, "repos": repos, "status": "ok"}


def gitlab_activity(since: dt.date, max_pages: int = 10) -> Dict[str, Any]:
    """
    Commits per day from the authenticated user's push events.

    Deliberately uses /events rather than walking every project: this instance
    has 600+ member projects, so a per-project commit query would cost hundreds
    of API calls per run, while push events return the same information in a
    couple of pages and are already scoped to the token's user.
    """
    token = os.getenv("GITLAB_TOKEN")
    if not token:
        return {"by_day": {}, "repos": 0, "status": "no token"}
    base = os.getenv("GITLAB_URL", "https://gitlab.flint.si").rstrip("/")
    me = _get(f"{base}/api/v4/user", token)
    if not isinstance(me, dict):
        return {"by_day": {}, "repos": 0, "status": "auth failed"}

    by_day: Dict[str, int] = {}
    projects: Set[int] = set()
    for page in range(1, max_pages + 1):
        events = _get(
            f"{base}/api/v4/events",
            token,
            action="pushed",
            after=since.isoformat(),
            per_page=100,
            page=page,
        )
        if not isinstance(events, list) or not events:
            break
        for event in events:
            count = (event.get("push_data") or {}).get("commit_count", 0) or 0
            day = _day(event.get("created_at"))
            if not count or not day:
                continue
            by_day[day] = by_day.get(day, 0) + count
            if event.get("project_id"):
                projects.add(event["project_id"])
        if len(events) < 100:
            break
    return {"by_day": by_day, "repos": len(projects), "status": "ok"}


def urek_activity(since: dt.date, login: str) -> Dict[str, Any]:
    """
    Commits per day on git.urek.eu repositories (Gitea-family API).
    """
    token = os.getenv("UREK_TOKEN")
    if not token:
        return {"by_day": {}, "repos": 0, "status": "no token"}
    base = os.getenv("UREK_URL", "https://git.urek.eu").rstrip("/")
    me = _get(f"{base}/api/v1/user", token)
    if not isinstance(me, dict):
        return {"by_day": {}, "repos": 0, "status": "auth failed"}
    login = me.get("login", "") or login
    repos_list = _get(f"{base}/api/v1/user/repos", token, limit=50)
    by_day: Dict[str, int] = {}
    repos = 0
    for repo in repos_list if isinstance(repos_list, list) else []:
        owner = (repo.get("owner") or {}).get("login", "")
        page = _get(
            f"{base}/api/v1/repos/{owner}/{repo.get('name', '')}/commits",
            token,
            author=login,
            since=f"{since.isoformat()}T00:00:00Z",
            limit=100,
        )
        if not isinstance(page, list) or not page:
            continue
        repos += 1
        for c in page:
            day = _day(c.get("commit", {}).get("author", {}).get("date"))
            if day:
                by_day[day] = by_day.get(day, 0) + 1
    return {"by_day": by_day, "repos": repos, "status": "ok"}


def bucket(count: int) -> int:
    """
    Map a combined daily count onto a 0-4 shade.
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


def render(
    rows: List[Dict[str, Any]], combined: Dict[str, int], days: int, since: dt.date
) -> str:
    """
    Draw the per-day heatmap plus a per-source summary.
    """
    today = dt.date.today()
    # Walk backwards week-by-week so columns are weeks and rows are weekdays
    columns: List[List[Tuple[dt.date, int]]] = []
    cursor = today
    while cursor >= since:
        column = []
        for _ in range(7):
            if cursor >= since:
                column.append((cursor, combined.get(cursor.isoformat(), 0)))
            cursor -= dt.timedelta(days=1)
        columns.insert(0, column)

    x0, y0 = 46, 54
    cells = []
    for col, column in enumerate(columns):
        for row, (day, count) in enumerate(column):
            cells.append(
                f'<rect class="cell-{bucket(count)}" '
                f'x="{x0 + col * (CELL + GAP)}" y="{y0 + row * (CELL + GAP)}" '
                f'width="{CELL}" height="{CELL}" rx="2" ry="2">'
                f"<title>{day.isoformat()}: {count}</title></rect>"
            )

    height = y0 + 7 * (CELL + GAP) + 20 + 22 * len(rows) + 16
    body = ["\n".join(cells)]
    for i, name in enumerate(WEEKDAYS):
        body.append(
            f'<text class="muted" x="{x0 - 8}" y="{y0 + i * 2 * (CELL + GAP) + 9}" '
            f'text-anchor="end">{name}</text>'
        )

    y = y0 + 7 * (CELL + GAP) + 20
    total = sum(r["repos"] and sum(r["by_day"].values()) or 0 for r in rows)
    for row in rows:
        detail = (
            f'{sum(row["by_day"].values()):,} commits · {row["repos"]} repos'
            if row["status"] == "ok"
            else row["status"]
        )
        body.append(f'<text class="label" x="20" y="{y}">{row["name"][:20]}</text>')
        body.append(
            f'<text class="{"value" if row["status"] == "ok" else "muted"}" '
            f'x="140" y="{y}">{detail}</text>'
        )
        y += 22

    body.append(
        f'<text class="muted" x="20" y="{y + 6}">'
        f'{total:,} contributions · {len(columns)} weeks · all sources</text>'
    )
    return card(WIDTH, height, "Contributions (all sources)", "\n".join(body))


def main() -> None:
    days = int(os.getenv("MULTISOURCE_DAYS", "90"))
    today = dt.date.today()
    since = today - dt.timedelta(days=days)

    token = os.getenv("ACCESS_TOKEN") or os.getenv("GITHUB_TOKEN") or ""
    me = gh_api.rest("user") if token else None
    login = (me or {}).get("login", "")

    rows = [
        {"name": "GitHub", **github_activity(since, login)},
        {"name": "GitLab flint.si", **gitlab_activity(since)},
        {"name": "git.urek.eu", **urek_activity(since, login)},
    ]

    combined: Dict[str, int] = {}
    for row in rows:
        for day, count in row["by_day"].items():
            combined[day] = combined.get(day, 0) + count

    gh_api.ensure_dir("generated")
    with open("generated/multisource.svg", "w") as f:
        f.write(render(rows, combined, days, since))
    summary = ", ".join(f"{r['name']}={sum(r['by_day'].values())}({r['status']})" for r in rows)
    print(f"generated/multisource.svg written · {days}d · {summary}")


if __name__ == "__main__":
    main()