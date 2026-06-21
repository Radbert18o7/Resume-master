import requests
import json
import re
import logging
import os
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

ENABLE_HEADLESS_FALLBACK = os.environ.get("ENABLE_HEADLESS_FALLBACK", "false").lower() == "true"

def fetch_static_html(url: str) -> str | None:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    try:
        response = requests.get(url, headers=headers, timeout=15, allow_redirects=True)
        if response.status_code == 200:
            return response.text
        logger.warning(f"Static fetch failed for {url} with status code {response.status_code}")
        return None
    except requests.exceptions.RequestException as e:
        logger.warning(f"Static fetch failed for {url}: {e}")
        return None

def extract_jsonld_jobposting(html: str) -> dict | None:
    if not html:
        return None
    soup = BeautifulSoup(html, 'lxml')
    scripts = soup.find_all('script', type='application/ld+json')
    
    for script in scripts:
        if not script.string:
            continue
        try:
            data = json.loads(script.string)
            entry = None
            if isinstance(data, list):
                for d in data:
                    if isinstance(d, dict) and d.get("@type") == "JobPosting":
                        entry = d
                        break
            elif isinstance(data, dict) and data.get("@type") == "JobPosting":
                entry = data
                
            if entry:
                loc = entry.get("jobLocation", {})
                address = {}
                if isinstance(loc, list) and len(loc) > 0:
                    address = loc[0].get("address", {})
                elif isinstance(loc, dict):
                    address = loc.get("address", {})
                
                if not isinstance(address, dict):
                    address = {}
                    
                location_parts = [
                    address.get("addressLocality"),
                    address.get("addressRegion"),
                    address.get("addressCountry")
                ]
                location = ", ".join([p for p in location_parts if p])
                
                if not location and isinstance(loc, dict):
                    location = loc.get("jobLocationType", "")
                
                emp_type = entry.get("employmentType", "")
                if isinstance(emp_type, list):
                    emp_type = ", ".join(emp_type)
                    
                base_salary = entry.get("baseSalary", {}).get("value", {}).get("value", "")
                if isinstance(base_salary, dict):
                    base_salary = ""
                    
                description_raw = entry.get("description", "")
                
                return {
                    "title": entry.get("title", ""),
                    "company": entry.get("hiringOrganization", {}).get("name", ""),
                    "location": location,
                    "employment_type": emp_type,
                    "salary_range": str(base_salary),
                    "description_raw": description_raw
                }
        except Exception as e:
            continue
            
    return None

def extract_largest_text_block(html: str) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, 'lxml')
    
    # Strip unnecessary tags
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript"]):
        tag.decompose()
        
    candidates = []
    candidates.extend(soup.find_all('article'))
    candidates.extend(soup.find_all('main'))
    
    # div[class*='job'], div[class*='posting'], div[class*='description']
    for cls in ['job', 'posting', 'description']:
        candidates.extend(soup.find_all('div', class_=re.compile(cls, re.I)))
        
    if not candidates:
        body = soup.find('body')
        if body:
            candidates = [body]
        else:
            candidates = [soup]
            
    max_len = 0
    best_text = ""
    for el in candidates:
        text = el.get_text(separator=' ', strip=True)
        # Regex equivalent to cleanText
        text = re.sub(r'\s+', ' ', text).strip()
        if len(text) > max_len and len(text) < 20000:
            max_len = len(text)
            best_text = text
        elif len(text) > max_len and best_text == "":
            max_len = len(text)
            best_text = text
            
    return best_text

def is_thin_content(text: str) -> bool:
    if not text:
        return True
    if len(text) < 400:
        return True
        
    lower_text = text.lower()
    spam_markers = [
        "enable javascript",
        "javascript is required",
        "loading...",
        "please enable cookies"
    ]
    for marker in spam_markers:
        if marker in lower_text:
            return True
            
    return False

