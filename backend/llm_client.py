import os
import json
import time
import re
import requests
import logging
from typing import List, Dict, Any
from typing import List, Dict, Any
from dotenv import load_dotenv

load_dotenv()

os.makedirs("logs", exist_ok=True)
logging.basicConfig(
    filename='logs/llm_client.log',
    level=logging.DEBUG,
    format='%(asctime)s - [%(levelname)s] - %(message)s'
)
logger = logging.getLogger(__name__)

# Environment variables
NV_MISTRAL_KEY = os.environ.get("NV_MISTRAL_KEY")
NV_QWEN_KEY = os.environ.get("NV_QWEN_KEY")

NVIDIA_API_BASE = "https://integrate.api.nvidia.com/v1"

def _parse_markdown_json(text: str) -> str:
    """Fallback logic to parse malformed Markdown JSON."""
    lines = text.split('\n')
    extracted = {}
    for line in lines:
        m = re.search(r'\*\s*`?([a-zA-Z0-9_]+)`?:\s*(.*)', line)
        if m:
            k = m.group(1)
            v_str = m.group(2).strip()
            v_str = re.sub(r'\]\s*\(.*?\)$', ']', v_str)
            try:
                if v_str.startswith('[') and v_str.endswith(']'):
                    extracted[k] = json.loads(v_str)
                elif v_str.startswith('"') and v_str.endswith('"'):
                    extracted[k] = json.loads(v_str)
                else:
                    extracted[k] = v_str
            except:
                extracted[k] = v_str
    if extracted:
        return json.dumps(extracted)
    return text

def _extract_json(text: str) -> str:
    text = text.strip()
    # Strip markdown block if present
    if text.startswith("```json"):
        text = text[7:]
    if text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    start = text.find('{')
    end = text.rfind('}')
    
    if start != -1 and end != -1 and end > start:
        return text[start:end+1]
        
    salvaged = _parse_markdown_json(text)
    if salvaged != text:
        return salvaged
        
    return text



def _call_mistral(messages: list, temperature: float, is_json: bool) -> str:
    if not NV_MISTRAL_KEY:
        raise ValueError("NV_MISTRAL_KEY missing.")
        
    if is_json:
        messages = list(messages)
        messages[0]["content"] += "\n\nYou MUST return valid JSON format."

    headers = {
      "Authorization": f"Bearer {NV_MISTRAL_KEY}",
      "Accept": "application/json"
    }
    payload = {
      "model": "mistralai/mistral-medium-3.5-128b",
      "messages": messages,
      "max_tokens": 16384,
      "temperature": temperature,
      "top_p": 1.00,
      "stream": False
    }
    logger.debug(f"[Mistral Request] Payload: {json.dumps(payload)}")
    resp = requests.post(f"{NVIDIA_API_BASE}/chat/completions", headers=headers, json=payload, timeout=300)
    try:
        resp.raise_for_status()
    except Exception as e:
        logger.error(f"[Mistral Error] Status: {resp.status_code}, Body: {resp.text}")
        raise
    message = resp.json()["choices"][0]["message"]
    content = (message.get("content") or "").strip()
    logger.debug(f"[Mistral Response] Content: {content}")
    return content

def _call_qwen(messages: list, temperature: float, is_json: bool) -> str:
    if not NV_QWEN_KEY:
        raise ValueError("NV_QWEN_KEY missing.")
        
    if is_json:
        messages = list(messages)
        messages[0]["content"] += "\n\nYou MUST return valid JSON format."

    headers = {
      "Authorization": f"Bearer {NV_QWEN_KEY}",
      "Accept": "application/json"
    }
    payload = {
      "model": "qwen/qwen3.5-397b-a17b",
      "messages": messages,
      "max_tokens": 16384,
      "temperature": temperature,
      "top_p": 0.95,
      "top_k": 20,
      "presence_penalty": 0,
      "repetition_penalty": 1,
      "stream": False
    }
    logger.debug(f"[Qwen Request] Payload: {json.dumps(payload)}")
    resp = requests.post(f"{NVIDIA_API_BASE}/chat/completions", headers=headers, json=payload, timeout=300)
    try:
        resp.raise_for_status()
    except Exception as e:
        logger.error(f"[Qwen Error] Status: {resp.status_code}, Body: {resp.text}")
        raise
    message = resp.json()["choices"][0]["message"]
    content = (message.get("content") or "").strip()
    logger.debug(f"[Qwen Response] Content: {content}")
    return content

def _call_llm(messages: list, temperature: float, is_json: bool, model_alias: str) -> str:
    # Retry logic
    max_retries = 5
    for attempt in range(max_retries + 1):
        try:
            if model_alias == "mistral":
                return _call_mistral(messages, temperature, is_json)
            elif model_alias == "qwen":
                return _call_qwen(messages, temperature, is_json)
            else:
                raise ValueError(f"Unknown model alias: {model_alias}")
                
        except Exception as e:
            if attempt < max_retries:
                error_str = str(e)
                if "429" in error_str or "Too Many Requests" in error_str:
                    wait_time = 15 * (attempt + 1)
                    logger.warning(f"Rate Limit (429) hit with {model_alias}. Sleeping for {wait_time}s...")
                    print(f"Rate Limit (429) hit with {model_alias}. Sleeping for {wait_time}s...")
                else:
                    wait_time = 2 ** attempt
                    logger.warning(f"API Error with {model_alias} ({e}). Retrying in {wait_time}s...")
                    print(f"API Error with {model_alias} ({e}). Retrying in {wait_time}s...")
                
                time.sleep(wait_time)
                continue
            logger.error(f"Max retries reached for {model_alias}. Final error: {e}")
            raise

def generate_json(messages: list, temperature: float = 0.3, model_alias: str = "qwen") -> Dict[Any, Any]:
    """Generates JSON output using the specified model."""
    raw_text = None
    try:
        raw_text = _call_llm(messages, temperature, is_json=True, model_alias=model_alias)
        clean_text = _extract_json(raw_text)
        return json.loads(clean_text)
    except (json.JSONDecodeError, ValueError) as e:
        logger.warning(f"JSON parsing failed on first attempt. Error: {e}")
        logger.debug(f"Raw text that failed parsing: {repr(raw_text)}")
        print(f"JSON parsing failed on first attempt. Retrying... Error: {e}")
        try:
            # Add an extra strict warning message on retry
            retry_messages = list(messages)
            retry_messages.append({"role": "user", "content": "Your previous response was invalid JSON. Return ONLY a valid JSON object matching the requested schema. No code blocks, no explanations."})
            raw_text = _call_llm(retry_messages, temperature, is_json=True, model_alias=model_alias)
            clean_text = _extract_json(raw_text)
            parsed = json.loads(clean_text)
            logger.info("JSON parsing succeeded on retry.")
            return parsed
        except Exception as retry_e:
            logger.error(f"Failed to get valid JSON from {model_alias} after retry: {retry_e}")
            raise Exception(f"Failed to get valid JSON from {model_alias} after retry: {retry_e}")

def chat_plain_text(messages: list, temperature: float = 0.5, model_alias: str = "mistral") -> str:
    """Generates plain text output using the specified model."""
    return _call_llm(messages, temperature, is_json=False, model_alias=model_alias)

# Compatibility Alias for code expecting chat_with_retry
chat_with_retry = generate_json
