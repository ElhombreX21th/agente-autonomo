param(
    [string]$QueueRepo = $env:CAREER_QUEUE_REPO,
    [string]$ResumeDir = "$HOME\Documents\CareerResumes",
    [switch]$Remote,
    [switch]$SkipMcp
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
function Run-Checked { param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed: $LASTEXITCODE" }
}
foreach ($cmd in @("python","npm","gh")) {
    if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { throw "Install $cmd first." }
}
if (-not $QueueRepo) { $QueueRepo = Read-Host "Private GitHub queue (owner/repository)" }
$env:CAREER_QUEUE_REPO = $QueueRepo
& gh auth status
if ($LASTEXITCODE -ne 0) { Run-Checked gh @("auth","login") }
$visibility = & gh repo view $QueueRepo --json visibility --jq ".visibility"
if ($LASTEXITCODE -ne 0 -or $visibility -ne "PRIVATE") { throw "A private accessible repository is required." }
if (-not (Test-Path ".venv\Scripts\python.exe")) { Run-Checked python @("-m","venv",".venv") }
$py = (Resolve-Path ".venv\Scripts\python.exe").Path
Run-Checked $py @("-m","pip","install","-r","requirements-lock.txt")
if (-not $SkipMcp) { Run-Checked $py @("-m","pip","install","-r","requirements-mcp.txt") }
Run-Checked $py @("-m","pip","check")
if (-not (Test-Path ".agent-v3\browser\node_modules\.bin\playwright.cmd")) {
    Run-Checked npm @("install","--prefix",".agent-v3/browser","playwright@1.62.1")
}
Run-Checked (Resolve-Path ".agent-v3\browser\node_modules\.bin\playwright.cmd").Path @("install","chromium")
$env:NODE_PATH = (Resolve-Path ".agent-v3\browser\node_modules").Path
if (-not $env:CAREER_ALLOWED_HOSTS) {
    $env:CAREER_ALLOWED_HOSTS = "job-boards.greenhouse.io,growdev.inhire.app,solenis.wd1.myworkdayjobs.com,lionbridge.darwinbox.com,jobs.eu.lever.co,www.linkedin.com"
}
New-Item -ItemType Directory -Path $ResumeDir -Force | Out-Null
$env:AGENT_RESUME_DIR = (Resolve-Path $ResumeDir).Path
$env:BROWSER_HEADED = "0"
if (-not $env:CAREER_MOBILE_TOKEN) { $env:CAREER_MOBILE_TOKEN = & $py -c "import secrets; print(secrets.token_urlsafe(32))" }
if (-not $env:CAREER_MCP_TOKEN) { $env:CAREER_MCP_TOKEN = & $py -c "import secrets; print(secrets.token_urlsafe(32))" }
if ($Remote) {
    if (-not (Get-Command tailscale -ErrorAction SilentlyContinue)) { throw "Install Tailscale and sign in on PC and iPhone first." }
    $ts = & tailscale status --json | ConvertFrom-Json
    if ($ts.BackendState -ne "Running" -or -not $ts.Self.DNSName) { throw "Sign in to Tailscale first." }
    $env:CAREER_MOBILE_HOST = $ts.Self.DNSName.TrimEnd(".")
    Write-Host "Private HTTPS proxy: check existing Tailscale Serve settings before proceeding."
    if ((Read-Host "Configure private Serve on HTTPS port 443 (and 8443 for MCP)? Type SIM") -ne "SIM") { throw "Remote proxy not authorized." }
    Run-Checked tailscale @("serve","--bg","8790")
    if (-not $SkipMcp) { Run-Checked tailscale @("serve","--bg","--https=8443","8791") }
    Write-Host ("iPhone: https://" + $env:CAREER_MOBILE_HOST)
    if (-not $SkipMcp) { Write-Host ("Private MCP URL: https://" + $env:CAREER_MOBILE_HOST + ":8443/mcp") }
} else {
    $env:CAREER_MOBILE_HOST = ""
    Write-Host "Local dashboard: http://127.0.0.1:8790"
    if (-not $SkipMcp) { Write-Host "Local MCP: http://127.0.0.1:8791/mcp" }
}
Write-Host ("Dashboard key (keep private): " + $env:CAREER_MOBILE_TOKEN)
if (-not $SkipMcp) { Write-Host ("MCP bearer key (keep private): " + $env:CAREER_MCP_TOKEN) }
Write-Host "CV directory: $env:AGENT_RESUME_DIR"
$mcpProcess = $null
try {
    if (-not $SkipMcp) {
        $mcpProcess = Start-Process -FilePath $py -ArgumentList @("-m","agent_v3.career_mcp","--http") -NoNewWindow -PassThru
    }
    Run-Checked $py @("-m","uvicorn","agent_v3.career_mobile:create_app","--factory","--host","127.0.0.1","--port","8790","--no-access-log")
} finally {
    if ($mcpProcess -and -not $mcpProcess.HasExited) { Stop-Process -Id $mcpProcess.Id }
    Write-Host "Executor stopped. Private Serve proxies may still be configured; review tailscale serve status."
}
