
    let allJobs = [];
    let hasProfile = false;

    // Check profile
    fetch('/api/profile/data')
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success' && data.profiles && Object.keys(data.profiles).length > 0) {
                hasProfile = true;
                const sel = document.getElementById('jobProfileSelect');
                sel.innerHTML = '';
                Object.keys(data.profiles).forEach(p => {
                    const opt = document.createElement('option');
                    opt.value = p;
                    opt.innerText = p;
                    sel.appendChild(opt);
                });
            } else {
                document.getElementById('profileWarning').style.display = 'inline';
            }
            updateTailorButton();
        });

    // Load jobs
    fetch('/api/jobs')
        .then(res => res.json())
        .then(jobs => {
            allJobs = jobs;
            renderTable(jobs);
        });

    function renderTable(jobs) {
        const tbody = document.getElementById('jobsBody');
        tbody.innerHTML = '';
        jobs.forEach(job => {
            const tr = document.createElement('tr');
            tr.onclick = (e) => {
                if (e.target.tagName !== 'INPUT' && e.target.tagName !== 'SELECT') {
                    showPreview(job);
                }
            };
            
            const statuses = ['new', 'captured', 'tailored', 'applied', 'interview_scheduled', 'interview_completed', 'offer', 'rejected', 'withdrawn'];
            const statusOptions = statuses.map(s => `<option value="${s}" ${job.status === s ? 'selected' : ''}>${s}</option>`).join('');

            tr.innerHTML = `
                <td><input type="checkbox" class="job-cb" value="${job.job_id}"></td>
                <td>${job.title}</td>
                <td>${job.company}</td>
                <td>${job.location || ''}</td>
                <td>${job.posted_date || job.captured_at.substring(0, 10)}</td>
                <td>
                    <select class="status-select" data-id="${job.job_id}" style="width: 100%; margin: 0; padding: 4px;">
                        ${statusOptions}
                    </select>
                </td>
            `;
            tbody.appendChild(tr);
        });

        document.querySelectorAll('.job-cb').forEach(cb => {
            cb.addEventListener('change', updateTailorButton);
        });

        document.querySelectorAll('.status-select').forEach(sel => {
            sel.addEventListener('change', async (e) => {
                const jid = e.target.getAttribute('data-id');
                const newStatus = e.target.value;
                try {
                    await fetch(`/api/jobs/${jid}/status`, {
                        method: 'PATCH',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({status: newStatus})
                    });
                } catch(err) {
                    console.error("Failed to update status", err);
                }
            });
        });
    }

    document.getElementById('searchInput').addEventListener('input', (e) => {
        const term = e.target.value.toLowerCase();
        const filtered = allJobs.filter(j => 
            j.title.toLowerCase().includes(term) || 
            j.company.toLowerCase().includes(term)
        );
        renderTable(filtered);
    });

    document.getElementById('selectAll').addEventListener('change', (e) => {
        const checked = e.target.checked;
        document.querySelectorAll('.job-cb').forEach(cb => {
            cb.checked = checked;
        });
        updateTailorButton();
    });

    function updateTailorButton() {
        const count = document.querySelectorAll('.job-cb:checked').length;
        const btn = document.getElementById('tailorBtn');
        btn.innerText = \`Tailor Selected (\${count})\`;
        btn.disabled = count === 0 || !hasProfile;
    }

    function showPreview(job) {
        document.getElementById('previewTitle').innerText = job.title;
        document.getElementById('previewCompany').innerText = job.company;
        document.getElementById('previewLocation').innerText = job.location || '';
        document.getElementById('previewDesc').innerText = job.description_clean || job.description_raw;
        document.getElementById('previewPanel').classList.remove('hidden');
        
        // Auto-select profile based on title match
        const sel = document.getElementById('jobProfileSelect');
        if (sel.options.length > 0) {
            let bestMatch = '';
            for (let i=0; i<sel.options.length; i++) {
                const optName = sel.options[i].value.toLowerCase();
                const titleParts = job.title.toLowerCase().split(' ');
                for (const part of titleParts) {
                    if (optName.includes(part) && part.length > 2) {
                        bestMatch = sel.options[i].value;
                        break;
                    }
                }
                if (bestMatch) break;
            }
            if (bestMatch) {
                sel.value = bestMatch;
            }
        }
    }

    document.getElementById('tailorBtn').addEventListener('click', async () => {
        const selectedIds = Array.from(document.querySelectorAll('.job-cb:checked')).map(cb => cb.value);
        if (selectedIds.length === 0) return;

        // POST to tailor API
        const btn = document.getElementById('tailorBtn');
        btn.disabled = true;
        btn.innerText = 'Tailoring... Please wait.';

        try {
            const profileName = document.getElementById('jobProfileSelect').value || 'default';
            const response = await fetch('/api/tailor', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ job_ids: selectedIds, profile_name: profileName })
            });

            if (response.ok) {
                const data = await response.json();
                sessionStorage.setItem('tailorResults', JSON.stringify(data.results));
                window.location.href = '/tailor/results';
            } else {
                const err = await response.text();
                alert('Error: ' + err);
                updateTailorButton();
            }
        } catch (e) {
            alert('Error: ' + e.message);
            updateTailorButton();
        }
    });
