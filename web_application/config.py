"""Centralized configuration for the Streamlit web application."""

import os
from pathlib import Path

from dotenv import load_dotenv


# Load the frontend's local environment variables.
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


# FastAPI configuration.
API_BASE_URL = os.getenv(
    "API_BASE_URL",
    "http://127.0.0.1:8000"
).rstrip("/")

API_TIMEOUT_SECONDS = int(
    os.getenv("API_TIMEOUT_SECONDS", "30")
)


# Application configuration.
APP_TITLE = "Car Tracking"
APP_ICON = "🚗"