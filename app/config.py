from pathlib import Path
from urllib.request import getproxies
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)
(DATA_DIR / "exports").mkdir(exist_ok=True)
(DATA_DIR / "voice").mkdir(exist_ok=True)

DB_PATH = DATA_DIR / "workfin.db"
WEB_DIR = Path(__file__).resolve().parent / "web"

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or 0)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "").strip()
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash-lite").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8080"))
LOCAL_DEV = os.getenv("LOCAL_DEV", "0").strip() in {"1", "true", "yes"}
TZ_OFFSET = int(os.getenv("TZ_OFFSET", "4"))
TELEGRAM_PROXY = os.getenv("TELEGRAM_PROXY", "").strip() or getproxies().get("https") or getproxies().get("http") or ""
