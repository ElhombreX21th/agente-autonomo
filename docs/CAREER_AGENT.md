# Career Agent — local GitHub bridge (experimental)

This increment uses the existing GitHub connection as a **private instruction queue** and the existing Playwright worker on your PC. No new paid browser service, public server or AI API is required for deterministic workflows. This is not an installed ChatGPT MCP plugin. The PC must be running and the operator must review each execution in a terminal. Check the job platform terms, and complete login, verification, CAPTCHA and MFA manually when required. Do not attempt to bypass them.

## Set up on Windows (PowerShell)

Prerequisites: Git, GitHub CLI (gh), Python 3.11+, Node.js/npm, internet access and a private repository controlled by you with Issues enabled. Never use the public agente-autonomo repository for candidate information or execution instructions.

    git clone https://github.com/ElhombreX21th/agente-autonomo.git
    cd agente-autonomo
    git switch feat/career-agent-local-bridge
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
    npm install --prefix .agent-v3/browser playwright@1.62.1
    .\.agent-v3\browser\node_modules\.bin\playwright.cmd install chromium
    $env:NODE_PATH = (Resolve-Path .agent-v3/browser/node_modules).Path
    gh auth login
    $env:CAREER_QUEUE_REPO = "YOUR-OWNER/YOUR-PRIVATE-REPOSITORY"
    $env:CAREER_ALLOWED_HOSTS = "job-boards.greenhouse.io,growdev.inhire.app,solenis.wd1.myworkdayjobs.com,lionbridge.darwinbox.com,jobs.eu.lever.co,www.linkedin.com"
    $env:AGENT_RESUME_DIR = "C:\Users\YOUR-USER\Documents\CareerResumes"
    $env:BROWSER_HEADED = "1"

Place only CVs authorized for upload in CAREERResumes. Use PDF or DOCX basenames containing ASCII letters, digits, underscores, hyphens or dots, up to 10 MB. Keep candidate values in local environment variables or enter them manually; do not commit them. The bridge only permits designated CAREER_* profile environment names, not arbitrary secrets. Never copy passwords, tokens, CV contents, or private screening answers into GitHub issues.

## Create a private instruction

Through the existing GitHub connector or GitHub website, create an open issue in the configured private repository. Title begins with [career-agent] and body is a raw JSON object (no Markdown fence). First inspect a real vacancy with a minimal workflow, for example:

    {
      "name": "Inspect Greenhouse job",
      "allowed_hosts": ["job-boards.greenhouse.io"],
      "steps": [
        {"action": "goto", "value": "https://job-boards.greenhouse.io/tenableinc/jobs/5511752008"},
        {"action": "inspect", "label": "application_fields"}
      ]
    }

Preview first, replacing 42 with the actual issue number:

    .\.venv\Scripts\python.exe -m agent_v3.career_bridge 42

Then execute locally (requires typing the full reviewed digest in an interactive terminal):

    .\.venv\Scripts\python.exe -m agent_v3.career_bridge 42 --execute --report

The report flag posts only workflow status and digest to the private issue. Full results stay in .agent-v3/career/runs. Do not share outputs containing private applicant data. Create a new reviewed issue for a later fill/submit plan, using selectors discovered in the actual form. The upload action takes the local basename, for example:

    {"action": "upload", "selector": "input[type=file]", "value": "Tenable_CV.pdf"}

A fill action may reference a local candidate field:

    {"action": "fill", "selector": "#email", "secret_env": "CAREER_EMAIL"}

Set locally only when appropriate, e.g. $env:CAREER_EMAIL = "your-email@example.com". Do not guess required fields or answer screening questions inaccurately. A final click can send the application, so review the full plan, destination and attached file. Verify the actual receipt on the site; completed workflow is not proof of application submission. The ledger reserves each issue before execution and blocks retries even if an issue is edited. If execution is ambiguous, check the portal first. Do not delete the ledger to blindly repeat a submission.

## Validation

    .\.venv\Scripts\python.exe -m unittest discover -s tests -v

The branch contains regression tests for local upload validation, allowed hosts, private queues, secret-field restrictions and duplicate issue reservations. Actual website workflows and authentication have not been validated by these unit tests. The browser starts a fresh session for each run; authenticated portals and complex multi-step flows may still need manual work. The challenge mechanism stops execution; a true resumable browser session is not implemented. Redirects and navigation to unlisted hosts can fail by design. No background polling, direct mobile control, new MCP endpoint or production deployment is claimed.
