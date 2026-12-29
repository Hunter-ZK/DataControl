"""Run the Portal suite on fresh synthetic data, without using the developer DB."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory(prefix="dc-portal-tests-") as directory:
        env = dict(os.environ, DATACONTROL_ENV="test", DATACONTROL_STATE_DIR=directory,
                   DATACONTROL_DATABASE_URL="sqlite:///" + Path(directory, "portal.db").as_posix(),
                   DATACONTROL_SEARCH_DB=str(Path(directory, "search.db")))
        for key in ("DATACONTROL_TEST_POSTGRES_URL", "DATACONTROL_SCOPED_PILOT",
                    "DATACONTROL_STAGING_PORTAL", "DATACONTROL_DESKTOP_FIXTURE"):
            env.pop(key, None)
        for args in (["-m", "alembic", "upgrade", "head"], ["scripts/initialize_demo.py"],
                     ["-m", "pytest", "-q", "backend/tests", *sys.argv[1:]]):
            code = subprocess.call([sys.executable, *args], cwd=ROOT, env=env)
            if code:
                return code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
