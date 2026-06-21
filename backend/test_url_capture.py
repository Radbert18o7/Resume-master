from url_capture import capture_job_from_url
import json

url = "https://www.ycombinator.com/jobs"

try:
    result = capture_job_from_url(url)
    print(json.dumps(result, indent=2))
except Exception as e:
    print(f"Failed: {e}")
