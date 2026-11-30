"""Configuration settings for Brightleaf Retail Operations Platform."""

import os
from pathlib import Path

# Base directories
BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env file automatically if present
env_file = BASE_DIR / ".env"
if env_file.exists():
    with open(env_file, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                k = k.strip()
                v = v.strip().strip("'\"")
                if k not in os.environ:
                    os.environ[k] = v

DATA_PACKAGE_DIR = BASE_DIR / "Requirements" / "data_package"
DATA_DIR = BASE_DIR / "data"

# Database path
DB_PATH = Path(os.getenv("DATABASE_PATH", str(DATA_DIR / "retail_ops.db")))

# Hub Exchange paths
# In live simulator mode, outbox & inbox point to data/outbox and data/inbox
# In direct mode, can point to Requirements/data_package
OUTBOX_PATH = Path(os.getenv("HUB_OUTBOX_PATH", str(DATA_PACKAGE_DIR / "outbox")))
INBOX_PATH = Path(os.getenv("HUB_INBOX_PATH", str(DATA_PACKAGE_DIR / "inbox")))
QUARANTINE_PATH = Path(os.getenv("QUARANTINE_PATH", str(DATA_DIR / "quarantine")))

# Master files
STORES_CSV = DATA_PACKAGE_DIR / "master" / "stores.csv"
DEVICES_CSV = DATA_PACKAGE_DIR / "master" / "devices.csv"
STAFF_CSV = DATA_PACKAGE_DIR / "master" / "staff.csv"
BUSINESS_ACCOUNTS_CSV = DATA_PACKAGE_DIR / "business_accounts.csv"
INVOICES_DIR = DATA_PACKAGE_DIR / "invoices"

# AI Configuration
HUGGINGFACE_API_KEY = os.getenv("HUGGINGFACE_API_KEY", os.getenv("HF_TOKEN", ""))
HF_CHAT_MODEL = os.getenv("HF_CHAT_MODEL", "Qwen/Qwen2.5-7B-Instruct")
HF_VISION_MODEL = os.getenv("HF_VISION_MODEL", "Qwen/Qwen2-VL-7B-Instruct")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
AI_MODEL_NAME = os.getenv("AI_MODEL_NAME", "Qwen/Qwen2.5-7B-Instruct")

# Ensure required directories exist
for directory in [DATA_DIR, QUARANTINE_PATH, DATA_DIR / "outbox", DATA_DIR / "inbox", DATA_DIR / "inbox" / "processed"]:
    directory.mkdir(parents=True, exist_ok=True)
