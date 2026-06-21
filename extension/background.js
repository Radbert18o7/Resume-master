// Setup alarm for retry mechanism
chrome.alarms.create("retryQueue", { periodInMinutes: 2 });

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "retryQueue") {
    processQueue();
  }
});

async function getBackendUrl() {
  return new Promise((resolve) => {
    chrome.storage.local.get(['backendUrl'], (result) => {
      let url = result.backendUrl || 'http://localhost:8000';
      // Strip trailing slash to prevent double-slash 404s (e.g. //api/jobs)
      resolve(url.replace(/\/$/, ''));
    });
  });
}

async function getToken() {
  const backendUrl = await getBackendUrl();
  return new Promise((resolve) => {
    chrome.cookies.get({ url: backendUrl, name: 'supabase_token' }, (cookie) => {
      if (cookie && cookie.value) {
        resolve(cookie.value);
      } else {
        // Fallbacks for local dev just in case
        chrome.cookies.get({ url: 'http://localhost:8000', name: 'supabase_token' }, (cookie2) => {
          if (cookie2 && cookie2.value) {
            resolve(cookie2.value);
          } else {
            chrome.cookies.get({ url: 'http://127.0.0.1:8000', name: 'supabase_token' }, (cookie3) => {
              resolve(cookie3 ? cookie3.value : null);
            });
          }
        });
      }
    });
  });
}

async function sendToBackend(jobData) {
  const backendUrl = await getBackendUrl();
  const token = await getToken();
  
  const headers = {
    'Content-Type': 'application/json',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  try {
    const response = await fetch(`${backendUrl}/api/jobs`, {
      method: 'POST',
      headers: headers,
      body: JSON.stringify(jobData)
    });
    
    if (response.ok) {
      return { success: true };
    } else {
      const errorText = await response.text();
      let errorMsg = `Status ${response.status}: ${errorText}`;
      try {
        const errJson = JSON.parse(errorText);
        if (errJson.detail) {
          errorMsg = errJson.detail;
        }
      } catch (e) {}
      return { success: false, error: errorMsg };
    }
  } catch (error) {
    return { success: false, error: error.message };
  }
}

async function processQueue() {
  chrome.storage.local.get(['jobQueue'], async (result) => {
    const queue = result.jobQueue || [];
    if (queue.length === 0) return;
    
    console.log(`Processing ${queue.length} queued jobs...`);
    const newQueue = [];
    
    for (const job of queue) {
      const result = await sendToBackend(job);
      if (!result.success) {
        newQueue.push(job); // keep in queue if failed
      }
    }
    
    chrome.storage.local.set({ jobQueue: newQueue });
  });
}

chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
  if (request.action === "send_to_backend") {
    sendToBackend(request.data).then(result => {
      if (result.success) {
        sendResponse(result);
      } else {
        // Queue it
        chrome.storage.local.get(['jobQueue'], (storageResult) => {
          const queue = storageResult.jobQueue || [];
          queue.push(request.data);
          chrome.storage.local.set({ jobQueue: queue });
        });
        
        sendResponse({ 
          success: true, 
          queued: true, 
          message: 'Backend unreachable. Job queued for retry.' 
        });
      }
    });
    return true; // async response
  }
  
  if (request.action === "generic_extract_fallback") {
    // Enrich payload: if the URL has a job ID param (e.g. LinkedIn's currentJobId),
    // construct a cleaner direct job URL so the AI has a perfect anchor.
    const payload = { ...request.payload };
    try {
      const parsedUrl = new URL(payload.url || "");
      // Universal: look for common job ID params used across major boards
      const jobIdParam = parsedUrl.searchParams.get("currentJobId")   // LinkedIn
                      || parsedUrl.searchParams.get("jobId")           // Indeed, others
                      || parsedUrl.searchParams.get("job_id");
      if (jobIdParam) {
        payload.direct_job_url = `${parsedUrl.origin}/jobs/view/${jobIdParam}/`;
        console.log("BACKGROUND: Enriched with direct job URL:", payload.direct_job_url);
      }
    } catch(e) {}

    // Call backend /api/extract
    getBackendUrl().then(backendUrl => {
      fetch(`${backendUrl}/api/extract`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      })
      .then(res => res.json())
      .then(data => sendResponse({ success: true, data }))
      .catch(err => sendResponse({ success: false, error: err.message }));
    });
    return true; // async response
  }
});
