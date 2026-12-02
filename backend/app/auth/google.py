"""Google OAuth (authorization-code flow). Enabled only when GOOGLE_CLIENT_ID/SECRET are set."""
from urllib.parse import urlencode

import httpx

from app.core.config import get_settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def enabled() -> bool:
    s = get_settings()
    return bool(s.google_client_id and s.google_client_secret)


def redirect_uri() -> str:
    return f"{get_settings().backend_url.rstrip('/')}/api/auth/google/callback"


def authorization_url(state: str) -> str:
    q = {
        "client_id": get_settings().google_client_id, "redirect_uri": redirect_uri(), "response_type": "code",
        "scope": "openid email profile", "state": state, "prompt": "select_account",
    }
    return f"{AUTH_URL}?{urlencode(q)}"


async def exchange_code(code: str) -> dict:
    """Returns the Google userinfo payload (email, email_verified, name)."""
    s = get_settings()
    async with httpx.AsyncClient(timeout=15) as client:
        tok = await client.post(TOKEN_URL, data={
            "code": code, "client_id": s.google_client_id, "client_secret": s.google_client_secret,
            "redirect_uri": redirect_uri(), "grant_type": "authorization_code",
        })
        tok.raise_for_status()
        info = await client.get(USERINFO_URL, headers={"Authorization": f"Bearer {tok.json()['access_token']}"})
        info.raise_for_status()
        return info.json()
