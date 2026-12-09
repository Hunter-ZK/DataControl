from pathlib import Path
import shutil
import os
import tempfile
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"

if not ((3, 13) <= sys.version_info[:2] < (3, 15)):
    raise SystemExit(f"DataControl verification requires Python 3.13 or 3.14; found {sys.version.split()[0]}")

# The old verifier reseeded the actual application database. All validation
# child processes now use a new temporary SQLite application DB and index.
# Generated question banks still use the repository's local development path.
with tempfile.TemporaryDirectory(prefix="datacontrol-verify-") as directory:
    os.environ["DATACONTROL_ENV"] = "test"
    os.environ["DATACONTROL_DATABASE_URL"] = "sqlite:///" + (Path(directory) / "application.db").as_posix()
    os.environ["DATACONTROL_SEARCH_DB"] = str(Path(directory) / "search.db")
    python_steps = [
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        [sys.executable, "samples/generate_demo_data.py"],
        [sys.executable, "samples/enrich_p1_data.py"],
        [sys.executable, "samples/enrich_p3_reference.py"],
        [sys.executable, "samples/enrich_p2_realistic_corpus.py"],
        [sys.executable, "samples/enrich_next_p1_lineage.py"],
        [sys.executable, "samples/enrich_next_p2_semantics.py"],
        [sys.executable, "samples/rebuild_search_index.py"],
        [sys.executable, "samples/generate_p2_question_bank.py"],
        [sys.executable, "samples/generate_p3_question_bank.py"],
        [sys.executable, "samples/validate_p2_corpus_quality.py"],
        [sys.executable, "-m", "ruff", "check", "."],
        [sys.executable, "-m", "pytest", "-q"],
        [sys.executable, "scripts/search_benchmark.py"],
        [sys.executable, "scripts/evaluate_metadata_retrieval.py"],
        [sys.executable, "scripts/evaluate_business_rules.py"],
    ]

    for command in python_steps:
        print(">", " ".join(map(str, command)))
        subprocess.run(command, cwd=ROOT, check=True)

    try:
        __import__("agent3")
        __import__("dataagent_gateway")
    except ImportError as exc:
        raise SystemExit(
            "Embedded Agent package is not installed in .venv. Run scripts/setup-agent.sh or setup-agent.ps1 first."
        ) from exc

    agent_steps = [
        [sys.executable, "agent/scripts/check_architecture.py"],
        [sys.executable, "-m", "pytest", "-q", "agent/tests"],
        [sys.executable, "agent/scripts/evaluate_p1_sql.py"],
        [sys.executable, "agent/scripts/evaluate_p2_sql.py"],
    ]
    for command in agent_steps:
        print(">", " ".join(command))
        subprocess.run(command, cwd=ROOT, check=True)

    npm = shutil.which("npm")
    if npm is None:
        raise SystemExit("npm is required for verification")

    frontend_steps = [
        [npm, "run", "type-check"],
        [npm, "run", "test"],
        [npm, "run", "build"],
    ]
    for command in frontend_steps:
        print(">", " ".join(command))
        subprocess.run(command, cwd=WEB, check=True)

    guard = ROOT / "agent" / "guard-plugin"
    subprocess.run([npm, "run", "build"], cwd=guard, check=True)
    subprocess.run([npm, "test"], cwd=guard, check=True)

    subprocess.run([sys.executable, "scripts/knowledge_snapshot.py", "--source",
                    str(Path(directory) / "application.db"), "--output",
                    str(Path(directory) / "knowledge.json")], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "scripts/backup_knowledge.py", "--source",
                    str(Path(directory) / "application.db"), "--output",
                    str(Path(directory) / "backup.db"), "--verify-rebuild"], cwd=ROOT, check=True)

    print("\nP3 MONOREPO VERIFICATION PASSED (shared Python runtime + Portal + Agent + frontend)")
