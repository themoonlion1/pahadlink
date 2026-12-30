"""
The file Vercel starts (see pyproject.toml). Local use starts backend.main directly.

VERCEL is set here, not left to the project's settings, so the hosted rules are always on: without an
access code and a Postgres address the app refuses to start.
"""
import os

os.environ["VERCEL"] = "1"

from backend.main import app  # noqa: E402,F401
