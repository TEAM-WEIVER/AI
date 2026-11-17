#!/usr/bin/env python3
"""Small Linear helper for GitHub workflows and local branch automation."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request


LINEAR_API_URL = "https://api.linear.app/graphql"


def team_key() -> str:
    return os.getenv("LINEAR_TEAM_KEY", "WEI").upper()


def workspace_slug() -> str:
    return os.getenv("LINEAR_WORKSPACE_SLUG", "weiver")


def issue_pattern() -> re.Pattern[str]:
    return re.compile(rf"\b{re.escape(team_key())}-[0-9]+\b", re.IGNORECASE)


def extract_issue_key(text: str) -> str:
    match = issue_pattern().search(text or "")
    if not match:
        raise SystemExit(
            f"Linear 이슈 키가 필요합니다. 예: {team_key()}-15 를 브랜치명, PR 제목, PR 본문 중 하나에 넣어주세요."
        )
    return match.group(0).upper()


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_value).strip("-").lower()
    return slug or "task"


def require_api_key() -> str:
    api_key = os.getenv("LINEAR_API_KEY", "")
    if not api_key:
        raise SystemExit(
            "LINEAR_API_KEY가 필요합니다. GitHub Actions에는 Repository secret으로, 로컬에서는 환경변수로 설정해주세요."
        )
    return api_key


def graphql(query: str, variables: dict | None = None) -> dict:
    payload = json.dumps({"query": query, "variables": variables or {}}).encode()
    request = urllib.request.Request(
        LINEAR_API_URL,
        data=payload,
        headers={
            "Authorization": require_api_key(),
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(errors="replace")
        raise SystemExit(f"Linear API 요청 실패: HTTP {exc.code}\n{detail}") from exc
    except urllib.error.URLError as exc:
        raise SystemExit(f"Linear API 요청 실패: {exc}") from exc

    if body.get("errors"):
        raise SystemExit("Linear API 오류:\n" + json.dumps(body["errors"], ensure_ascii=False, indent=2))

    return body["data"]


def get_issue(issue_key: str) -> dict:
    data = graphql(
        """
        query Issue($id: String!) {
          issue(id: $id) {
            id
            identifier
            title
            url
            state {
              id
              name
              type
            }
            team {
              id
              key
              name
              states {
                nodes {
                  id
                  name
                  type
                }
              }
            }
          }
        }
        """,
        {"id": issue_key},
    )
    issue = data.get("issue")
    if not issue:
        raise SystemExit(f"Linear 이슈를 찾을 수 없습니다: {issue_key}")
    return issue


def validate_issue(issue_key: str) -> dict:
    issue = get_issue(issue_key)
    print(f"{issue['identifier']} {issue['title']}")
    print(issue["url"])
    return issue


def find_team(team_name_or_key: str) -> dict:
    data = graphql(
        """
        query Teams {
          teams {
            nodes {
              id
              key
              name
            }
          }
        }
        """
    )
    wanted = team_name_or_key.lower()
    for team in data["teams"]["nodes"]:
        if team["key"].lower() == wanted or team["name"].lower() == wanted:
            return team
    available = ", ".join(f"{team['name']}({team['key']})" for team in data["teams"]["nodes"])
    raise SystemExit(f"Linear 팀을 찾을 수 없습니다: {team_name_or_key}. 사용 가능: {available}")


def create_issue(args: argparse.Namespace) -> dict:
    team = find_team(args.team)
    input_data = {
        "teamId": team["id"],
        "title": args.title,
        "description": args.description or "",
        "priority": args.priority,
    }
    data = graphql(
        """
        mutation CreateIssue($input: IssueCreateInput!) {
          issueCreate(input: $input) {
            success
            issue {
              id
              identifier
              title
              url
            }
          }
        }
        """,
        {"input": input_data},
    )
    payload = data["issueCreate"]
    if not payload["success"]:
        raise SystemExit("Linear 이슈 생성에 실패했습니다.")
    issue = payload["issue"]
    slug = slugify(args.slug) if args.slug else slugify(args.title)
    issue["branchName"] = f"{args.type}/{issue['identifier']}-{slug}"
    return issue


def transition_issue(issue_key: str, state_name: str) -> None:
    issue = get_issue(issue_key)
    if issue["state"]["name"].lower() == state_name.lower():
        print(f"{issue_key} already in {state_name}")
        return

    state = find_state(issue, state_name)
    if not state:
        available = ", ".join(item["name"] for item in issue["team"]["states"]["nodes"])
        raise SystemExit(f"Linear 상태를 찾을 수 없습니다: {state_name}. 사용 가능: {available}")

    update_issue_state(issue_key, state["id"])


def find_state(issue: dict, state_name: str) -> dict | None:
    return next(
        (item for item in issue["team"]["states"]["nodes"] if item["name"].lower() == state_name.lower()),
        None,
    )


def find_completed_state(issue: dict) -> dict:
    states = issue["team"]["states"]["nodes"]
    preferred_state = os.getenv("LINEAR_DONE_STATE", "Done")
    preferred = next(
        (
            item
            for item in states
            if item["type"] == "completed" and item["name"].lower() == preferred_state.lower()
        ),
        None,
    )
    if preferred:
        return preferred

    completed = next((item for item in states if item["type"] == "completed"), None)
    if completed:
        return completed

    available = ", ".join(f"{item['name']}({item['type']})" for item in states)
    raise SystemExit(f"Linear 완료 상태를 찾을 수 없습니다. 사용 가능: {available}")


def update_issue_state(issue_key: str, state_id: str) -> None:
    data = graphql(
        """
        mutation UpdateIssue($id: String!, $input: IssueUpdateInput!) {
          issueUpdate(id: $id, input: $input) {
            success
            issue {
              identifier
              state {
                name
              }
            }
          }
        }
        """,
        {"id": issue_key, "input": {"stateId": state_id}},
    )
    payload = data["issueUpdate"]
    if not payload["success"]:
        raise SystemExit(f"{issue_key} 상태 변경에 실패했습니다.")
    print(f"{payload['issue']['identifier']} -> {payload['issue']['state']['name']}")


def close_issue(issue_key: str) -> None:
    issue = get_issue(issue_key)
    if issue["state"]["type"] == "completed":
        print(f"{issue_key} already completed: {issue['state']['name']}")
        return

    state = find_completed_state(issue)
    update_issue_state(issue_key, state["id"])


def attach_pr(issue_key: str, pr_url: str, pr_title: str) -> None:
    data = graphql(
        """
        mutation AttachPR($input: AttachmentCreateInput!) {
          attachmentCreate(input: $input) {
            success
            attachment {
              id
              title
              url
            }
          }
        }
        """,
        {"input": {"issueId": issue_key, "url": pr_url, "title": pr_title}},
    )
    payload = data["attachmentCreate"]
    if not payload["success"]:
        raise SystemExit(f"{issue_key}에 PR 링크 첨부를 실패했습니다.")
    print(f"Attached PR to {issue_key}: {payload['attachment']['url']}")


def env_text() -> str:
    return "\n".join(
        [
            os.getenv("PR_TITLE", ""),
            os.getenv("PR_BRANCH", ""),
            os.getenv("PR_BODY", ""),
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Linear issue automation helper")
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract_parser = subparsers.add_parser("extract")
    extract_parser.add_argument("--text", default="")

    extract_env_parser = subparsers.add_parser("extract-env")

    validate_parser = subparsers.add_parser("validate")
    validate_parser.add_argument("--issue-key", required=True)

    create_parser = subparsers.add_parser("create")
    create_parser.add_argument("--team", default=os.getenv("LINEAR_TEAM_NAME", "Weiver"))
    create_parser.add_argument("--title", required=True)
    create_parser.add_argument("--description", default="")
    create_parser.add_argument("--priority", type=int, default=3)
    create_parser.add_argument("--type", default="feat")
    create_parser.add_argument(
        "--slug",
        default=os.getenv("LINEAR_BRANCH_SLUG", ""),
        help="English branch slug. Korean titles otherwise collapse to 'task'.",
    )
    create_parser.add_argument("--json", action="store_true")

    transition_parser = subparsers.add_parser("transition")
    transition_parser.add_argument("--issue-key", required=True)
    transition_parser.add_argument("--state", default=os.getenv("LINEAR_REVIEW_STATE", "In Review"))

    close_parser = subparsers.add_parser("close")
    close_parser.add_argument("--issue-key", required=True)

    attach_parser = subparsers.add_parser("attach-pr")
    attach_parser.add_argument("--issue-key", required=True)
    attach_parser.add_argument("--pr-url", required=True)
    attach_parser.add_argument("--pr-title", required=True)

    args = parser.parse_args()

    if args.command == "extract":
        print(extract_issue_key(args.text))
    elif args.command == "extract-env":
        print(extract_issue_key(env_text()))
    elif args.command == "validate":
        validate_issue(args.issue_key)
    elif args.command == "create":
        issue = create_issue(args)
        if args.json:
            print(json.dumps(issue, ensure_ascii=False))
        else:
            print(f"{issue['identifier']} {issue['title']}")
            print(issue["url"])
            print(issue["branchName"])
    elif args.command == "transition":
        transition_issue(args.issue_key, args.state)
    elif args.command == "close":
        close_issue(args.issue_key)
    elif args.command == "attach-pr":
        attach_pr(args.issue_key, args.pr_url, args.pr_title)


if __name__ == "__main__":
    main()
