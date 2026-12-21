#!/usr/bin/python3
"""
Cross-platform contribution heatmap.

GitHub's profile already renders its own contribution graph, so this card exists
to show activity GitHub cannot see: the Flint GitLab instance and the
self-hosted git.urek.eu instance, merged into one map of squares. Each square is
one day, shaded by the combined contribution count across every reachable
source.

Sources are optional and named only by platform - repository and project names
are never rendered, so the card is safe to embed on a public profile.

git.urek.eu resolves to a private address (172.22.2.222) and is unreachable from
GitHub-hosted runners, so it is exported from inside the network and committed as
a snapshot; CI reads that file when the live API cannot be reached.

Env:
  ACCESS_TOKEN / GITHUB_TOKEN  GitHub token (required)
  GITLAB_TOKEN                 Read-only API token for the GitLab instance
  UREK_TOKEN                   Token for git.urek.eu
  GITLAB_URL                   default https://gitlab.flint.si
  UREK_URL                     default https://git.urek.eu
  MULTISOURCE_DAYS             lookback window in days, default 365
  FORGEJO_SNAPSHOT             default data/forgejo-activity.json

Run with --export-forgejo from inside the network to refresh that snapshot:
  UREK_TOKEN=... python3 generate_multisource.py --export-forgejo
"""

import datetime as dt
import json
import os
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

import gh_api
from svg_style import card

WIDTH = 440
CELL = 5
GAP = 2
FORGEJO_SNAPSHOT = os.getenv("FORGEJO_SNAPSHOT", "data/forgejo-activity.json")
WEEKDAYS = ("Mon", "Wed", "Fri")


