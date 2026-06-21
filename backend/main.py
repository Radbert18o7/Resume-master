import logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("backend.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

from fastapi import FastAPI, HTTPException, Request, Depends, File, UploadFile, Response, BackgroundTasks
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
import os
import hashlib
import asyncio
from urllib.parse import urlparse

# Global state for Capture by URL
CAPTURE_TASKS = {}
capture_semaphore = None
from dotenv import load_dotenv
import json
import requests
import admin_routes

from models import Job
import supabase_store
from cv_parser import extract_text, parse_master_profile, save_profile, load_profile, load_all_profiles
from llm_client import chat_with_retry
import tempfile
import shutil
import tailoring_pipeline

def fire_webhook(event: str, data: dict):
    settings_path = "data/settings.json"
    if os.path.exists(settings_path):
        try:
            with open(settings_path, "r") as f:
                settings = json.load(f)
            url = settings.get("webhook_url")
            if url:
                payload = {"event": event, "data": data}
                requests.post(url, json=payload, timeout=5)
        except:
            pass

load_dotenv()

app = FastAPI(title="Resume Master")
app.include_router(admin_routes.router)

# CORS setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins (e.g., chrome-extension://*)
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from fastapi.responses import JSONResponse
import traceback
import auth_deps
from supabase_client import supabase

class HTMLAuthException(Exception):
    pass

@app.exception_handler(HTMLAuthException)
async def html_auth_exception_handler(request: Request, exc: HTMLAuthException):
    return RedirectResponse(url="/login")

@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Global exception: {exc}")
    import traceback
    logger.error("GLOBAL EXCEPTION:\n" + traceback.format_exc())
    return JSONResponse(status_code=500, content={"detail": "An internal server error occurred. Please contact support."})

# Setup directories if they don't exist
os.makedirs("data", exist_ok=True)
os.makedirs("outputs", exist_ok=True)
os.makedirs("logs", exist_ok=True)
os.makedirs("static", exist_ok=True)
os.makedirs("templates", exist_ok=True)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

async def html_require_user(request: Request):
    try:
        user = await auth_deps.get_active_user(user=await auth_deps.get_current_user(credentials=None, request=request))
        request.state.user = user
        return user
    except Exception as e:
        raise HTMLAuthException()

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request=request, name="login.html", context={"request": request})

class LoginRequest(BaseModel):
    email: str
    password: str

@app.post("/api/auth/login")
def login(payload: LoginRequest, response: Response):
    try:
        res = supabase.auth.sign_in_with_password({"email": payload.email, "password": payload.password})
        if not res.user:
            raise Exception("Invalid credentials")
        
        # Set cookie for HTML routes
        response.set_cookie(
            key="supabase_token",
            value=res.session.access_token,
            httponly=True,
            samesite="lax",
            max_age=res.session.expires_in
        )
        # Determine redirect based on role
        # We need to fetch the profile to check the role
        user_profile = auth_deps.supabase_admin.table('profiles').select('role').eq('id', res.user.id).execute()
        redirect_url = "/"
        if user_profile.data and len(user_profile.data) > 0 and user_profile.data[0].get("role") == "admin":
            redirect_url = "/admin"
            
        return {"access_token": res.session.access_token, "redirect": redirect_url}
    except Exception as e:
        raise HTTPException(status_code=401, detail=str(e))

@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie("supabase_token")
    return {"message": "Logged out successfully"}

class UpdatePasswordRequest(BaseModel):
    current_password: str
    new_password: str
    confirm_password: str

@app.patch("/api/auth/password")
def update_self_password(payload: UpdatePasswordRequest, user: dict = Depends(auth_deps.get_active_user)):
    try:
        if payload.new_password != payload.confirm_password:
            raise HTTPException(status_code=400, detail="New passwords do not match")
            
        # Verify current password by attempting a login
        try:
            auth_deps.supabase_client.auth.sign_in_with_password({
                "email": user.get("email"),
                "password": payload.current_password
            })
        except Exception:
            raise HTTPException(status_code=400, detail="Incorrect current password")
            
        # Since the user is fully authenticated via Depends, we securely know their user["id"].
        # We can use the admin client to safely perform the password update without relying on concurrent JWT state.
        auth_deps.supabase_admin.auth.admin.update_user_by_id(user["id"], {"password": payload.new_password})
        
        return {"message": "Password updated successfully"}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error in /api/auth/password:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.get("/api/profile/me")
