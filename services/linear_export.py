"""Export detected moments to Linear as issues (GraphQL).

One issue per moment, labelled `playlens-auto` for easy post-demo cleanup,
throttled to 1/sec. Gracefully no-ops with a clear message if the Linear env
vars aren't configured yet.
"""
from __future__ import annotations

import asyncio

import httpx

import config
from state import Moment

API = "https://api.linear.app/graphql"
LABEL_NAME = "playlens-auto"

ISSUE_CREATE = """
mutation IssueCreate($input: IssueCreateInput!) {
  issueCreate(input: $input) { success issue { id url identifier } }
}
"""
TEAM_LABELS = """
query TeamLabels($teamId: String!) {
  team(id: $teamId) { labels(first: 100) { nodes { id name } } }
}
"""
LABEL_CREATE = """
mutation LabelCreate($input: IssueLabelCreateInput!) {
  issueLabelCreate(input: $input) { success issueLabel { id } }
}
"""

_label_id: str | None = None


def _configured() -> bool:
    return bool(config.LINEAR_API_KEY and config.LINEAR_TEAM_ID)


def _headers() -> dict:
    return {"Authorization": config.LINEAR_API_KEY, "Content-Type": "application/json"}


async def _gql(client: httpx.AsyncClient, query: str, variables: dict) -> dict:
    r = await client.post(API, headers=_headers(), json={"query": query, "variables": variables})
    r.raise_for_status()
    data = r.json()
    if data.get("errors"):
        raise RuntimeError(data["errors"])
    return data["data"]


async def _ensure_label(client: httpx.AsyncClient) -> str | None:
    global _label_id
    if _label_id:
        return _label_id
    try:
        data = await _gql(client, TEAM_LABELS, {"teamId": config.LINEAR_TEAM_ID})
        for node in data["team"]["labels"]["nodes"]:
            if node["name"] == LABEL_NAME:
                _label_id = node["id"]
                return _label_id
        created = await _gql(client, LABEL_CREATE, {
            "input": {"name": LABEL_NAME, "teamId": config.LINEAR_TEAM_ID, "color": "#8b5cf6"}
        })
        _label_id = created["issueLabelCreate"]["issueLabel"]["id"]
    except Exception as e:
        print(f"linear: label setup skipped ({e})")
        _label_id = None
    return _label_id


def _issue_input(title: str, description: str, label_id: str | None) -> dict:
    inp: dict = {"teamId": config.LINEAR_TEAM_ID, "title": title, "description": description}
    if config.LINEAR_PROJECT_ID:
        inp["projectId"] = config.LINEAR_PROJECT_ID
    if label_id:
        inp["labelIds"] = [label_id]
    return inp


def _describe(m: Moment) -> str:
    mins, secs = divmod(max(0, m.ts) // 1000, 60)
    return (
        f"**Session:** HackStorm 2.0 PlayLens demo\n"
        f"**Timestamp:** {mins}:{secs:02d}\n"
        f"**Signal:** {m.kind}\n"
        f"**Suggested category:** {m.category}\n\n"
        f"> {m.transcript or '(no transcript)'}\n\n"
        f"_Auto-captured by PlayLens._"
    )


async def create_test_issue() -> dict:
    if not _configured():
        return {"ok": False, "error": "LINEAR_API_KEY / LINEAR_TEAM_ID not set"}
    async with httpx.AsyncClient(timeout=20) as client:
        label = await _ensure_label(client)
        data = await _gql(client, ISSUE_CREATE, {
            "input": _issue_input(
                "PlayLens test issue",
                "Smoke test from the PlayLens laptop service.",
                label,
            )
        })
        issue = data["issueCreate"]["issue"]
        return {"ok": True, "issue_url": issue["url"], "id": issue.get("identifier")}


async def export_moments(moments: list[Moment]) -> dict:
    if not _configured():
        return {"ok": False, "count": 0, "error": "LINEAR_API_KEY / LINEAR_TEAM_ID not set"}
    if not moments:
        return {"ok": True, "count": 0, "url": ""}
    first_url = ""
    ids: list[str] = []
    count = 0
    async with httpx.AsyncClient(timeout=20) as client:
        label = await _ensure_label(client)
        for m in moments:
            try:
                data = await _gql(client, ISSUE_CREATE, {
                    "input": _issue_input(m.headline, _describe(m), label)
                })
                issue = data["issueCreate"]["issue"]
                first_url = first_url or issue["url"]
                if issue.get("identifier"):
                    ids.append(issue["identifier"])  # e.g. "WHI-123"
                count += 1
            except Exception as e:
                print(f"linear: failed to create issue for {m.id}: {e}")
            await asyncio.sleep(1.0)  # throttle: 1 issue/sec
    return {"ok": count > 0, "count": count, "url": first_url, "ids": ids}
