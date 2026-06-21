import os
import json
from urllib.request import urlopen
from jose import jwt, JWTError
from fastapi import Request, HTTPException, Security, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from supabase_client import supabase, supabase_admin
import logging

logger = logging.getLogger(__name__)

security = HTTPBearer(auto_error=False)

SUPABASE_URL = os.getenv("SUPABASE_URL")
JWKS_URL = f"{SUPABASE_URL}/auth/v1/.well-known/jwks.json" if SUPABASE_URL else None

_jwks = None

def get_jwks():
    global _jwks
    if (_jwks is None or _jwks == {}) and JWKS_URL:
        try:
            with urlopen(JWKS_URL) as response:
                data = json.loads(response.read())
                if data.get("keys"):
                    _jwks = data
        except Exception as e:
            logger.warning(f"Could not fetch JWKS from {JWKS_URL}: {e}")
            _jwks = {}
    return _jwks

async def get_current_user(credentials: HTTPAuthorizationCredentials = Security(security), request: Request = None):
    # Check if auth token is in cookie (for frontend) or bearer (for API/Extension)
    token = None
    if credentials:
        token = credentials.credentials
    elif request and "supabase_token" in request.cookies:
        token = request.cookies.get("supabase_token")
        
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    # Fast asymmetric verification if JWKS is available
    jwks = get_jwks()
    if jwks and jwks.get("keys"):
        try:
            # We skip audience validation because Supabase uses "authenticated" as audience usually
            unverified_header = jwt.get_unverified_header(token)
            rsa_key = {}
            for key in jwks["keys"]:
                if key["kid"] == unverified_header.get("kid"):
                    rsa_key = key
                    break
            if rsa_key:
                payload = jwt.decode(
                    token,
                    rsa_key,
                    algorithms=["RS256"],
                    options={"verify_aud": False}
                )
                user_id = payload.get("sub")
            else:
                raise Exception("Public key not found in JWKS")
        except Exception as e:
            logger.warning(f"JWKS verification failed, falling back to Supabase API: {e}")
            user_id = None
    else:
        user_id = None

    # Fallback/Authoritative check: Use the Supabase client to get the user
    # This also guarantees the token hasn't been revoked
    if not user_id:
        try:
            # We instantiate a temporary client with the user's JWT to verify it
            res = supabase.auth.get_user(token)
            if res and res.user:
                user_id = res.user.id
            else:
                raise HTTPException(status_code=401, detail="Invalid token")
        except Exception as e:
            raise HTTPException(status_code=401, detail=f"Invalid or expired token: {str(e)}")

    # Fetch profile to check is_active and role
    profile_res = supabase_admin.table('profiles').select('*').eq('id', user_id).single().execute()
    if not profile_res.data:
        raise HTTPException(status_code=403, detail="Profile not found")
        
    profile = profile_res.data
    
    # Compute is_active
    from datetime import datetime, timezone
    
    manually_disabled = profile.get("manually_disabled", False)
    sub_expires = profile.get("subscription_expires_at")
    
    is_active = not manually_disabled
    if sub_expires:
        # Supabase returns ISO format strings, e.g., '2026-06-20T23:19:35+00:00'
        expires_dt = datetime.fromisoformat(sub_expires.replace('Z', '+00:00'))
        if expires_dt < datetime.now(timezone.utc):
            is_active = False
            
    profile["is_active"] = is_active
    profile["id"] = user_id
    
    return profile

async def get_active_user(user: dict = Depends(get_current_user)):
    if not user.get("is_active"):
        raise HTTPException(status_code=403, detail="Your account is currently inactive. Please contact your administrator.")
    return user

async def get_admin_user(user: dict = Depends(get_active_user)):
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return user
