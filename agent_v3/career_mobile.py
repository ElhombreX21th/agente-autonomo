"""Private mobile control panel for the career executor. Run on the owner's PC."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import threading
import zipfile
from io import BytesIO
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .browser_batch import run_batch
from .browser_workflow import BrowserApproval
from .career_bridge import fetch_workflow, gh, parse_workflow, require_private_repo, reserve_issue


def config():
    repo = os.environ.get("CAREER_QUEUE_REPO", "")
    hosts = {h.strip().lower() for h in os.environ.get("CAREER_ALLOWED_HOSTS", "").split(",") if h.strip()}
    root = Path(os.environ.get("CAREER_OUTPUT_DIR", ".agent-v3/career")).resolve()
    return repo, hosts, root


def ledger_path(repo: str, root: Path, number: int) -> Path:
    key = hashlib.sha256(f"{repo.lower()}#{number}".encode()).hexdigest()
    return root / "ledger" / f"{key}.json"


def status(number: int) -> dict[str, Any]:
    repo, _, root = config()
    record = ledger_path(repo, root, number)
    if not record.exists():
        return {"issue": number, "status": "pending"}
    try:
        return json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"issue": number, "status": "uncertain_check_portal"}


def list_jobs():
    repo, _, _ = config()
    require_private_repo(repo)
    issues = json.loads(gh("issue", "list", "--repo", repo, "--state", "open",
                           "--limit", "100", "--json", "number,title,url"))
    return [{**i, "status": status(i["number"])["status"]} for i in issues
            if i["title"].startswith("[career-agent] ")]


def preview(number: int):
    repo, hosts, _ = config()
    issue, workflow = fetch_workflow(repo, number, hosts)
    return {"issue": number, "title": issue["title"], "plan": workflow.preview(),
            "ordered_steps": json.loads(workflow.canonical())["steps"],
            "status": status(number)["status"]}


def queue_inspection(url: str, title: str):
    repo, hosts, _ = config()
    require_private_repo(repo)
    parsed = urlparse(url)
    if not parsed.hostname or len(title) > 100 or not title.strip() or "\n" in title:
        raise ValueError("Invalid vacancy title or URL")
    body = json.dumps({"name": title, "allowed_hosts": [parsed.hostname],
                       "steps": [{"action": "goto", "value": url},
                                 {"action": "inspect", "label": "application_fields"}]})
    parse_workflow(body, hosts)
    result = gh("issue", "create", "--repo", repo, "--title",
                "[career-agent] " + title, "--body", body).strip()
    return {"issue_url": result, "status": "pending_mobile_approval"}


class InspectionInput(BaseModel):
    url: str = Field(min_length=1, max_length=3000)
    title: str = Field(min_length=1, max_length=100)


def resume_root() -> Path:
    value = os.environ.get("AGENT_RESUME_DIR", "")
    if not value:
        raise HTTPException(503, "Configure the private resume directory on the PC")
    root = Path(value).resolve()
    if not root.is_dir():
        raise HTTPException(503, "Resume directory is unavailable")
    return root


def safe_resume_name(name: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\.(?:pdf|docx)", name, re.IGNORECASE))


def valid_resume_bytes(name: str, data: bytes) -> bool:
    if name.lower().endswith(".pdf"):
        return data.startswith(b"%PDF-")
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            names = set(archive.namelist())
            return {"[Content_Types].xml", "word/document.xml"} <= names
    except (OSError, zipfile.BadZipFile):
        return False


class ApprovalInput(BaseModel):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


def write_status(record: Path, value: dict):
    tmp = record.with_suffix(".tmp")
    tmp.write_text(json.dumps(value), encoding="utf-8")
    tmp.replace(record)


def create_app():
    token = os.environ.get("CAREER_MOBILE_TOKEN", "")
    if len(token) < 32:
        raise RuntimeError("Set a random CAREER_MOBILE_TOKEN (at least 32 characters)")
    remote = os.environ.get("CAREER_MOBILE_HOST", "").strip().lower()
    if remote and not re.fullmatch(r"[a-z0-9.-]+\.ts\.net", remote):
        raise RuntimeError("Use the exact private Tailscale HTTPS hostname")
    app = FastAPI(title="Career Agent Mobile", docs_url=None, redoc_url=None, openapi_url=None)
    hosts = ["127.0.0.1", "localhost"] + ([remote] if remote else [])
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)
    active = threading.Lock()

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            actual = request.headers.get("authorization", "")
            if not hmac.compare_digest(actual.encode(), ("Bearer " + token).encode()):
                return JSONResponse({"detail": "Authentication required"}, status_code=401)
            origin = request.headers.get("origin")
            allowed = {"http://localhost:8790", "http://127.0.0.1:8790"}
            if remote:
                allowed.add("https://" + remote)
            if origin and origin not in allowed:
                return JSONResponse({"detail": "Origin not allowed"}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
        return response

    @app.get("/", response_class=HTMLResponse)
    def home():
        return HTMLResponse(Path(__file__).with_name("career_mobile.html").read_text(encoding="utf-8"))

    @app.get("/api/jobs")
    def jobs():
        return list_jobs()

    @app.post("/api/jobs/inspect", status_code=201)
    def create_inspection(data: InspectionInput):
        return queue_inspection(data.url, data.title)

    @app.get("/api/resumes")
    def resumes():
        return sorted(p.name for p in resume_root().iterdir()
                      if safe_resume_name(p.name) and p.is_file() and not p.is_symlink())

    @app.put("/api/resumes/{filename}", status_code=201)
    async def upload_resume(filename: str, request: Request):
        if not safe_resume_name(filename):
            raise HTTPException(422, "Use a simple PDF or DOCX filename")
        maximum = 10 * 1024 * 1024
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > maximum:
                raise HTTPException(413, "Maximum resume size is 10 MB")
            data.extend(chunk)
        raw = bytes(data)
        if not valid_resume_bytes(filename, raw):
            raise HTTPException(422, "Invalid PDF or DOCX document")
        target = resume_root() / filename
        try:
            with target.open("xb") as stream:
                stream.write(raw)
        except FileExistsError:
            raise HTTPException(409, "File exists; choose a different filename")
        return {"filename": filename, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}

    @app.get("/api/jobs/{number}/preview")
    def job_preview(number: int):
        return preview(number)

    @app.get("/api/jobs/{number}/status")
    def job_status(number: int):
        return status(number)

    @app.get("/api/jobs/{number}/result")
    def job_result(number: int):
        repo, _, root = config()
        record = ledger_path(repo, root, number)
        if not record.exists():
            raise HTTPException(404, "No execution yet")
        run_root = root / "runs" / record.stem
        candidates = sorted(run_root.glob("*/result.json"))
        if len(candidates) != 1:
            raise HTTPException(404, "No unambiguous result")
        file = candidates[0]
        if file.stat().st_size > 1024 * 1024:
            raise HTTPException(413, "Result too large")
        return json.loads(file.read_text(encoding="utf-8"))

    @app.post("/api/jobs/{number}/execute", status_code=202)
    def execute(number: int, approval: ApprovalInput):
        if number < 1:
            raise HTTPException(422, "Invalid issue")
        if not active.acquire(blocking=False):
            raise HTTPException(409, "One workflow already running")
        try:
            repo, hosts, root = config()
            _, workflow = fetch_workflow(repo, number, hosts)
            digest = workflow.digest()
            if not hmac.compare_digest(digest, approval.digest):
                raise HTTPException(409, "Plan changed: review again")
            try:
                record = reserve_issue(root, repo, number, digest)
            except FileExistsError:
                raise HTTPException(409, "Already reserved; verify portal before any retry")
            def worker():
                try:
                    result = run_batch([workflow], {digest: BrowserApproval(digest, "master")},
                                       root / "runs" / record.stem)[0]
                    write_status(record, {"issue": number, "digest": digest, "status": result.status})
                    try:
                        require_private_repo(repo)
                        gh("issue", "comment", str(number), "--repo", repo, "--body",
                           f"Local workflow: {result.status}. Digest: {digest}. "
                           "A completed workflow is not a confirmed application.")
                    except Exception:
                        pass  # Never retry execution because reporting failed.
                except Exception:
                    write_status(record, {"issue": number, "digest": digest,
                                          "status": "uncertain_check_portal"})
                finally:
                    active.release()
            threading.Thread(target=worker, daemon=True).start()
        except BaseException:
            active.release()
            raise
        return {"issue": number, "status": "started", "digest": digest}

    return app
