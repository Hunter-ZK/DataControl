$ErrorActionPreference = "Stop"
.\.venv\Scripts\python.exe scripts\verify.py
if($LASTEXITCODE -ne 0){throw "Verification failed (exit $LASTEXITCODE). See the first failing step above."}
