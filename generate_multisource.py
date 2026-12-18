#!/usr/bin/python3
"""
Cross-platform contribution card.

GitHub's own profile already shows its contribution graph, so this card exists
to aggregate activity that GitHub cannot see: the Flint GitLab instance and the
self-hosted git.urek.eu (Gitea-family) instance, alongside GitHub.

Each platform is optional. A platform whose token is not configured is skipped
and reported as such rather than failing the whole card, so the workflow can run
before every secret exists.

Env:
  ACCESS_TOKEN / GITHUB_TOKEN  GitHub token (required)
  GITLAB_TOKEN                 Personal access token for the GitLab instance
  UREK_TOKEN                   Token for git.urek.eu
  GITLAB_URL                   default https://gitlab.flint.si
  UREK_URL                     default https://git.urek.eu
  MULTISOURCE_DAYS             lookback window in days, default 30
"""

import datetime as dt
import os
from typing import Any, Dict, List, Optional, Set

import requests

import gh_api
from svg_style import card

WIDTH = 420
ROW_H = 24


def _get(url: str, token: str, **params: Any) -> Optional[Any]:
    """
    GET a JSON endpoint, returning None when unavailable.
    """
    try:
        r = requests.get(
            url,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            params=params or None,
            timeout=30,
        )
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


def _identities(logins: Set[str], names: Set[str]) -> Set[str]:
    """
    Lower-cased identity strings used to match commit authors.
    """
    out = {x.lower() for x in logins if x}
    out |= {x.lower() for x in names if x}
    return out


def github_activity(since: dt.datetime, login: str) -> Dict[str, Any]:
    """
    Count commits on owned repositories inside the window.

    The GitHub commits endpoint filters by author server-side, so every row it
    returns already belongs to this user. Capped at 100 commits per repo.

    Note: owned repos only. Commits in other people's repositories are not
    visible through this path.
    """
    token = os.getenv("ACCESS_TOKEN") or os.getenv("GITHUB_TOKEN") or ""
    commits = repos = 0
    for repo in gh_api.owned_repos():
        page = _get(
            f"https://api.github.com/repos/{repo['full_name']}/commits",
            token,
            author=login,
            since=since.isoformat(),
            per_page=100,
        )
        if not isinstance(page, list) or not page:
            continue
        repos += 1
        commits += len(page)
    return {"repos": repos, "commits": commits, "status": "ok"}


def gitlab_activity(since: dt.datetime, ids: Set[str]) -> Dict[str, Any]:
    """
    Count commits across every project the token's user belongs to.

    GitLab filters commits by author email/name rather than username, so the
    match is done client-side against every known identity.
    """
    token = os.getenv("GITLAB_TOKEN")
    if not token:
        return {"repos": 0, "commits": 0, "status": "no token"}
    base = os.getenv("GITLAB_URL", "https://gitlab.flint.si").rstrip("/")
    me = _get(f"{base}/api/v4/user", token)
    if not isinstance(me, dict):
        return {"repos": 0, "commits": 0, "status": "auth failed"}
    ids = ids | _identities({me.get("username", "")}, {me.get("name", "")})
    projects = _get(f"{base}/api/v4/projects", token, membership=True, per_page=100)
    commits = repos = 0
    for proj in projects if isinstance(projects, list) else []:
        page = _get(
            f"{base}/api/v4/projects/{proj['id']}/repository/commits",
            token,
            since=since.date().isoformat(),
            per_page=100,
        )
        if not isinstance(page, list):
            continue
        hits = sum(
            1
            for c in page
            if (c.get("author_email", "") or "").lower() in ids
            or (c.get("author_name", "") or "").lower() in ids
        )
        if hits:
            repos += 1
            commits += hits
    return {"repos": repos, "commits": commits, "status": "ok"}


def urek_activity(since: dt.datetime, ids: Set[str], login: str) -> Dict[str, Any]:
    """
    Count commits on git.urek.eu repositories (Gitea-family API).
    """
    token = os.getenv("UREK_TOKEN")
    if not token:
        return {"repos": 0, "commits": 0, "status": "no token"}
    base = os.getenv("UREK_URL", "https://git.urek.eu").rstrip("/")
    me = _get(f"{base}/api/v1/user", token)
    if not isinstance(me, dict):
        return {"repos": 0, "commits": 0, "status": "auth failed"}
    login = me.get("login", "") or login
    ids = ids | {login.lower()} if login else ids
    repos_list = _get(f"{base}/api/v1/user/repos", token, limit=50)
    commits = repos = 0
    for repo in repos_list if isinstance(repos_list, list) else []:
        owner = (repo.get("owner") or {}).get("login", "")
        page = _get(
            f"{base}/api/v1/repos/{owner}/{repo.get('name', '')}/commits",
            token,
            author=login,
            since=since.isoformat(),
            limit=100,
        )
        if not isinstance(page, list):
            continue
        if not page:
            continue
        repos += 1
        commits += len(page)
    return {"repos": repos, "commits": commits, "status": "ok"}


def render(rows: List[Dict[str, Any]], days: int) -> str:
    """
    Draw the aggregated card.
    """
    active = [r for r in rows if r["status"] == "ok"]
    height = 62 + ROW_H * max(len(rows), 1) + 30
    total_commits = sum(r["commits"] for r in active)
    peak = max((r["commits"] for r in active), default=0) or 1

    body = []
    y = 52
    for row in rows:
        if row["status"] == "ok":
            bar_w = int(120 * row["commits"] / peak)
            detail = f'<rect class="bar-track" x="170" y="{y - 9}" width="120" height="10" />' \
                     f'<rect class="bar" x="170" y="{y - 9}" width="{max(bar_w, 1)}" height="10" />' \
                     f'<text class="value" x="300" y="{y}">{row["commits"]:,}</text>' \
                     f'<text class="muted" x="348" y="{y}">{row["repos"]}r</text>'
        else:
            detail = f'<text class="muted" x="170" y="{y}">{row["status"]}</text>'
        body.append(
            f'<text class="label" x="20" y="{y}">{row["name"][:22]}</text>{detail}'
        )
        y += ROW_H

    body.append(
        f'<text class="muted" x="20" y="{y + 8}">'
        f'{total_commits:,} commits across {len(active)} platform(s) · last {days} days · '
        f'r = repos touched</text>'
    )
    return card(WIDTH, height, "Contributions (all sources)", "\n".join(body))


def main() -> None:
    days = int(os.getenv("MULTISOURCE_DAYS", "30"))
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)

    token = os.getenv("ACCESS_TOKEN") or os.getenv("GITHUB_TOKEN") or ""
    me = gh_api.rest("user") if token else None
    login = (me or {}).get("login", "")
    ids = _identities({login}, {(me or {}).get("name", "")})

    rows = [
        {"name": "GitHub", **github_activity(since, login)},
        {"name": "GitLab (flint.si)", **gitlab_activity(since, ids)},
        {"name": "git.urek.eu", **urek_activity(since, ids, login)},
    ]
    gh_api.ensure_dir("generated")
    with open("generated/multisource.svg", "w") as f:
        f.write(render(rows, days))
    summary = ", ".join(f"{r['name']}={r['commits']}({r['status']})" for r in rows)
    print(f"generated/multisource.svg written · {days}d window · {summary}")


if __name__ == "__main__":
    main()