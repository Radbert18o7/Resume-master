import os
import json
from datetime import datetime
import difflib
from llm_client import chat_with_retry, chat_plain_text
import supabase_store
from cv_parser import load_profile
from supabase_store import supabase_admin
import docgen  # we'll implement this in Phase 6

def run_stage1_extraction(job_description: str) -> dict:
    prompt = f"""
You are an expert technical recruiter and job requirement extractor. 
Extract the requirements from the following job description and return ONLY valid JSON matching this schema exactly:
{{
  "must_have_skills": ["string"],
  "nice_to_have_skills": ["string"],
  "ats_keywords": ["string"],
  "tools_technologies": ["string"],
  "soft_skills": ["string"],
  "responsibilities_summary": "string",
  "seniority_signal": "string",
  "industry_domain": "string"
}}

Job Description:
{job_description[:10000]}
"""
    messages = [
        {"role": "system", "content": "You must return ONLY valid JSON representing the job requirements."},
        {"role": "user", "content": prompt}
    ]
    return chat_with_retry(messages, temperature=0.2, model_alias="qwen")

def run_stage2_tailoring(master_profile: dict, job_reqs: dict) -> dict:
    prompt = f"""
You are an elite ATS (Applicant Tracking System) optimizer and executive resume writer.
Your objective is to surgically optimize the candidate's MASTER PROFILE for the TARGET JOB REQUIREMENTS with zero deviation from the following rules.

CRITICAL DIRECTIVES:

1. PROGRESSIVE GENERALIZATION OF ROLES:
You must treat the candidate's work experience dynamically based on recency to show natural career progression:
- Most Recent Role (or Current Role): Heavily align with the job description. Refocus their actual responsibilities to highlight the exact skills, tools, and methodologies required by the target job.
- Second Most Recent Role: Closely inspired by the JD but paraphrased. Same meaning and keywords, but reworded to show experience continuity without looking like a copy-paste.
- Middle Roles: Moderate abstraction. Captures themes from the JD but noticeably generalized. Sounds like recalled past experience.
- Oldest Roles: Completely organic, foundational language. Broadly related to the industry but no obvious JD connection.

2. DESCENDING BULLET COUNT & TENSE:
- Assign bullet points per job in a strictly descending order (e.g., 5-6 bullets for most recent roles, cascading down to 1-2 bullets for oldest roles).
- Exception: If the most recent role is clearly a short-term freelance/gig/volunteer role, keep it light (e.g., 3-4 bullets) and make the second role the heavy focus.
- All bullet points across ALL roles must start with a strong action verb in past tense/past participle form (e.g., "Developed," "Analyzed," "Facilitated"). Do not repeat the same starting verb back-to-back.

3. 100% KEYWORD MATCH RULE:
- Step 1: Mentally extract EVERY single skill, tool, technology, methodology, and buzzword from the job requirements.
- Step 2: Create a mental checklist of these keywords.
- Step 3: Ensure EVERY SINGLE KEYWORD is naturally embedded somewhere across the candidate's resume (either in the work experience bullets or the skills section). Do not leave out a single keyword.
- Step 4: Distribute technical/core keywords in the top 2 roles, and softer/supporting keywords in older roles.
- The ATS match rate between the final resume and the JD must be 100%.

4. PRESERVE THE IDENTITY (Anti-Hallucination):
- DO NOT invent new companies, job titles, or dates. Keep the candidate's fundamental identity intact, just reframe their tasks to highlight JD-relevant skills.

MASTER PROFILE (Ground Truth):
{json.dumps(master_profile, indent=2)}

TARGET JOB REQUIREMENTS:
{json.dumps(job_reqs, indent=2)}

OUTPUT FORMAT:
You must output ONLY valid JSON matching the exact schema below. Include a "keyword_checklist" containing all the keywords you extracted and embedded.
```json
{{
  "thought_process": "Explain your progressive role strategy and keyword distribution...",
  "keyword_checklist": ["Keyword1", "Keyword2", "Tool A"],
  "tailored_summary": "Your rewritten ATS-optimized summary...",
  "tailored_skills_order": [
    "Skill 1", "Skill 2"
  ],
  "tailored_work_experience": [
    {{
      "company": "Company Name",
      "title": "Job Title",
      "location": "Location",
      "start_date": "MM/YYYY",
      "end_date": "MM/YYYY",
      "is_current": false,
      "bullets": [
        "First rephrased bullet point starting with past participle verb.",
        "Second rephrased bullet point."
      ]
    }}
  ],
  "keyword_gap_flags": ["Any keywords you completely failed to fit in"],
  "match_score_percent": 100
}}
```
"""
    messages = [
        {"role": "system", "content": "You are a JSON API. You MUST return ONLY valid JSON. You may explain your reasoning in the 'thought_process' key, but you must strictly follow the schema for all other keys."},
        {"role": "user", "content": prompt}
    ]
    
    # Try up to 3 times to get the right schema
    for _ in range(3):
        parsed = chat_with_retry(messages, temperature=0.2, model_alias="qwen")
        print("DEBUG QWEN OUTPUT:", json.dumps(parsed, indent=2))
        if "tailored_work_experience" in parsed and "tailored_summary" in parsed:
            # LLMs sometimes output bullets as a string instead of a list. Let's fix that if it happens.
            if isinstance(parsed["tailored_work_experience"], list):
                for exp in parsed["tailored_work_experience"]:
                    if "bullets" in exp and isinstance(exp["bullets"], str):
                        exp["bullets"] = [exp["bullets"]]
                return parsed
        # If schema is wrong, try again with a stronger warning
        messages[1]["content"] += "\n\nCRITICAL ERROR: You failed to output the exact JSON structure. You MUST output ONLY the JSON, starting with { and ending with }, with NO extra conversational text."
        
    raise ValueError("LLM completely failed to follow the JSON schema after 3 attempts.")

