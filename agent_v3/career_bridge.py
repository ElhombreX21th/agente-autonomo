"""Local operator bridge for privately queued career browser workflows.

GitHub carries instructions only; it cannot approve or run the local browser.
Use a private repository, a locally authenticated gh CLI and a visible terminal.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlparse

from .browser_batch import run_batch
from .browser_workflow import BrowserApproval, BrowserWorkflow

PROFILE_FIELDS = frozenset({
    "CAREER_FIRST_NAME", "CAREER_LAST_NAME", "CAREER_EMAIL", "CAREER_PHONE",
    "CAREER_CITY", "CAREER_COUNTRY", "CAREER_LINKEDIN", "CAREER_GITHUB",
    "CAREER_POSTAL_CODE", "CAREER_SALARY", "CAREER_WORK_AUTHORIZATION",
})
REPO_PATTERN = r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
MAX_BODY = 40_000


def gh(*args: str) -> str:
    result = subprocess.run(["gh", *args], capture_output=True, text=True,
                            check=True, timeout=30)
    return result.stdout


def require_private_repo(repo: str) -> None:
    if not re.fullmatch(REPO_PATTERN, repo):
        raise ValueError("Configure CAREER_QUEUE_REPO as owner/private-repo")
    data = json.loads(gh("repo", "view", repo, "--json", "visibility"))
    if data.get("visibility") != "PRIVATE":
        raise ValueError("Career queue must be a private repository")


def parse_workflow(body: str, approved_hosts: set[str]) -> BrowserWorkflow:
    if not body or len(body) > MAX_BODY:
        raise ValueError("Issue body must contain bounded workflow JSON")
    workflow = BrowserWorkflow.model_validate_json(body)
    if not approved_hosts or not set(workflow.allowed_hosts) <= approved_hosts:
        raise ValueError("Workflow hosts must be explicitly allowed by the local operator")
    if workflow.steps[0].action != "goto":
        raise ValueError("Workflow must start with approved navigation")
    for step in workflow.steps:
        if step.action == "goto" and urlparse(step.value or "").scheme != "https":
            raise ValueError("Remote queue supports HTTPS only")
        if step.secret_env and step.secret_env not in PROFILE_FIELDS:
            raise ValueError("Only designated local candidate fields may be used")
    return workflow


def fetch_workflow(repo: str, number: int, approved_hosts: set[str]):
    require_private_repo(repo)
    issue = json.loads(gh("issue", "view", str(number), "--repo", repo,
                          "--json", "title,body,state,author,url"))
    if issue.get("state") != "OPEN" or not issue.get("title", "").startswith("[career-agent] "):
        raise ValueError("Expected an open issue with the [career-agent] prefix")
    return issue, parse_workflow(issue["body"], approved_hosts)


def reserve_issue(root: Path, repo: str, number: int, digest: str) -> Path:
    """Never automatically retry an issue: submission may already have occurred."""
    key = hashlib.sha256(f"{repo.lower()}#{number}".encode()).hexdigest()
    ledger = root / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    record = ledger / f"{key}.json"
    with record.open("x", encoding="utf-8") as stream:
        json.dump({"digest": digest, "status": "started", "issue": number}, stream)
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("issue", type=int, help="Private GitHub issue number")
    parser.add_argument("--execute", action="store_true", help="Review and execute locally")
    parser.add_argument("--report", action="store_true", help="Post only status and digest to the private issue")
    args = parser.parse_args()
    if args.issue < 1:
        parser.error("Issue number must be positive")
    repo = os.environ.get("CAREER_QUEUE_REPO", "")
    hosts = {host.strip().lower() for host in os.environ.get("CAREER_ALLOWED_HOSTS", "").split(",") if host.strip()}
    root = Path(os.environ.get("CAREER_OUTPUT_DIR", ".agent-v3/career")).resolve()
    issue, workflow = fetch_workflow(repo, args.issue, hosts)
    print(json.dumps({"issue": issue.get("url"), "author": issue.get("author"),
                      "preview": workflow.preview(),
                      "ordered_steps": json.loads(workflow.canonical())["steps"]},
                     indent=2, ensure_ascii=False))
    # The step list contains environment variable names only, never their contents.
    # Avoid placing personal data in issue bodies, even in private repositories.
    if not args.execute:
        return
    if not os.isatty(0):
        raise SystemExit("Execution requires an interactive local terminal")
    digest = workflow.digest()
    if input(f"Review destinations, steps and local files. Type the full digest {digest} to execute: ").strip() != digest:
        raise SystemExit("Not approved; nothing executed")
    # Reject changed or closed issues before reserving or executing.
    _, fresh = fetch_workflow(repo, args.issue, hosts)
    if fresh.digest() != digest:
        raise SystemExit("Issue changed; request a new preview")
    record = reserve_issue(root, repo, args.issue, digest)
    approval = BrowserApproval(digest, role="master")
    # Inherit the local operator's browser configuration; no secret values go to GitHub.
    result = run_batch([workflow], {digest: approval}, root / "runs" / record.stem)[0]
    record.write_text(json.dumps({"digest": digest, "status": result.status,
                                  "issue": args.issue}, indent=2), encoding="utf-8")
    print(json.dumps({"status": result.status, "output_dir": result.output_dir,
                      "digest": digest}, ensure_ascii=False))
    if args.report:
        require_private_repo(repo)
        gh("issue", "comment", str(args.issue), "--repo", repo, "--body",
           f"Local browser workflow status: {result.status}. Plan digest: {digest}. "
           "Completed means the workflow ran; application receipt must be verified separately.")


if __name__ == "__main__":
    main()