def fetch_rendered_html(url: str) -> str | None:
    from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
    
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-setuid-sandbox']
            )
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
            page = context.new_page()
            try:
                page.goto(url, timeout=25000, wait_until="networkidle")
            except PlaywrightTimeoutError:
                # Often it's loaded enough even if networkidle didn't fire
                pass
                
            content = page.content()
            browser.close()
            
            # Check for bot challenge
            lower_content = content.lower()
            if "just a moment..." in lower_content or "please verify you are a human" in lower_content or "attention required! | cloudflare" in lower_content:
                raise ValueError("Could not extract job details: blocked by Cloudflare or anti-bot challenge.")
                
            if "linkedin.com" in url and "authwall" in lower_content:
                raise ValueError("Could not extract job details from this page. It requires login.")
                
            return content
    except Exception as e:
        logger.warning(f"Playwright fetch failed for {url}: {e}")
        if isinstance(e, ValueError):
            raise e
        return None

def capture_job_from_url(url: str, known_spa_domains: list = None) -> dict:
    if known_spa_domains is None:
        known_spa_domains = ["greenhouse.io", "myworkdayjobs.com"] # Add more as needed
        
    html = None
    playwright_attempted = False
    
    from urllib.parse import urlparse
    domain = urlparse(url).netloc.lower()
    is_spa = any(spa in domain for spa in known_spa_domains)
    
    if is_spa and ENABLE_HEADLESS_FALLBACK:
        html = fetch_rendered_html(url)
        playwright_attempted = True
    else:
        # Tier 1 & 2: Static Fetch
        html = fetch_static_html(url)
    
    # Check JSON-LD
    json_ld_data = extract_jsonld_jobposting(html) if html else None
    desc_text = ""
    
    if json_ld_data:
        # We got JSON-LD
        desc_text = re.sub(r'<[^>]+>', ' ', json_ld_data.get("description_raw", ""))
        desc_text = re.sub(r'\s+', ' ', desc_text).strip()
        
        if not is_thin_content(desc_text):
            # Perfect, skip AI
            return {
                "title": json_ld_data["title"],
                "company": json_ld_data["company"],
                "location": json_ld_data["location"],
                "employment_type": json_ld_data["employment_type"],
                "salary_range": json_ld_data["salary_range"],
                "description_raw": json_ld_data["description_raw"],
                "description_clean": desc_text
            }
            
    # If thin content and Playwright is enabled but wasn't tried yet, escalate
    largest_text = extract_largest_text_block(html) if html else ""
    if is_thin_content(largest_text) and not playwright_attempted and ENABLE_HEADLESS_FALLBACK:
        html = fetch_rendered_html(url)
        playwright_attempted = True
        
        json_ld_data = extract_jsonld_jobposting(html) if html else None
        if json_ld_data:
            desc_text = re.sub(r'<[^>]+>', ' ', json_ld_data.get("description_raw", ""))
            desc_text = re.sub(r'\s+', ' ', desc_text).strip()
            
            if not is_thin_content(desc_text):
                return {
                    "title": json_ld_data["title"],
                    "company": json_ld_data["company"],
                    "location": json_ld_data["location"],
                    "employment_type": json_ld_data["employment_type"],
                    "salary_range": json_ld_data["salary_range"],
                    "description_raw": json_ld_data["description_raw"],
                    "description_clean": desc_text
                }
        largest_text = extract_largest_text_block(html) if html else ""
            
    # Tier 3: AI Fallback
    if is_thin_content(largest_text):
        raise ValueError("Could not extract job details from this page. It may require login, use anti-bot protection, or be an unsupported format.")
        
    # Send to AI
    from job_extraction import extract_job_fields_from_text
    
    soup = BeautifulSoup(html, 'lxml') if html else None
    page_title = soup.title.string if soup and soup.title else "Unknown Title"
    
    parsed = extract_job_fields_from_text(
        raw_text=largest_text,
        page_title=page_title,
        url=url
    )
    
    if not parsed.get("description_clean") or len(parsed.get("description_clean")) < 100:
         raise ValueError("Could not extract job details from this page. It may require login, use anti-bot protection, or be an unsupported format.")
         
    return {
        "title": parsed.get("title", ""),
        "company": parsed.get("company", ""),
        "location": parsed.get("location", ""),
        "employment_type": parsed.get("employment_type", ""),
        "seniority_level": parsed.get("seniority_level", ""),
        "salary_range": parsed.get("salary_range", ""),
        "description_raw": largest_text,
        "description_clean": parsed.get("description_clean", "")
    }