def run_stage2b_cover_letter(master_profile: dict, job_reqs: dict, company_context: str = "") -> str:
    context_str = f"\nCOMPANY CONTEXT:\n{company_context}\n" if company_context else ""
    prompt = f"""
Write a concise (250-350 word) cover letter using ONLY facts from the master profile below.
Reference 2-3 specific achievements that map to the job's must_have_skills.
Write in the candidate's voice. Do NOT use generic filler like "I am writing to express my interest".
Start directly with a strong opening. Format as plain text.
{context_str}
MASTER PROFILE:
{json.dumps(master_profile, indent=2)}

JOB REQUIREMENTS:
{json.dumps(job_reqs, indent=2)}
"""
    messages = [
        {"role": "system", "content": "You are a professional cover letter writer. Return ONLY the plain text of the cover letter."},
        {"role": "user", "content": prompt}
    ]
    return chat_plain_text(messages, temperature=0.5, model_alias="mistral")

def run_stage2c_easy_apply(master_profile: dict, job_reqs: dict) -> str:
    prompt = f"""
Based on the candidate's master profile and the job requirements, generate short, direct answers to common application form questions for this specific role.
Include answers for:
- Years of experience with the top 3 required skills.
- Highest level of education.
- Link to portfolio/LinkedIn.
- A 1-sentence summary of why they are a fit.

Output as a clean, plain-text list (Key: Value format). Do not invent information.

MASTER PROFILE:
{json.dumps(master_profile, indent=2)}

JOB REQUIREMENTS:
{json.dumps(job_reqs, indent=2)}
"""
    messages = [
        {"role": "system", "content": "You are a helpful application assistant. Return ONLY the plain text answers."},
        {"role": "user", "content": prompt}
    ]
    return chat_plain_text(messages, temperature=0.1, model_alias="qwen")

def run_stage3_ats_check(tailored_content: dict, job_reqs: dict) -> dict:
    # Python-based check
    ats_keywords = [k.lower() for k in job_reqs.get("ats_keywords", [])]
    tools = [t.lower() for t in job_reqs.get("tools_technologies", [])]
    all_targets = set(ats_keywords + tools)
    
    # Flatten tailored content for search
    text_content = tailored_content.get("tailored_summary", "").lower()
    text_content += " " + " ".join(tailored_content.get("tailored_skills_order", [])).lower()
    for exp in tailored_content.get("tailored_work_experience", []):
        if isinstance(exp, str):
            text_content += " " + exp.lower()
        elif isinstance(exp, dict):
            text_content += " " + " ".join(exp.get("bullets", [])).lower()
        
    matched = []
    missing = []
    for t in all_targets:
        if not t: continue
        if t in text_content:
            matched.append(t)
        else:
            missing.append(t)
            
    match_pct = int((len(matched) / len(all_targets) * 100)) if all_targets else 100
    
    return {
        "keyword_match_percent": match_pct,
        "matched_keywords": matched,
        "missing_keywords": missing,
        "formatting_warnings": []
    }

