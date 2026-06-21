import json
import logging
from llm_client import chat_with_retry

logger = logging.getLogger(__name__)

def extract_job_fields_from_text(raw_text: str, page_title: str, url: str, direct_job_url: str = None, clean_only: bool = False) -> dict:
    if not raw_text:
        return {}

    messages = [
        {"role": "system", "content": """You are an elite, highly intelligent ATS data extraction AI. 
The user will provide you with a massive, noisy text dump scraped from a job board webpage.

CRITICAL EXTRACTION RULES:
1. THE SIDEBAR TRAP: The first half of the text is usually a noisy sidebar containing dozens of short, summary job listings (just titles, companies, and locations). DO NOT get confused by these. Ignore the sidebar completely!
2. FIND THE MAIN CONTENT: Read deep into the text until you find the LONG-FORM, DETAILED Job Description (the section containing large paragraphs about 'About the Role', 'Responsibilities', 'Requirements', etc.).
3. EXTRACT THE TRUE HEADER: The actual Job Title, Company Name, and Location for the focused job will ALWAYS be physically located directly above that long-form job description block. Use the text immediately preceding the long description to find the true company and location!
4. AD TRAP: The text may contain injected premium ads (e.g. "Job search faster with Premium Access... Try Premium for CA$0 1-month free trial"). Strip ALL advertisements and UI noise out of the description.
5. You must also cross-reference the provided Page Title and URL to guarantee you are extracting the correct job.
6. Output ONLY valid JSON matching this exact schema (leave missing fields empty):
{
  "title": "",
  "company": "",
  "location": "",
  "employment_type": "",
  "seniority_level": "",
  "salary_range": "",
  "description_clean": ""
}
"""}
    ]

    direct_url_line = ""
    if direct_job_url:
        direct_url_line = f"\nDirect Job URL (this IS the exact job the user selected — use it as the definitive anchor): {direct_job_url}"

    messages.append({
        "role": "user",
        "content": f"Page Title: {page_title}{direct_url_line}\nPage URL: {url}\n\nRAW TEXT (noisy page dump — the focused job detail is near the end):\n{raw_text[-12000:]}"
    })

    logger.info("=== extract_job_fields_from_text called ===")
    logger.info(f"Page Title: {page_title}")
    logger.info(f"URL: {url}")
    logger.info(f"Direct job URL: {direct_job_url}")
    logger.info(f"clean_only hint: {clean_only}")
    logger.info(f"Raw text length: {len(raw_text)} chars")
    logger.info(f"Raw text tail (last 500): ...{raw_text[-500:]}")

    parsed = chat_with_retry(messages, temperature=0.1)
    logger.info(f"AI raw response: {json.dumps(parsed, ensure_ascii=False)[:1000]}")

    # --- Post-processing cleanup ---
    SITE_NAMES = {"linkedin", "indeed", "glassdoor", "greenhouse", "lever", "workday", "ziprecruiter", "monster"}
    title = parsed.get("title", "")
    logger.info(f"Title before split: '{title}'")
    if "|" in title:
        parts = [p.strip() for p in title.split("|")]
        clean_parts = [p for p in parts if p.lower() not in SITE_NAMES]
        logger.info(f"Title parts after split: {parts}, clean_parts: {clean_parts}")
        if clean_parts:
            parsed["title"] = clean_parts[0]
        if not parsed.get("company") and len(clean_parts) > 1:
            parsed["company"] = clean_parts[1]
        if not parsed.get("location") and len(clean_parts) > 2:
            parsed["location"] = clean_parts[2]

    for field in ("company", "location"):
        if parsed.get(field, "").lower() in SITE_NAMES:
            logger.warning(f"Scrubbing site name from field '{field}': {parsed[field]}")
            parsed[field] = ""

    logger.info(f"Final parsed result: title='{parsed.get('title')}' company='{parsed.get('company')}' location='{parsed.get('location')}'")
    # fallback for clean description if it fails
    if not parsed.get("description_clean"):
        parsed["description_clean"] = raw_text

    return parsed
