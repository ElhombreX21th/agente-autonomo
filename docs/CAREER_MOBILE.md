# Career Agent Mobile + MCP (experimental)

The executor runs on your own PC, while an iPhone can review the existing private GitHub queue, upload CVs, approve exact workflows and read local results in Safari. No paid browser service or LLM API is needed for deterministic execution. The PC must remain on, online and running the executor. Do not expose these services publicly.

## First setup (Windows)

Install Python 3.11+, Git, GitHub CLI, Node.js/npm and Tailscale on the PC; install Tailscale on the iPhone and sign in to the same private personal tailnet. Use the free personal plan if eligible; no paid plan is needed. Review your tailnet device permissions.

From your existing clone, in PowerShell:

    git fetch origin
    git switch feat/career-agent-local-bridge
    git pull --ff-only
    .\scripts\start_career_mobile.ps1 -QueueRepo "OWNER/PRIVATE-QUEUE" -Remote

If the repository is not cloned, first run git clone and cd agente-autonomo. The launcher installs Python/Node dependencies, Chromium, checks private queue access, configures local CV storage and starts two loopback services. It asks before configuring Tailscale Serve. Review existing proxy settings, choose private Serve, never Funnel. If PowerShell blocks scripts, review the script before allowing it under your own policy; do not globally disable execution-policy checks.

The console prints the actual private HTTPS dashboard URL and two independent random keys. Do not put keys in GitHub, chat, screenshots or issue bodies. Open the dashboard URL on iPhone Safari with Tailscale connected, enter the dashboard key and optionally use Add to Home Screen. Keys are held only in browser memory, not persisted there. Copy or upload authorized PDF/DOCX resumes into the private local directory. You can now add job URLs and review pending plans. The initial queue contains inspection tasks, not application submissions. Inspect first, create a separate reviewed fill/upload/submit workflow based on observed fields, and verify the employer receipt.

Without -Remote, both services remain available only on localhost. The -SkipMcp flag skips the optional MCP service. Closing the executor stops it. Tailscale proxy settings may persist; use tailscale serve status and disable only the proxies you configured when no longer needed.

## MCP

The included SDK server exposes career_list_jobs, career_queue_inspection and career_status; it can queue inspection but cannot approve or execute browser writes. The mobile panel is the separate approval boundary.

- Local stdio: run python -m agent_v3.career_mcp with the same local queue/host/output environment.
- Private Streamable HTTP: the launcher prints https://YOUR-DEVICE.ts.net:8443/mcp. Use a compatible MCP client on the same tailnet and pass Authorization: Bearer plus the separate MCP key. The endpoint is not public and does not implement OAuth discovery. Test with a compatible client before relying on it.
- ChatGPT can still use the existing GitHub integration to create private queue tasks. Direct installation of a custom MCP connector in ChatGPT depends on account/workspace availability and remote reachability; do not assume a private Tailscale URL is reachable by OpenAI. Do not use a public tunnel to bypass account or security restrictions.

## Validation and limits

Run python -m unittest discover -s tests -v in the virtual environment. New tests cover authentication, origin checks, changed plans and repeated approval. The launcher, Tailscale connection and live MCP handshake require validation on a real configured PC. No CAPTCHA or MFA bypass. A fresh Chromium context starts each workflow; authenticated ATS portals may require a visible manual session. Do not treat workflow completed as an accepted application; verify the receipt. No guaranteed always-on cloud execution, public deployment, automatic retry or paid browser provider. This branch is under review.