def generate_diff_html(original: str, tailored: str) -> str:
    """Generates inline HTML diff using difflib."""
    d = difflib.ndiff(original.splitlines(), tailored.splitlines())
    html = []
    for line in d:
        if line.startswith('? '): continue
        if line.startswith('- '):
            html.append(f'<del style="color: red; background: #ffe6e6;">{line[2:]}</del><br>')
        elif line.startswith('+ '):
            html.append(f'<ins style="color: green; background: #e6ffe6; text-decoration: none;">{line[2:]}</ins><br>')
        elif line.startswith('  '):
            html.append(f'<span style="color: #666;">{line[2:]}</span><br>')
    return "".join(html)

def process_jobs(user_id: str, job_ids: list, profile_name: str = "default") -> list:
    master_profile = load_profile(user_id, profile_name)
    if not master_profile:
        raise ValueError(f"Master profile '{profile_name}' not found")
        
    results = []
    for jid in job_ids:
        job = supabase_store.get_job_by_id(user_id, jid)
        if not job:
            continue
            
        desc = job.get("description_clean") or job.get("description_raw")
        
        print(f"[{jid}] Stage 1: Extraction...")
        reqs = run_stage1_extraction(desc)
        
        print(f"[{jid}] Stage 2: Tailoring...")
        tailored = run_stage2_tailoring(master_profile, reqs)
        
        print(f"[{jid}] Stage 2b: Cover Letter...")
        cover_letter = run_stage2b_cover_letter(master_profile, reqs, job.get("company_context", ""))
        
        print(f"[{jid}] Stage 2c: Easy Apply Answers...")
        easy_apply = run_stage2c_easy_apply(master_profile, reqs)
        
        print(f"[{jid}] Stage 3: ATS Check...")
        ats = run_stage3_ats_check(tailored, reqs)
        
        # Build original vs tailored text for diff
        orig_text = [master_profile.get("summary", "")]
        for e in master_profile.get("work_experience", []):
            for b in e.get("bullets", []):
                orig_text.append(b)
        
        tail_text = [tailored.get("tailored_summary", "")]
        for e in tailored.get("tailored_work_experience", []):
            if isinstance(e, str):
                tail_text.append(e)
            elif isinstance(e, dict):
                for b in e.get("bullets", []):
                    tail_text.append(b)
                
        diff_html = generate_diff_html("\n".join(orig_text), "\n".join(tail_text))
        
        # Merge results for docgen
        final_result = {
            "job_id": jid,
            "url": job.get("url", ""),
            "company": job.get("company"),
            "title": job.get("title"),
            "match_score_percent": tailored.get("match_score_percent", ats["keyword_match_percent"]),
            "keyword_gap_flags": tailored.get("keyword_gap_flags", []),
            "tailored_content": tailored,
            "cover_letter_text": cover_letter,
            "easy_apply_text": easy_apply,
            "ats_report": ats,
            "diff_html": diff_html
        }
        
        # Save logs
        log_dir = "logs"
        os.makedirs(log_dir, exist_ok=True)
        with open(f"{log_dir}/{jid}_reqs.json", "w") as f:
            json.dump(reqs, f, indent=2)
        with open(f"{log_dir}/{jid}_tailored.json", "w") as f:
            json.dump(tailored, f, indent=2)
            
        # Docgen
        docgen.generate_documents(master_profile, final_result, user_id)
        
        # Update job status
        job["status"] = "tailored"
        from models import Job
        supabase_store.save_job(user_id, Job(**job))
        
        # Save to tailoring_runs for limits and history
        try:
            supabase_admin.table('tailoring_runs').insert({
                "user_id": user_id,
                "job_id": jid,
                "profile_name": profile_name,
                "match_score_percent": final_result["match_score_percent"],
                "keyword_gap_flags": final_result["keyword_gap_flags"],
                "ats_report": final_result["ats_report"],
                "tailored_content": final_result["tailored_content"],
                "cover_letter_text": final_result["cover_letter_text"],
                "easy_apply_text": final_result["easy_apply_text"],
                "diff_html": final_result["diff_html"],
                "docx_storage_path": final_result.get("docx_path"),
                "pdf_storage_path": final_result.get("pdf_path"),
                "cl_docx_storage_path": final_result.get("cl_docx_path"),
                "cl_pdf_storage_path": final_result.get("cl_pdf_path")
            }).execute()
        except Exception as e:
            print(f"Failed to insert tailoring_runs record for {jid}: {e}")
        
        results.append(final_result)
        
    # Batch mode (Phase 7): If multiple, create ZIP. We'll do this in docgen or a wrapper.
    if len(job_ids) > 1:
        docgen.create_batch_zip(job_ids, results)
        
    return results