def get_my_profile_stats(user: dict = Depends(auth_deps.get_active_user)):
    try:
        # Fetch profile
        res = auth_deps.supabase_admin.table('profiles').select('*').eq('id', user["id"]).single().execute()
        profile = res.data
        if not profile:
            raise HTTPException(status_code=404, detail="Profile not found")

        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()

        # Count daily tailoring runs
        daily_res = auth_deps.supabase_admin.table('tailoring_runs').select('id', count='exact').eq('user_id', user["id"]).gte('created_at', start_of_day).execute()
        profile['used_daily_tailor'] = daily_res.count if hasattr(daily_res, 'count') else 0

        # Count monthly tailoring runs
        monthly_res = auth_deps.supabase_admin.table('tailoring_runs').select('id', count='exact').eq('user_id', user["id"]).gte('created_at', start_of_month).execute()
        profile['used_monthly_tailor'] = monthly_res.count if hasattr(monthly_res, 'count') else 0
        
        # Count daily interview preps (where interview_prep_storage_path is not null)
        ip_res = auth_deps.supabase_admin.table('tailoring_runs').select('id', count='exact').eq('user_id', user["id"]).not_.is_('interview_prep_storage_path', 'null').gte('created_at', start_of_day).execute()
        profile['used_daily_interview'] = ip_res.count if hasattr(ip_res, 'count') else 0

        return {"status": "success", "profile": profile}
    except Exception as e:
        logger.exception("Error in /api/profile/me:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.get("/api/health")
def health_check():
    # Check NVIDIA API Keys
    mistral_key = os.environ.get("NV_MISTRAL_KEY")
    qwen_key = os.environ.get("NV_QWEN_KEY")
    nvidia_status = "ok" if (mistral_key and qwen_key) else "missing"
    
    # Check CSV accessibility
    csv_path = os.environ.get("JOBS_CSV_PATH", "data/jobs.csv")
    csv_status = "accessible" if os.path.exists(os.path.dirname(csv_path)) else "error"
    
    return {"status": "ok", "nvidia": nvidia_status, "csv": csv_status}

@app.post("/api/jobs")
def create_job(job_in: dict, user: dict = Depends(auth_deps.get_active_user)):
    try:
        import hashlib
        from datetime import datetime
        
        job_url = job_in.get("url", "")
        job_id = job_in.get("job_id")
        if not job_id and job_url:
            job_id = hashlib.sha256(job_url.encode("utf-8")).hexdigest()
        elif not job_id:
            import uuid
            job_id = str(uuid.uuid4())
            
        title = job_in.get("title", "")
        company = job_in.get("company", "")
            
        # Prevent duplication by checking exactly same job_id (URL hash)
        existing_by_id = supabase_store.get_job_by_id(user["id"], job_id)
        if existing_by_id:
            raise HTTPException(status_code=409, detail="You have already captured this exact job posting!")
            
        # Also check by title and company to catch different URLs for the same job
        existing_duplicate = supabase_store.get_job_by_title_and_company(user["id"], title, company)
        if existing_duplicate:
            raise HTTPException(status_code=409, detail=f"You already captured a job for '{title}' at {company}.")

        # Auto-fill missing required fields
        job_in["job_id"] = job_id
        job_in["url"] = job_url
        if "source_site" not in job_in:
            job_in["source_site"] = job_in.get("source", "Unknown")
        if "captured_at" not in job_in:
            job_in["captured_at"] = datetime.utcnow().isoformat() + "Z"
            
        from models import Job
        job = Job(**job_in)
        
        supabase_store.save_job(user["id"], job)
        fire_webhook("job_captured", {"job_id": job.job_id, "title": job.title, "company": job.company})
        return {"message": "Job saved successfully"}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error in /api/jobs:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

class CaptureUrlRequest(BaseModel):
    url: str

def get_domain(url: str) -> str:
    try:
        return urlparse(url).netloc
    except:
        return "unknown"

@app.on_event("startup")
async def startup_event():
    global capture_semaphore
    max_concurrent = int(os.environ.get("MAX_CONCURRENT_CAPTURES", 2))
    capture_semaphore = asyncio.Semaphore(max_concurrent)

async def _process_capture_task(task_id: str, url: str, user_id: str):
    global capture_semaphore
    if capture_semaphore is None:
        max_concurrent = int(os.environ.get("MAX_CONCURRENT_CAPTURES", 2))
        capture_semaphore = asyncio.Semaphore(max_concurrent)
        
    async with capture_semaphore:
        try:
            CAPTURE_TASKS[task_id]["status"] = "fetching"
            
            # Run the synchronous extraction code in a thread pool to not block event loop
            import url_capture
            loop = asyncio.get_event_loop()
            
            CAPTURE_TASKS[task_id]["status"] = "extracting"
            job_data = await loop.run_in_executor(None, url_capture.capture_job_from_url, url)
            
            CAPTURE_TASKS[task_id]["status"] = "saving"
            
            job_id_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()
            
            from datetime import datetime, timezone
            job_data["job_id"] = job_id_hash
            job_data["url"] = url
            job_data["source_site"] = get_domain(url)
            job_data["captured_at"] = datetime.now(timezone.utc).isoformat()
            job_data["status"] = "new"
            
            from models import Job
            job_obj = Job(**job_data)
            
            import supabase_store
            supabase_store.save_job(user_id, job_obj)
            
            CAPTURE_TASKS[task_id]["status"] = "completed"
            CAPTURE_TASKS[task_id]["job_id"] = job_id_hash
            CAPTURE_TASKS[task_id]["title"] = job_data.get("title", "")
            CAPTURE_TASKS[task_id]["company"] = job_data.get("company", "")
            
        except Exception as e:
            CAPTURE_TASKS[task_id]["status"] = "failed"
            CAPTURE_TASKS[task_id]["error_message"] = str(e)

@app.post("/api/jobs/capture-url")
async def capture_url(req: CaptureUrlRequest, background_tasks: BackgroundTasks, user: dict = Depends(auth_deps.get_active_user)):
    url = req.url.strip()
    if not url.startswith("http://") and not url.startswith("https://"):
        raise HTTPException(status_code=400, detail="Invalid URL scheme. Must be http or https.")
        
    job_id_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()
    
    import supabase_store
    existing = supabase_store.get_job_by_id(user["id"], job_id_hash)
    if existing:
        return {"status": "duplicate", "job_id": job_id_hash, "title": existing.get("title", ""), "company": existing.get("company", "")}
        
    import uuid
    task_id = str(uuid.uuid4())
    
    CAPTURE_TASKS[task_id] = {
        "status": "queued",
        "url": url,
        "job_id": None,
        "title": None,
        "company": None,
        "error_message": None
    }
    
    background_tasks.add_task(_process_capture_task, task_id, url, user["id"])
    return {"task_id": task_id}

@app.get("/api/jobs/capture-status/{task_id}")
def get_capture_status(task_id: str, user: dict = Depends(auth_deps.get_active_user)):
    if task_id not in CAPTURE_TASKS:
        raise HTTPException(status_code=404, detail="Task not found")
    return CAPTURE_TASKS[task_id]

@app.get("/api/jobs")
def get_jobs(user: dict = Depends(auth_deps.get_active_user)):
    try:
        jobs = supabase_store.get_all_jobs(user["id"])
        return jobs
    except Exception as e:
        logger.exception("Error in /api/jobs:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, user: dict = Depends(auth_deps.get_active_user)):
    job = supabase_store.get_job_by_id(user["id"], job_id)
    if job:
        return job
    raise HTTPException(status_code=404, detail="Job not found")

@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str, user: dict = Depends(auth_deps.get_active_user)):
    if supabase_store.delete_job(user["id"], job_id):
        return {"message": "Job deleted successfully"}
    raise HTTPException(status_code=404, detail="Job not found")

class StatusUpdate(BaseModel):
    status: str

@app.patch("/api/jobs/{job_id}/status")
def update_status(job_id: str, payload: StatusUpdate, user: dict = Depends(auth_deps.get_active_user)):
    if supabase_store.update_job_status(user["id"], job_id, payload.status):
        return {"message": "Status updated"}
    raise HTTPException(status_code=404, detail="Job not found")

@app.post("/api/extract")
def extract_generic_job(payload: dict):
    raw_text = payload.get("raw_text", "")
    if not raw_text:
        raise HTTPException(status_code=400, detail="No raw_text provided")
    
    from job_extraction import extract_job_fields_from_text
    
    try:
        parsed = extract_job_fields_from_text(
            raw_text=raw_text,
            page_title=payload.get("page_title", ""),
            url=payload.get("url", ""),
            direct_job_url=payload.get("direct_job_url"),
            clean_only=payload.get("clean_only", False)
        )
        return parsed
    except Exception as e:
        logger.exception(f"CRASH in /api/extract: {e}")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.post("/api/profile/upload")
def upload_profile(file: UploadFile = File(...), user: dict = Depends(auth_deps.get_active_user)):
    if not file.filename.endswith((".pdf", ".docx")):
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are supported")
        
    try:
        # Save temp
        with tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(file.filename)[1]) as tmp:
            shutil.copyfileobj(file.file, tmp)
            tmp_path = tmp.name
            
        raw_text = extract_text(tmp_path, file.filename)
        os.remove(tmp_path)
        
        parsed_json = parse_master_profile(raw_text)
        
        profile_name = "default"  # We default to 'default' profile for initial upload
        save_profile(user["id"], parsed_json, profile_name)
        return parsed_json
    except Exception as e:
        logger.exception("Error in /api/profile/upload:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.get("/api/profile/data")
def get_profile_data(user: dict = Depends(auth_deps.get_active_user)):
    profiles = load_all_profiles(user["id"])
    return {"status": "success", "profiles": profiles}

@app.post("/api/profile")
def update_profile(payload: dict, user: dict = Depends(auth_deps.get_active_user)):
    profile_name = payload.get("profile_name", "default")
    profile_data = payload.get("profile_data")
    if not profile_data:
        raise HTTPException(status_code=400, detail="Missing profile_data")
    save_profile(user["id"], profile_data, profile_name)
    return {"message": "Profile saved successfully"}

@app.get("/profile", response_class=HTMLResponse, dependencies=[Depends(html_require_user)])
def profile_page(request: Request):
    return templates.TemplateResponse(request=request, name="profile.html", context={"request": request, "user": request.state.user})

@app.get("/jobs", response_class=HTMLResponse, dependencies=[Depends(html_require_user)])
def jobs_page(request: Request):
    return templates.TemplateResponse(request=request, name="jobs.html", context={"request": request, "user": request.state.user})

@app.get("/tracker", response_class=HTMLResponse, dependencies=[Depends(html_require_user)])
def tracker_page(request: Request):
    return templates.TemplateResponse(request=request, name="tracker.html", context={"request": request, "user": request.state.user})

@app.get("/analytics", response_class=HTMLResponse, dependencies=[Depends(html_require_user)])
def analytics_page(request: Request):
    return templates.TemplateResponse(request=request, name="analytics.html", context={"request": request, "user": request.state.user})

@app.get("/", response_class=HTMLResponse, dependencies=[Depends(html_require_user)])
def dashboard_page(request: Request):
    user = request.state.user
    if user.get("role") == "admin":
        from fastapi.responses import RedirectResponse
        return RedirectResponse(url="/admin", status_code=303)
    return templates.TemplateResponse(request=request, name="dashboard.html", context={"request": request, "user": user})

@app.get("/admin", response_class=HTMLResponse, dependencies=[Depends(html_require_user)])
def admin_dashboard_page(request: Request):
    user = request.state.user
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return templates.TemplateResponse(request=request, name="admin_dashboard.html", context={"request": request, "user": user})

@app.get("/admin/users/{user_id}", response_class=HTMLResponse, dependencies=[Depends(html_require_user)])
def admin_user_detail_page(request: Request, user_id: str):
    user = request.state.user
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin privileges required")
    return templates.TemplateResponse(request=request, name="admin_user_detail.html", context={"request": request, "user": user, "target_user_id": user_id})

def check_usage_limits(user_id: str, num_requested: int, is_interview: bool = False):
    res = auth_deps.supabase_admin.table('profiles').select('*').eq('id', user_id).single().execute()
    profile = res.data
    if not profile:
        raise HTTPException(status_code=403, detail="Profile not found")
        
    if profile.get('manually_disabled'):
        raise HTTPException(status_code=403, detail="Account disabled by administrator")
        
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    
    if profile.get('subscription_expires_at'):
        exp_date = datetime.fromisoformat(profile['subscription_expires_at']).replace(tzinfo=timezone.utc)
        if now > exp_date:
            raise HTTPException(status_code=403, detail="Subscription expired")

    start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    
    if is_interview:
        if profile.get('interview_prep_enabled') is False:
            raise HTTPException(status_code=403, detail="Oops! Interview prep isn't enabled on your account. Please contact your admin for access.")
        ip_limit = profile.get('daily_interview_limit', 3)
        ip_res = auth_deps.supabase_admin.table('tailoring_runs').select('id', count='exact').eq('user_id', user_id).not_.is_('interview_prep_storage_path', 'null').gte('created_at', start_of_day).execute()
        current_ip = ip_res.count if hasattr(ip_res, 'count') else 0
        if current_ip + num_requested > ip_limit:
            remaining = max(0, ip_limit - current_ip)
            raise HTTPException(status_code=403, detail=f"Oops! You've reached your limit. You have {remaining} interview prep(s) remaining today. Please contact your admin to increase your allowance.")
    else:
        daily_limit = profile.get('daily_tailor_limit', 5)
        monthly_limit = profile.get('monthly_tailor_limit', 50)
        
        start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
        
        daily_res = auth_deps.supabase_admin.table('tailoring_runs').select('id', count='exact').eq('user_id', user_id).gte('created_at', start_of_day).execute()
        current_daily = daily_res.count if hasattr(daily_res, 'count') else 0
        if current_daily + num_requested > daily_limit:
            remaining = max(0, daily_limit - current_daily)
            raise HTTPException(status_code=403, detail=f"Oops! You've reached your daily limit. You have {remaining} tailoring run(s) remaining today. Please contact your admin to upgrade your plan.")
            
        monthly_res = auth_deps.supabase_admin.table('tailoring_runs').select('id', count='exact').eq('user_id', user_id).gte('created_at', start_of_month).execute()
        current_monthly = monthly_res.count if hasattr(monthly_res, 'count') else 0
        if current_monthly + num_requested > monthly_limit:
            remaining = max(0, monthly_limit - current_monthly)
            raise HTTPException(status_code=403, detail=f"Oops! You've reached your monthly limit. You have {remaining} tailoring run(s) remaining this month. Please contact your admin to upgrade your plan.")

import uuid

# In-memory dictionary for async tailoring jobs
TAILORING_TASKS = {}

def async_process_tailor(task_id: str, user_id: str, job_ids: list, profile_name: str):
    TAILORING_TASKS[task_id] = {"status": "processing", "results": None, "error": None}
    try:
        results = tailoring_pipeline.process_jobs(user_id, job_ids, profile_name)
        fire_webhook("tailoring_complete", {"job_ids": job_ids, "profile_used": profile_name})
        TAILORING_TASKS[task_id] = {"status": "completed", "results": results, "error": None}
    except Exception as e:
        logger.exception(f"Error in async_process_tailor for task {task_id}:")
        TAILORING_TASKS[task_id] = {"status": "failed", "results": None, "error": str(e)}

@app.post("/api/tailor")
def run_tailor(payload: dict, background_tasks: BackgroundTasks, user: dict = Depends(auth_deps.get_active_user)):
    job_ids = payload.get("job_ids", [])
    profile_name = payload.get("profile_name", "default")
    if not job_ids:
        raise HTTPException(status_code=400, detail="No job_ids provided")
    try:
        check_usage_limits(user["id"], len(job_ids), is_interview=False)
        task_id = str(uuid.uuid4())
        TAILORING_TASKS[task_id] = {"status": "pending", "results": None, "error": None}
        background_tasks.add_task(async_process_tailor, task_id, user["id"], job_ids, profile_name)
        return {"status": "accepted", "task_id": task_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error in /api/tailor/run:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.get("/api/tailor/status/{task_id}")
def get_tailor_status(task_id: str, user: dict = Depends(auth_deps.get_active_user)):
    task = TAILORING_TASKS.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "success", "task_data": task}

def async_generate_interview_prep(task_id: str, user_id: str, job_id: str):
    TAILORING_TASKS[task_id] = {"status": "processing", "results": None, "error": None}
    try:
        result = tailoring_pipeline.generate_interview_prep(user_id, job_id)
        TAILORING_TASKS[task_id] = {"status": "completed", "results": result, "error": None}
    except Exception as e:
        logger.exception(f"Error in async_generate_interview_prep for task {task_id}:")
        TAILORING_TASKS[task_id] = {"status": "failed", "results": None, "error": str(e)}

@app.post("/api/interview-prep/{job_id}")
def generate_interview_prep(job_id: str, background_tasks: BackgroundTasks, user: dict = Depends(auth_deps.get_active_user)):
    try:
        check_usage_limits(user["id"], 1, is_interview=True)
        task_id = str(uuid.uuid4())
        TAILORING_TASKS[task_id] = {"status": "pending", "results": None, "error": None}
        background_tasks.add_task(async_generate_interview_prep, task_id, user["id"], job_id)
        return {"status": "accepted", "task_id": task_id}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error in /api/interview-prep:")
        raise HTTPException(status_code=500, detail="An internal server error occurred.")

@app.get("/tailor/results", response_class=HTMLResponse, dependencies=[Depends(html_require_user)])
def tailor_results_page(request: Request):
    return templates.TemplateResponse(request=request, name="results.html", context={"request": request, "user": request.state.user})

@app.get("/api/download_extension")
def download_extension():
    import shutil
    import os
    from fastapi.responses import FileResponse
    ext_path = os.path.abspath("../extension")
    zip_path = os.path.abspath("outputs/resume_master_extension.zip")
    
    if not os.path.exists(ext_path):
        raise HTTPException(status_code=404, detail="Extension folder not found")
        
    os.makedirs("outputs", exist_ok=True)
    # create the zip file at outputs/resume_master_extension.zip
    shutil.make_archive(zip_path.replace('.zip', ''), 'zip', ext_path)
    
    return FileResponse(zip_path, filename="ResumeMaster_Extension.zip")

@app.get("/api/download/{filepath:path}")
def download_file(filepath: str, user: dict = Depends(auth_deps.get_active_user)):
    from fastapi.responses import RedirectResponse
    parts = filepath.split("/")
    if len(parts) < 2:
        raise HTTPException(status_code=400, detail="Invalid filepath")
    
    # We expect filepath to be formatted as job_id/filename
    job_id = parts[0]
    filename = "/".join(parts[1:])
    
    signed_url = supabase_store.create_signed_url(user["id"], job_id, filename)
    if not signed_url:
        raise HTTPException(status_code=404, detail="File not found")
        
    return RedirectResponse(url=signed_url, status_code=303)

@app.get("/api/jobs/{job_id}/files")
def get_job_files(job_id: str, user: dict = Depends(auth_deps.get_active_user)):
    job = supabase_store.get_job_by_id(user["id"], job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
        
    files = []
    bucket_files = supabase_store.list_job_files(user["id"], job_id)
    for f in bucket_files:
        if f.endswith(('.docx', '.pdf', '.txt')):
            files.append(f"{job_id}/{f}")
            
    return {"status": "success", "files": files}

@app.get("/api/jobs/{job_id}/results")
def get_job_results(job_id: str, user: dict = Depends(auth_deps.get_active_user)):
    job = supabase_store.get_job_by_id(user["id"], job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
        
    report = supabase_store.get_match_report(user["id"], job_id)
    if report:
        return report
    raise HTTPException(status_code=404, detail="Results not found")

@app.get("/api/analytics/gaps")
def get_analytics_gaps(user: dict = Depends(auth_deps.get_active_user)):
    keyword_tallies = {}
    scores = []
    
    reports = supabase_store.get_all_user_reports(user["id"])
    for report in reports:
        score = report.get("match_score_percent")
        if score is not None:
            scores.append(score)
        
        missing = report.get("ats_report", {}).get("missing_keywords", [])
        for mk in missing:
            mk = mk.lower().strip()
            if mk:
                keyword_tallies[mk] = keyword_tallies.get(mk, 0) + 1
                        
    sorted_keywords = sorted(keyword_tallies.items(), key=lambda x: x[1], reverse=True)[:10]
    avg_score = sum(scores)/len(scores) if scores else 0
    
    return {
        "status": "success",
        "top_gaps": sorted_keywords,
        "average_score": round(avg_score, 1),
        "total_tailored": len(scores)
    }

@app.get("/api/admin/logs")
def view_logs(user: dict = Depends(auth_deps.get_active_user)):
    user_profile = auth_deps.supabase_admin.table('profiles').select('role').eq('id', user["id"]).execute()
    if not user_profile.data or user_profile.data[0].get("role") != "admin":
        raise HTTPException(status_code=403, detail="Forbidden")
        
    log_path = "backend.log"
    if not os.path.exists(log_path):
        return {"status": "error", "detail": "Log file not found"}
        
    try:
        with open(log_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
            # Return last 200 lines
            return {"status": "success", "logs": "".join(lines[-200:])}
    except Exception as e:
        return {"status": "error", "detail": str(e)}

if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("BACKEND_PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
