"""
Rules that apply only when the API is reachable from the internet.

Locally nothing here is active. Render sets RENDER=true itself, and vercel_app.py (the file Vercel
starts) sets VERCEL=1, so neither depends on somebody remembering a setting. PAHADLINK_HOSTED=1
turns the same rules on anywhere else, to rehearse them.

  PAHADLINK_BETA_CODE      shared code testers type in once; required when hosted
  PAHADLINK_CORS_ORIGINS   comma-separated frontend origins, e.g. https://example.vercel.app
"""
import hmac
import logging
import os
import re

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError as PoolTimeout

logger = logging.getLogger("pahadlink")

MIN_CODE_LENGTH = 12
CODE_HEADER = "X-Beta-Code"
DATABASE_DOWN = (OperationalError, InterfaceError, PoolTimeout)      # unreachable, not a bad value
# An exact origin. localhost over http is allowed so the hosted rules can be rehearsed.
_ORIGIN = re.compile(r"https://[a-z0-9.-]+(:\d+)?|http://(localhost|127\.0\.0\.1)(:\d+)?")


def on_platform(env=os.environ):
    """Running on Render or Vercel, where local files are temporary."""
    return bool(env.get("RENDER") or env.get("VERCEL"))


def hosted(env=os.environ):
    return on_platform(env) or env.get("PAHADLINK_HOSTED") == "1"


def beta_code():
    return os.environ.get("PAHADLINK_BETA_CODE", "").strip()


def check_configuration():
    """Fail closed: a controlled beta must not start wide open because a setting was missed."""
    if not hosted():
        return
    if len(beta_code()) < MIN_CODE_LENGTH:
        raise RuntimeError(f"PAHADLINK_BETA_CODE must be set, with at least {MIN_CODE_LENGTH} characters.")
    if os.environ.get("PAHADLINK_DATA_MODE", "pilot").strip().lower() != "pilot":
        raise RuntimeError("PAHADLINK_DATA_MODE must be 'pilot' on a hosted server: demo data is invented.")


def cors_options():
    if not hosted():
        # The Vite dev port is not guaranteed (5173, 5174 ...), so any localhost port is allowed.
        return {"allow_origins": [], "allow_origin_regex": r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"}
    # Browsers send the host in lower case, and the comparison is exact.
    origins = [o.strip().rstrip("/").lower() for o in os.environ.get("PAHADLINK_CORS_ORIGINS", "").split(",")]
    origins = [o for o in origins if o]
    if wrong := [str(n) for n, o in enumerate(origins, 1) if not _ORIGIN.fullmatch(o)]:
        # Not quoted: the likeliest wrong value is the access code pasted into the wrong box.
        raise RuntimeError("PAHADLINK_CORS_ORIGINS must list exact https origins, with no * and no path. "
                           f"Not accepted: entry {', '.join(wrong)}.")
    if not origins:
        logger.warning("PAHADLINK_CORS_ORIGINS is empty, so no website can use this API yet.")
    return {"allow_origins": origins}


async def beta_gate(request, call_next):
    """Every /api/ call needs the code. /health stays open for health checks and touches no data."""
    code = beta_code()
    if (code and request.url.path.startswith("/api/") and request.method != "OPTIONS"
            and not hmac.compare_digest(request.headers.get(CODE_HEADER, "").encode(), code.encode())):
        return JSONResponse({"detail": "A valid beta access code is required."}, status_code=401)
    try:
        response = await call_next(request)
    except Exception as exc:
        # Answered here, inside the CORS layer. Left to the framework, the reply would have no CORS
        # headers and the browser would report every server fault as "not reachable".
        down = isinstance(exc, DATABASE_DOWN)
        if down:        # the driver's text names the server and the database user, so only the kind is logged
            logger.error("database unavailable: %s %s (%s)", request.method, request.url.path, type(exc).__name__)
        else:
            logger.exception("request failed: %s %s", request.method, request.url.path)
        response = JSONResponse({"detail": "The database isn't available right now. Try again shortly." if down
                                 else "Something went wrong on the server."}, status_code=503 if down else 500)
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
