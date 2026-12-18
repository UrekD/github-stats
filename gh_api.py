#!/usr/bin/python3
"""
Minimal synchronous GitHub API helpers for the extra stat cards.

The original generator is fully async (aiohttp) because it fans out over many
GraphQL pages. These cards are small and single-shot, so plain requests keeps
them easy to read and test.
"""

import json
import os
from typing import Any, Dict, List, Optional

import requests

API = "https://api.github.com"


def _headers() -> Dict[str, str]:
    token = os.getenv("ACCESS_TOKEN") or os.getenv("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("ACCESS_TOKEN (or GITHUB_TOKEN) must be set")
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def graphql(query: str) -> Dict[str, Any]:
    """
    Run a GraphQL (v4) query and return the "data" object.
    """
    r = requests.post(f"{API}/graphql", headers=_headers(), json={"query": query}, timeout=30)
    r.raise_for_status()
    payload = r.json()
    if "errors" in payload:
        raise RuntimeError(json.dumps(payload["errors"])[:400])
    return payload.get("data", {})


def rest(path: str) -> Optional[Any]:
    """
    Run a REST (v3) GET. Returns None when GitHub answers 204 No Content,
    which it does for endpoints with nothing to report (empty traffic stats).
    """
    path = path.lstrip("/")
    r = requests.get(f"{API}/{path}", headers=_headers(), timeout=30)
    if r.status_code == 204:
        return None
    r.raise_for_status()
    return r.json()


def owned_repos(max_repos: int = 300) -> List[Dict[str, Any]]:
    """
    List repositories owned by the authenticated user (newest activity first).
    Traffic endpoints require admin access, so contributed-to repos are not
    included here.
    """
    repos: List[Dict[str, Any]] = []
    for page in range(1, (max_repos // 100) + 2):
        batch = rest(f"user/repos?per_page=100&page={page}&type=owner")
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
    return repos[:max_repos]


def ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)