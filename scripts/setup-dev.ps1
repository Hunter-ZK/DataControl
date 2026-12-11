[CmdletBinding()]
param([switch]$SkipAgent)

$ErrorActionPreference="Stop"
$root=(Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $root
if(-not(Get-Command npm -ErrorAction SilentlyContinue)){throw "Node.js 24+ / npm is required."}

$python=Join-Path $root ".venv\Scripts\python.exe"
if(-not(Test-Path $python)){
  $created=$false
  if(Get-Command python -ErrorAction SilentlyContinue){
    & python -c "import sys; raise SystemExit(0 if (3,13) <= sys.version_info[:2] < (3,15) else 1)" 2>$null
    if($LASTEXITCODE -eq 0){& python -m venv .venv;$created=$LASTEXITCODE -eq 0}
  }
  if(-not $created -and (Get-Command py -ErrorAction SilentlyContinue)){
    foreach($version in @("-3.13","-3.14")){
      & py $version -c "import sys; raise SystemExit(0 if (3,13) <= sys.version_info[:2] < (3,15) else 1)" 2>$null
      if($LASTEXITCODE -eq 0){& py $version -m venv .venv;if($LASTEXITCODE -eq 0){$created=$true;break}}
    }
  }
  if(-not $created){throw "DataControl requires Python 3.13 or 3.14."}
}

& $python -c "import sys; raise SystemExit(0 if (3,13) <= sys.version_info[:2] < (3,15) else 1)"
if($LASTEXITCODE -ne 0){throw "Existing .venv must use Python 3.13 or 3.14."}
& $python -m pip install -U pip
if($LASTEXITCODE -ne 0){throw "pip upgrade failed"}
& $python -m pip install -e ".[dev]"
if($LASTEXITCODE -ne 0){throw "Portal Python dependencies failed"}
& $python -m alembic upgrade head
if($LASTEXITCODE -ne 0){throw "Alembic migration failed"}
& $python scripts\initialize_demo.py
if($LASTEXITCODE -ne 0){throw "Safe synthetic initialization failed"}

foreach($frontend in @("web","admin-web")) {
  Push-Location $frontend
  try {
    & npm.cmd install --no-audit --no-fund --no-progress
    if($LASTEXITCODE -ne 0){throw "$frontend npm install failed"}
  }finally{Pop-Location}
}

New-Item -ItemType Directory -Force -Path ".local" | Out-Null
Set-Content -Path ".local\portal-setup-ready.txt" -Value "Portal + frontend ready; existing application data preserved" -Encoding UTF8
if(-not $SkipAgent){ & .\scripts\setup-agent.ps1 }
Write-Host ("Setup complete. Python: " + (& $python --version))
Write-Host "Existing data preserved; synthetic corpus initialized only if empty."
Write-Host "Run .\start.bat"
