async function sha256(message) {
  const msgBuffer = new TextEncoder().encode(message);
  const hashBuffer = await crypto.subtle.digest("SHA-256", msgBuffer);
  const hashArray = Array.from(new Uint8Array(hashBuffer));
  return hashArray.map(b => b.toString(16).padStart(2, "0")).join("");
}

function cleanText(text) {
  if (!text) return "";
  return text.replace(/\s+/g, " ").trim();
}

function expandDescription() {
  const buttons = document.querySelectorAll("button, a, span");
  for (const btn of buttons) {
    const text = (btn.innerText || "").toLowerCase();
    if (text === "show more" || text === "see more" || text === "read more" || text.includes("see more description")) {
      try {
        btn.click();
      } catch (e) {}
    }
  }
}

function getJobData() {
  expandDescription();

  // PRIMARY: Read W3C standard JSON-LD structured data that virtually every
  // job board (LinkedIn, Indeed, Glassdoor, Greenhouse, Lever, Workday, etc.)
  // embeds directly in the page. This is universal and never breaks.
  const scripts = document.querySelectorAll('script[type="application/ld+json"]');
  for (const script of scripts) {
    try {
      const data = JSON.parse(script.textContent);
      const entry = Array.isArray(data) ? data.find(d => d["@type"] === "JobPosting") : (data["@type"] === "JobPosting" ? data : null);
      if (entry) {
        const loc = entry.jobLocation;
        const address = Array.isArray(loc) ? loc[0]?.address : loc?.address;
        const location = [address?.addressLocality, address?.addressRegion, address?.addressCountry]
          .filter(Boolean).join(", ");
        console.log("EXTRACTOR: JSON-LD structured data found!", entry);
        return {
          structured: true,
          title: entry.title || "",
          company: entry.hiringOrganization?.name || "",
          location: location || entry.jobLocationType || "",
          employment_type: Array.isArray(entry.employmentType) ? entry.employmentType.join(", ") : (entry.employmentType || ""),
          salary_range: entry.baseSalary?.value?.value || "",
          description_raw: entry.description || "",
          // Still send raw description text to AI for cleaning
          raw_text: cleanText((entry.description || "").replace(/<[^>]+>/g, " "))
        };
      }
    } catch (e) {}
  }

  // FALLBACK: No JSON-LD found (obscure sites). Send the raw page text to AI.
  console.log("EXTRACTOR: No JSON-LD found, falling back to raw text.");
  let candidates = Array.from(document.querySelectorAll("article, main, div[class*='job' i], div[class*='posting' i], div[class*='description' i]"));
  if (candidates.length === 0) candidates = [document.body];

  let maxLen = 0;
  let bestText = "";
  for (const el of candidates) {
    const text = el.innerText || "";
    if (text.length > maxLen && text.length < 20000) { maxLen = text.length; bestText = text; }
    else if (text.length > maxLen && bestText === "") { maxLen = text.length; bestText = text; }
  }
  return { structured: false, raw_text: cleanText(bestText) };
}

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "extract_job") {
    (async () => {
      const url = window.location.href;
      const hostname = window.location.hostname;
      const urlHash = await sha256(url);

      let baseJob = {
        job_id: urlHash,
        url: url,
        source_site: hostname,
        captured_at: new Date().toISOString(),
        title: "",
        company: "",
        location: "",
        employment_type: "",
        seniority_level: "",
        salary_range: "",
        posted_date: "",
        description_raw: "",
        description_clean: "",
        required_skills: "",
        status: "new"
      };

      try {
        const jobData = getJobData();

        if (jobData.structured) {
          // JSON-LD path: we already have perfect structured fields.
          // Only send the description text to AI for cleaning.
          baseJob = {
            ...baseJob,
            title: jobData.title,
            company: jobData.company,
            location: jobData.location,
            employment_type: jobData.employment_type,
            salary_range: jobData.salary_range,
            description_raw: jobData.description_raw,
          };

          // Ask backend to just clean the description text, not extract fields
          const payload = {
            raw_text: jobData.raw_text || jobData.description_raw,
            url: url,
            page_title: document.title,
            clean_only: true  // hint to backend
          };

          chrome.runtime.sendMessage({ action: "generic_extract_fallback", payload }, (response) => {
            if (!chrome.runtime.lastError && response?.success && response?.data && !response.data.detail) {
              baseJob.description_clean = response.data.description_clean || jobData.raw_text;
            } else {
              baseJob.description_clean = jobData.raw_text;
            }
            console.log("EXTRACTOR (JSON-LD path):", baseJob);
            sendResponse({ success: true, data: baseJob });
          });

        } else {
          // Unstructured fallback: send everything to AI
          const payload = {
            raw_text: jobData.raw_text,
            url: url,
            page_title: document.title
          };

          chrome.runtime.sendMessage({ action: "generic_extract_fallback", payload }, (response) => {
            if (chrome.runtime.lastError) {
              baseJob.title = document.title || "Unknown Title";
              baseJob.description_raw = jobData.raw_text;
              baseJob.description_clean = jobData.raw_text;
              sendResponse({ success: true, data: baseJob });
              return;
            }

            if (response?.success && response?.data && !response.data.detail) {
              baseJob = { ...baseJob, ...response.data };
              if (!baseJob.description_clean && !baseJob.description_raw) {
                baseJob.description_raw = jobData.raw_text;
                baseJob.description_clean = jobData.raw_text;
              }
            } else {
              baseJob.title = document.title || "Unknown Title";
              baseJob.description_raw = jobData.raw_text;
              baseJob.description_clean = jobData.raw_text;
            }

            console.log("EXTRACTOR (AI fallback path):", baseJob);
            sendResponse({ success: true, data: baseJob });
          });
        }
      } catch (e) {
        console.error("Content script error:", e);
        baseJob.title = "Error: Please refresh this page";
        baseJob.description_raw = "The extension was updated. You MUST refresh this webpage (F5) before capturing!";
        baseJob.description_clean = baseJob.description_raw;
        sendResponse({ success: true, data: baseJob });
      }
    })();
    return true;
  }
});
