"""
Rules that apply only when the API is reachable from the internet.

Locally nothing here is active. Render sets RENDER=true itself; PAHADLINK_HOSTED=1 turns the
same rules on anywhere else (and lets the tests exercise them).

  PAHADLINK_BETA_CODE      shared code testers type in once; required when hosted
  PAHADLINK_CORS_ORIGINS   comma-separated frontend origins, e.g. https://example.vercel.app
"""
import hmac
import os

from fastapi import HTTPException
from fastapi.responses import JSONResponse

MIN_CODE_LENGTH = 12
CODE_HEADER = "X-Beta-Code"


def hosted():
    return bool(os.environ.get("RENDER")) or os.environ.get("PAHADLINK_HOSTED") == "1"


def beta_code():
    return os.environ.get("PAHADLINK_BETA_CODE", "").strip()


def check_configuration():
    """Fail closed: a controlled beta must not start wide open because a setting was missed."""
    if hosted() and len(beta_code()) < MIN_CODE_LENGTH:
        raise RuntimeError(f"PAHADLINK_BETA_CODE must be set, with at least {MIN_CODE_LENGTH} characters.")


def cors_options():
    if not hosted():
        # The Vite dev port is not guaranteed (5173, 5174 ...), so any localhost port is allowed.
        return {"allow_origins": [], "allow_origin_regex": r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"}
    origins = [o.strip().rstrip("/") for o in os.environ.get("PAHADLINK_CORS_ORIGINS", "").split(",")]
    if "*" in origins:
        raise RuntimeError("PAHADLINK_CORS_ORIGINS must list exact origins, not *.")
    return {"allow_origins": [o for o in origins if o]}


async def beta_gate(request, call_next):
    """Every /api/ call needs the code. /health stays open for Render's health check."""
    code = beta_code()
    if (code and request.url.path.startswith("/api/") and request.method != "OPTIONS"
            and not hmac.compare_digest(request.headers.get(CODE_HEADER, "").encode(), code.encode())):
        return JSONResponse({"detail": "A valid beta access code is required."}, status_code=401)
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"      # old safety data must not come from a cache
    return response


def simulation_only():
    """
    Dependency for endpoints that exist to demonstrate offline and relay behaviour. They change
    or expose state shared by everybody, which is fine on one laptop and wrong for a beta.
    """
    if hosted():
        raise HTTPException(status_code=403, detail="Simulation endpoints are disabled on the hosted beta.")