def _get(url: str, token: str, timeout: int = 30, **params: Any) -> Optional[Any]:
    """
    GET a JSON endpoint, returning None when unavailable.
    """
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        r = requests.get(
            url, headers=headers, params=params or None, timeout=timeout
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


def gitlab_activity(
    since: dt.date, max_pages: int = 10, max_projects: int = 60
) -> Dict[str, Any]:
    """
    Commits per day actually authored by the user.

    Push events are used only to find *which* projects were active - this
    instance has 600+ member projects, so walking all of them would cost
    hundreds of calls. Their commit_count is deliberately not trusted as the
    answer: it counts commits pushed, so rebases, force-pushes and merge-request
    merges re-count commits that were already counted, inflating the total.
    Each active project is therefore re-read and counted per commit SHA,
    keeping only commits this user authored.
    """
    token = os.getenv("GITLAB_TOKEN")
    if not token:
        return {"by_day": {}, "repos": 0, "status": "no token"}
    base = os.getenv("GITLAB_URL", "https://gitlab.flint.si").rstrip("/")
    me = _get(f"{base}/api/v4/user", token)
    if not isinstance(me, dict):
        return {"by_day": {}, "repos": 0, "status": "auth failed"}

    identities = {
        x.lower()
        for x in (
            me.get("username", ""),
            me.get("name", ""),
            me.get("email", ""),
            me.get("public_email", ""),
        )
        if x
    }

    # Pass 1: which projects saw pushes (an upper bound, not the answer)
    active: Set[int] = set()
    pushed = 0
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
            pushed += (event.get("push_data") or {}).get("commit_count", 0) or 0
            if event.get("project_id"):
                active.add(event["project_id"])
        if len(events) < 100:
            break

    # Pass 2: count authored commits per active project, deduplicated by SHA
    by_day: Dict[str, int] = {}
    seen: Set[str] = set()
    counted_projects = 0
    for pid in sorted(active)[:max_projects]:
        had = False
        for page in range(1, 4):
            commits = _get(
                f"{base}/api/v4/projects/{pid}/repository/commits",
                token,
                since=since.isoformat(),
                per_page=100,
                page=page,
            )
            if not isinstance(commits, list) or not commits:
                break
            for commit in commits:
                sha = commit.get("id", "")
                if not sha or sha in seen:
                    continue
                author = (commit.get("author_email", "") or "").lower()
                name = (commit.get("author_name", "") or "").lower()
                if identities and author not in identities and name not in identities:
                    continue
                seen.add(sha)
                had = True
                day = _day(commit.get("created_at") or commit.get("committed_date"))
                if day:
                    by_day[day] = by_day.get(day, 0) + 1
            if len(commits) < 100:
                break
        if had:
            counted_projects += 1

    print(
        f"gitlab: push events report {pushed} commits, "
        f"{len(seen)} authored across {counted_projects} project(s)"
    )
    return {"by_day": by_day, "repos": counted_projects, "status": "ok", "note": "live"}


def _load_forgejo_snapshot(since: dt.date) -> Optional[Dict[str, int]]:
    """
    Read a previously exported Forgejo snapshot, dropping days outside window.
    """
    if not os.path.isfile(FORGEJO_SNAPSHOT):
        return None
    try:
        with open(FORGEJO_SNAPSHOT) as f:
            payload = json.load(f)
    except (OSError, ValueError) as e:
        print(f"{FORGEJO_SNAPSHOT} unreadable: {e!r}")
        return None
    days = payload.get("days", {}) if isinstance(payload, dict) else {}
    low, high = since.isoformat(), dt.date.today().isoformat()
    return {d: c for d, c in days.items() if low <= d <= high}


def urek_activity(since: dt.date, login: str) -> Dict[str, Any]:
    """
    Commits per day on git.urek.eu.

    The host is only reachable from inside the network, so a failed probe falls
    back to the committed snapshot rather than stalling the workflow on
    per-repository timeouts.
    """
    token = os.getenv("UREK_TOKEN")
    base = os.getenv("UREK_URL", "https://git.urek.eu").rstrip("/")
    if token:
        probe = _get(f"{base}/api/v1/user", token, timeout=6)
        if not isinstance(probe, dict):
            print("git.urek.eu unreachable - falling back to snapshot")
    else:
        print("no UREK_TOKEN - falling back to snapshot")

    snapshot = _load_forgejo_snapshot(since)
    if snapshot is not None:
        generated = ""
        try:
            with open(FORGEJO_SNAPSHOT) as f:
                generated = json.load(f).get("generated_at", "")[:10]
        except (OSError, ValueError):
            pass
        label = f"snapshot {generated}" if generated else "snapshot"
        return {"by_day": snapshot, "repos": 0, "status": "ok", "note": label}

    return urek_activity_live(since, login)


def urek_activity_live(since: dt.date, login: str) -> Dict[str, Any]:
    """
    Live per-day commit counts on git.urek.eu, filtered to the user's commits.

    --export-forgejo calls this directly: an export must always pull fresh
    numbers, never re-wrap the stale snapshot on disk.

    This instance's commits API ignores author=, since= and limit>50
    (verified live 2026-12-21), so everything is done client-side: paginate
    50/page, union SHAs across branches (merged feature branches share
    history; unmerged ones contribute their own), then keep commits whose
    author name/email contains "urek" within the window. Rebases that mint
    new SHAs for the same patch can double-count across branches - accepted.
    """
    token = os.getenv("UREK_TOKEN")
    base = os.getenv("UREK_URL", "https://git.urek.eu").rstrip("/")
    if not token:
        return {"by_day": {}, "repos": 0, "status": "no data"}
    me = _get(f"{base}/api/v1/user", token)
    if not isinstance(me, dict):
        return {"by_day": {}, "repos": 0, "status": "no data"}
    login = me.get("login", "") or login
    repos_list = _get(f"{base}/api/v1/user/repos", token, limit=50)
    since_iso = since.isoformat()
    by_day: Dict[str, int] = {}
    repos = 0
    for repo in repos_list if isinstance(repos_list, list) else []:
        owner = (repo.get("owner") or {}).get("login", "")
        full = f"{owner}/{repo.get('name', '')}"
        branches = _get(f"{base}/api/v1/repos/{full}/branches", token, limit=50)
        if not isinstance(branches, list) or not branches:
            branches = [{"name": repo.get("default_branch") or "HEAD"}]
        if len(branches) > 12:
            print(f"{full}: {len(branches)} branches - capping at 12")
        # Default branch first, so a capped branch list still covers it.
        dflt = repo.get("default_branch")
        branches.sort(key=lambda b: b.get("name") != dflt if isinstance(b, dict) else True)
        branches = branches[:12]
        seen: Set[str] = set()
        mine = 0
        for br in branches:
            name = br.get("name") if isinstance(br, dict) else None
            if not name:
                continue
            for page_no in range(1, 121):
                batch = _get(
                    f"{base}/api/v1/repos/{full}/commits",
                    token,
                    limit=50,
                    page=page_no,
                    sha=name,
                )
                if not isinstance(batch, list) or not batch:
                    break
                newest_author = ""
                for c in batch:
                    sha = c.get("sha")
                    if not sha or sha in seen:
                        continue
                    seen.add(sha)
                    author = c.get("commit", {}).get("author", {}) or {}
                    ident = f"{author.get('name', '')} {author.get('email', '')}".lower()
                    day = _day(author.get("date"))
                    newest_author = max(newest_author, day or "")
                    if "urek" in ident and day and day >= since_iso:
                        by_day[day] = by_day.get(day, 0) + 1
                        mine += 1
                if len(batch) < 50:
                    break
                # Newest-first: once even the newest author date on a full
                # page is before the window, the in-window slice is covered.
                if newest_author and newest_author < since_iso:
                    break
                if page_no == 120:
                    print(f"{full}@{name}: hit the 6000-commit ceiling - count is a floor")
        if mine:
            repos += 1
    return {"by_day": by_day, "repos": repos, "status": "ok", "note": "live"}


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
    total = sum(sum(r["by_day"].values()) for r in rows)
    for row in rows:
        detail = (
            f'{sum(row["by_day"].values()):,} commits'
            + (f' ({row["note"]})' if row.get("note") and row["status"] == "ok" else "")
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
    days = int(os.getenv("MULTISOURCE_DAYS", "365"))
    today = dt.date.today()
    since = today - dt.timedelta(days=days)

    token = os.getenv("ACCESS_TOKEN") or os.getenv("GITHUB_TOKEN") or ""
    me = gh_api.rest("user") if token else None
    login = (me or {}).get("login", "")

    rows = [
        {"name": "GitHub", **github_activity(since, login)},
        {"name": "GitLab (private)", **gitlab_activity(since)},
        {"name": "Forgejo (private)", **urek_activity(since, login)},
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


def export_forgejo(days: int) -> None:
    """
    Write the Forgejo snapshot from inside the network. Run this locally; the
    resulting file is committed so CI can use it without reaching the host.
    """
    since = dt.date.today() - dt.timedelta(days=days)
    token = os.getenv("UREK_TOKEN")
    if not token:
        raise SystemExit("UREK_TOKEN must be set to export a snapshot")
    base = os.getenv("UREK_URL", "https://git.urek.eu").rstrip("/")
    me = _get(f"{base}/api/v1/user", token)
    login = (me or {}).get("login", "")
    result = urek_activity_live(since, login)
    if result["status"] != "ok":
        raise SystemExit(f"export failed: {result['status']}")
    # The API filters by committer date while we bucket by author date, so
    # rebased commits can land outside the window; keep the file consistent
    # with its own window_days.
    by_day = {d: c for d, c in result["by_day"].items() if d >= since.isoformat()}
    gh_api.ensure_dir(os.path.dirname(FORGEJO_SNAPSHOT))
    with open(FORGEJO_SNAPSHOT, "w") as f:
        json.dump(
            {
                "source": "git.urek.eu",
                "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                "window_days": days,
                "days": by_day,
            },
            f,
            indent=1,
            sort_keys=True,
        )
        f.write("\n")
    print(
        f"{FORGEJO_SNAPSHOT} written: {sum(by_day.values())} commits "
        f"across {len(by_day)} active days ({days}d window)"
    )


if __name__ == "__main__":
    import sys

    if "--export-forgejo" in sys.argv:
        export_forgejo(int(os.getenv("MULTISOURCE_DAYS", "365")))
    else:
        main()