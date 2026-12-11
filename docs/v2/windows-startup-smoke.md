# Windows startup and login smoke acceptance (synthetic development only)

This is the first gate, before starting the model or running the full acceptance
checklist. Do not use a real or organization-pilot database in these commands.
Close previous Vite and Worker terminals with Ctrl+C. start.bat stop handles
recognized backend/Gateway/MCP listeners, not all Vite processes.

Open PowerShell at the repository root:

~~~powershell
.\start.bat stop
git status
git fetch origin
git switch feature/p1.3-business-rule-governance
git pull --ff-only
$env:DATACONTROL_ENV = "development"
$env:DATACONTROL_ALLOW_EXTERNAL_TEST = "0"
Remove-Item Env:DATACONTROL_SCOPED_PILOT -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe -c "from backend.app.core.config import DATABASE_URL; print(DATABASE_URL)"
~~~

Confirm this is the intended local synthetic application SQLite DB, normally
.local/datacontrol.db. Do not print a remote DSN or share credentials.
Back up the stopped database before migration. If .venv or dependencies are
missing, use the existing setup-dev.ps1 -SkipAgent (initializes synthetic data only
when empty). Otherwise:

~~~powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
npm.cmd --prefix web install
npm.cmd --prefix admin-web install
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe scripts/manage_accounts.py list
~~~

The current initializer does not create fixed-password default accounts.
Legacy databases can retain existing users. Create missing dedicated acceptance
accounts interactively, with a private 15–128-character password each:

~~~powershell
.\.venv\Scripts\python.exe scripts/manage_accounts.py create --username accept_user --role USER
.\.venv\Scripts\python.exe scripts/manage_accounts.py create --username accept_admin --role ADMIN
~~~

If the exact acceptance account exists, reuse it; reset-password may be used
only for your own dedicated local test account, with services stopped. Do not
reset unrelated users. Password entry is not echoed.

Terminal A (leave running):

~~~powershell
.\start.bat -SkipAgent
~~~

Terminal B (leave running):

~~~powershell
npm.cmd --prefix admin-web run dev
~~~

Terminal C:

~~~powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Test-NetConnection 127.0.0.1 -Port 5173
Test-NetConnection 127.0.0.1 -Port 5174
~~~

Expected: backend health responds, both ports are listening, Vite prints the
exact URL. Visit http://127.0.0.1:5173/login with accept_user, and
http://127.0.0.1:5174 with accept_admin. Verify the user can search synthetic
assets, admin can open its workbench, and accept_user cannot log in to Admin.
Agent is intentionally not started in this smoke gate.

If a port is occupied, close the owning project's terminal, not an arbitrary
process. Inspect terminal output and .local/backend.err.log; do not delete the
database or bypass the security policy. Only after the smoke gate, stop A/B,
start local llama.cpp, and use the normal start.bat plus Admin Vite. A full
launcher failure before Vite does not imply a frontend defect.

The separate organization pilot uses pilot_admin with its interactively chosen
password and its own database, not these acceptance accounts. See
docs/v2/L1-organization-pilot.md.
