"""Settings. Everything that may change without a code change lives here."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(__file__).resolve().parent / "data"


def load_env(path: Path = ROOT / ".env") -> None:
    """Minimal .env reader. Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.groq.com/openai/v1")
LLM_API_KEY = os.getenv("GROQ_KEY") or os.getenv("LLM_API_KEY") or ""
LLM_SMALL_MODEL = os.getenv("LLM_SMALL_MODEL", "openai/gpt-oss-20b")
LLM_MAIN_MODEL = os.getenv("LLM_MAIN_MODEL", "openai/gpt-oss-120b")
DB_PATH = os.getenv("ROAMINI_DB", str(ROOT / "roamini.db"))

# Ranking weights (design note, section 5)
WEIGHTS = {"rating": 0.30, "budget": 0.25, "tags": 0.20, "nearness": 0.20, "fresh": 0.05}
WEIGHT_RATING_WHEN_QUALITY = 0.40  # "good" / "accha"
WEIGHT_NEARNESS_WHEN_CLOSER = 0.45  # "closer to the station"

BUDGET_MAX_COST = {"low": 300, "mid": 700, "high": None}

# Agent loop limits (gate G4)
MAX_MODEL_STEPS = 4
MAX_TOOL_CALLS = 6
MAX_LOOP_TOKENS = 6000
MAX_LOOP_SECONDS = 8.0

MAX_MESSAGE_CHARS = 1000
MAX_RESULTS = 3