def generate_interview_prep(user_id: str, job_id: str, profile_name: str = "default") -> dict:
    master_profile = load_profile(user_id, profile_name)
    if not master_profile:
        raise ValueError(f"Master profile '{profile_name}' not found")
        
    job = supabase_store.get_job_by_id(user_id, job_id)
    if not job:
        raise ValueError("Job not found")
        
    reqs_path = f"logs/{job_id}_reqs.json"
    if not os.path.exists(reqs_path):
        # We need the reqs. If it doesn't exist, we run stage 1.
        desc = job.get("description_clean") or job.get("description_raw")
        reqs = run_stage1_extraction(desc)
    else:
        with open(reqs_path, "r") as f:
            reqs = json.load(f)
            
    company_context = job.get("company_context", "")
    context_str = f"\nCOMPANY CONTEXT:\n{company_context}\n" if company_context else ""
    
    prompt = f"""
You are an expert technical interviewer and career coach.
Generate 8-10 likely interview questions (mix of behavioral + role-specific technical) based on the job requirements.
For each question, draft a STAR-method answer outline (Situation, Task, Action, Result) using a real project or experience from the master profile.
EXPLICIT INSTRUCTION: DO NOT fabricate outcomes or metrics that are not present in the master profile.
If a number or metric would strengthen the answer but isn't in the source data, put "[VERIFY METRIC]" so the candidate can fill it in.
Output as plain text formatted with questions as headers and bullet points for S-T-A-R.
{context_str}
MASTER PROFILE:
{json.dumps(master_profile, indent=2)}

JOB REQUIREMENTS:
{json.dumps(reqs, indent=2)}
"""
    messages = [
        {"role": "system", "content": "You are a professional interview prep coach. Return ONLY plain text with the Q&A outlines."},
        {"role": "user", "content": prompt}
    ]
    
    prep_text = chat_plain_text(messages, temperature=0.6, model_alias="qwen")
    
    company_slug = "".join(c for c in job.get("company", "Company") if c.isalnum())
    out_dir = f"outputs/{job_id}_{company_slug}"
    os.makedirs(out_dir, exist_ok=True)
    
    docx_filename = f"interview_prep.docx"
    docx_path = docgen.generate_interview_prep_doc(prep_text, out_dir, docx_filename, user_id, job_id)
    
    # Save to tailoring_runs for limits and history
    try:
        # Check if there is an existing run for this job today
        from datetime import datetime, timezone
        start_of_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        existing = supabase_admin.table('tailoring_runs').select('id').eq('user_id', user_id).eq('job_id', job_id).gte('created_at', start_of_day).execute()
        if existing.data:
            supabase_admin.table('tailoring_runs').update({
                "interview_prep_storage_path": f"{job_id}/{docx_filename}"
            }).eq('id', existing.data[0]['id']).execute()
        else:
            supabase_admin.table('tailoring_runs').insert({
                "user_id": user_id,
                "job_id": job_id,
                "profile_name": profile_name,
                "interview_prep_storage_path": f"{job_id}/{docx_filename}"
            }).execute()
    except Exception as e:
        print(f"Failed to record interview prep in tailoring_runs for {job_id}: {e}")

    return {
        "text": prep_text,
        "docx_path": f"{job_id}/{docx_filename}"
    }
