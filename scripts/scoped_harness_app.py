"""Optional development-only ASGI entry point for approved, artificial test inputs."""
import os
from pathlib import Path

from sqlalchemy.engine import make_url

from backend.app.core.config import DATABASE_URL

target = make_url(DATABASE_URL)
if (os.getenv("DATACONTROL_ENV") != "development"
        or os.getenv("DATACONTROL_SCOPED_PILOT") != "1"
        or os.getenv("DATACONTROL_SCOPED_GUIDANCE") != "1"
        or os.getenv("DATACONTROL_OFFICIAL_DEEPSEEK_DEV") != "1"
        or os.getenv("DATACONTROL_ALLOW_EXTERNAL_TEST") != "1"
        or not os.getenv("DEEPSEEK_API_KEY")
        or target.drivername != "sqlite" or not target.database
        or Path(target.database).resolve().name != "synthetic.db"):
    raise RuntimeError("Use only the synthetic development fixture with explicit external test permission")

from dataagent_gateway.scoped import run
from backend.app.main import app

app.state.guidance_bridge = run
