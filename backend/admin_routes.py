import logging
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
import auth_deps

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin/users", tags=["admin"])

class CreateUserRequest(BaseModel):
    email: str
    password: str
    role: str = "user"
    daily_tailor_limit: int = 5
    monthly_tailor_limit: int = 50
    subscription_expires_at: Optional[str] = None

class UpdateUserRequest(BaseModel):
    daily_tailor_limit: Optional[int] = None
    monthly_tailor_limit: Optional[int] = None
    subscription_expires_at: Optional[str] = None
    manually_disabled: Optional[bool] = None
    role: Optional[str] = None
    interview_prep_enabled: Optional[bool] = None
    daily_interview_limit: Optional[int] = None

@router.get("")
def list_users(admin_user: dict = Depends(auth_deps.get_admin_user)):
    try:
        res = auth_deps.supabase_admin.table('profiles').select('*').order('created_at', desc=True).execute()
        return {"status": "success", "users": res.data}
    except Exception as e:
        logger.exception("Error in /api/admin/users [GET]:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@router.post("")
def create_user(req: CreateUserRequest, admin_user: dict = Depends(auth_deps.get_admin_user)):
    try:
        # Create user in Auth
        auth_res = auth_deps.supabase_admin.auth.admin.create_user({
            "email": req.email,
            "password": req.password,
            "email_confirm": True
        })
        
        new_user_id = auth_res.user.id
        
        # Manually create profile in case triggers fail or to set explicit limits
        profile_data = {
            "id": new_user_id,
            "email": req.email,
            "role": req.role,
            "daily_tailor_limit": req.daily_tailor_limit,
            "monthly_tailor_limit": req.monthly_tailor_limit,
            "subscription_expires_at": req.subscription_expires_at,
            "created_by_admin": admin_user["id"]
        }
        
        try:
            # We use upsert in case the database trigger already created it
            auth_deps.supabase_admin.table('profiles').upsert(profile_data).execute()
        except Exception as profile_e:
            logger.warning(f"Failed to upsert profile, might exist. Error: {profile_e}")

        # Log audit action
        auth_deps.supabase_admin.table('admin_audit_log').insert({
            "admin_user_id": admin_user["id"],
            "action": "create_user",
            "target_user_id": new_user_id,
            "details": {"email": req.email, "role": req.role}
        }).execute()
        
        return {"status": "success", "message": "User created successfully", "user_id": new_user_id}
    except Exception as e:
        logger.exception("Error in /api/admin/users [POST]:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@router.get("/{user_id}")
def get_user_detail(user_id: str, admin_user: dict = Depends(auth_deps.get_admin_user)):
    try:
        res = auth_deps.supabase_admin.table('profiles').select('*').eq('id', user_id).single().execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="User not found")
            
        # Get usage stats
        jobs_res = auth_deps.supabase_admin.table('jobs').select('id', count='exact').eq('user_id', user_id).execute()
        runs_res = auth_deps.supabase_admin.table('tailoring_runs').select('id', count='exact').eq('user_id', user_id).execute()
        
        profile = res.data
        profile["jobs_count"] = jobs_res.count if hasattr(jobs_res, 'count') else 0
        profile["runs_count"] = runs_res.count if hasattr(runs_res, 'count') else 0
        
        return {"status": "success", "user": profile}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Error in /api/admin/users/{user_id} [GET]:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@router.patch("/{user_id}")
def update_user(user_id: str, req: UpdateUserRequest, admin_user: dict = Depends(auth_deps.get_admin_user)):
    try:
        updates = {k: v for k, v in req.dict().items() if v is not None}
        if not updates:
            return {"status": "success", "message": "No updates provided"}
            
        auth_deps.supabase_admin.table('profiles').update(updates).eq('id', user_id).execute()
        
        # Log audit action
        auth_deps.supabase_admin.table('admin_audit_log').insert({
            "admin_user_id": admin_user["id"],
            "action": "update_user",
            "target_user_id": user_id,
            "details": updates
        }).execute()
        
        return {"status": "success", "message": "User updated successfully"}
    except Exception as e:
        logger.exception(f"Error in /api/admin/users/{user_id} [PATCH]:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

class ForcePasswordResetRequest(BaseModel):
    new_password: str

@router.post("/{user_id}/password")
def admin_force_reset_password(user_id: str, req: ForcePasswordResetRequest, admin_user: dict = Depends(auth_deps.get_admin_user)):
    try:
        auth_deps.supabase_admin.auth.admin.update_user_by_id(user_id, {"password": req.new_password})
        
        # Log audit action
        auth_deps.supabase_admin.table('admin_audit_log').insert({
            "admin_user_id": admin_user["id"],
            "action": "force_reset_password",
            "target_user_id": user_id,
            "details": {}
        }).execute()
        
        return {"status": "success", "message": "User password force-reset successfully"}
    except Exception as e:
        logger.exception(f"Error in /api/admin/users/{user_id}/password [POST]:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")
