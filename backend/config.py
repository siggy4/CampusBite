# backend/config.py
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_PATH = BASE_DIR / "campusbite.db"


class Config:
    """Central configuration. All secrets come from environment / .env file."""

    # Flask core
    SECRET_KEY: str = os.getenv("SECRET_KEY", "change-me-in-production")
    DEBUG: bool = os.getenv("FLASK_DEBUG", "false").lower() == "true"

    # Database
    DATABASE: str = str(DATABASE_PATH)

    # Server binding — 0.0.0.0 allows Wi-Fi testing across LAN devices
    HOST: str = "0.0.0.0"
    PORT: int = int(os.getenv("PORT", 5000))

    # Polling & slots
    SLOT_POLL_INTERVAL_MS: int = 4000   # client-side 4 s short-poll
    SLOT_CAPACITY_DEFAULT: int = 10

    # Fee schedule (KES)
    DELIVERY_FEE_INTERNAL: int = 50     # Gazebos, Courtyards (Non-Reading Hubs)
    DELIVERY_FEE_HOSTEL: int = 100      # Hostels (Non-Reading Hubs, premium)

    # Handover
    HANDOVER_CODE_LENGTH: int = 4
