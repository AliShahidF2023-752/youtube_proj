/* ============================================================
   AI YouTube Automation — Admin Panel JavaScript
   ============================================================ */

const API = '/api';
let currentSection = 'dashboard';

// ─── Navigation ──────────────────────────────────────────
document.querySelectorAll('.nav-item').forEach(item => {
    item.addEventListener('click', () => {
        const section = item.dataset.section;
        if (section) switchSection(section);
    });
});

function switchSection(name) {
    document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));
    document.querySelectorAll('.section').forEach(s => s.classList.remove('active'));

    const navItem = document.querySelector(`.nav-item[data-section="${name}"]`);
    const section = document.getElementById(`section-${name}`);

    if (navItem) navItem.classList.add('active');
    if (section) section.classList.add('active');

    currentSection = name;
    loadSectionData(name);
}

function loadSectionData(name) {
    switch (name) {
        case 'dashboard': loadDashboard(); break;
        case 'sources': loadSources(); break;
        case 'scripts': loadScripts(); break;
        case 'videos': loadVideos(); break;
        case 'channels': loadChannels(); break;
        case 'logs': loadLogs(); break;
    }
}

// ─── Dashboard ───────────────────────────────────────────
async function loadDashboard() {
    try {
        const res = await fetch(`${API}/dashboard`);
        const data = await res.json();
        const s = data.stats;

        setStatValue('stat-articles', s.total_articles);
        setStatValue('stat-unprocessed', s.unprocessed_articles);
        setStatValue('stat-scripts', s.total_scripts);
        setStatValue('stat-videos', s.total_videos);
        setStatValue('stat-done', s.videos_done);
        setStatValue('stat-errors', s.videos_error);
        setStatValue('stat-sources', s.total_sources);
        setStatValue('stat-uploads', s.total_uploads);

        // Recent videos
        const tbody = document.getElementById('recent-videos-body');
        if (tbody) {
            tbody.innerHTML = data.recent_videos.map(v => `
                <tr>
                    <td>${v.id}</td>
                    <td>${v.channel_id}</td>
                    <td><span class="status status-${v.status}">${v.status}</span></td>
                    <td>
                        <div class="progress-bar" style="width:100px">
                            <div class="fill" style="width:${(v.progress * 100).toFixed(0)}%"></div>
                        </div>
                    </td>
                    <td>${formatDate(v.created_at)}</td>
                </tr>
            `).join('') || '<tr><td colspan="5" style="text-align:center;color:var(--text-muted)">No videos yet</td></tr>';
        }
    } catch (e) {
        console.error('Failed to load dashboard:', e);
    }
}

function setStatValue(id, value) {
    const el = document.getElementById(id);
    if (el) el.textContent = value ?? 0;
}

// ─── Sources ─────────────────────────────────────────────
async function loadSources() {
    try {
        const res = await fetch(`${API}/sources`);
        const data = await res.json();
        const tbody = document.getElementById('sources-body');
        if (!tbody) return;

        tbody.innerHTML = data.sources.map(s => `
            <tr>
                <td>${s.name}</td>
                <td style="max-width:300px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">
                    <a href="${s.url}" target="_blank" style="color:var(--accent)">${s.url}</a>
                </td>
                <td><span class="status status-${s.source_type === 'rss' ? 'approved' : 'draft'}">${s.source_type}</span></td>
                <td>${s.category || '—'}</td>
                <td><span class="status status-${s.enabled ? 'done' : 'error'}">${s.enabled ? 'Active' : 'Disabled'}</span></td>
                <td>${s.article_count}</td>
                <td>
                    <button class="btn btn-sm btn-secondary" onclick="toggleSource(${s.id})">Toggle</button>
                    <button class="btn btn-sm btn-danger" onclick="deleteSource(${s.id})">Delete</button>
                </td>
            </tr>
        `).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--text-muted)">No sources configured</td></tr>';
    } catch (e) {
        console.error('Failed to load sources:', e);
    }
}

async function addSource() {
    const name = document.getElementById('source-name').value.trim();
    const url = document.getElementById('source-url').value.trim();
    const type = document.getElementById('source-type').value;
    const category = document.getElementById('source-category').value.trim();

    if (!name || !url) {
        showToast('Name and URL are required', 'error');
        return;
    }

    try {
        const res = await fetch(`${API}/sources`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, url, source_type: type, category: category || null }),
        });

        if (res.ok) {
            showToast('Source added successfully', 'success');
            closeModal('modal-add-source');
            document.getElementById('source-name').value = '';
            document.getElementById('source-url').value = '';
            document.getElementById('source-category').value = '';
            loadSources();
        } else {
            const err = await res.json();
            showToast(err.detail || 'Failed to add source', 'error');
        }
    } catch (e) {
        showToast('Network error', 'error');
    }
}

async function toggleSource(id) {
    try {
        await fetch(`${API}/sources/${id}/toggle`, { method: 'POST' });
        loadSources();
    } catch (e) {
        showToast('Failed to toggle source', 'error');
    }
}

async function deleteSource(id) {
    if (!confirm('Delete this source and all its articles?')) return;
    try {
        await fetch(`${API}/sources/${id}`, { method: 'DELETE' });
        showToast('Source deleted', 'success');
        loadSources();
    } catch (e) {
        showToast('Failed to delete source', 'error');
    }
}

// ─── Scripts ─────────────────────────────────────────────
async function loadScripts() {
    try {
        const res = await fetch(`${API}/scripts`);
        const data = await res.json();
        const tbody = document.getElementById('scripts-body');
        if (!tbody) return;

        tbody.innerHTML = data.scripts.map(s => `
            <tr>
                <td>${s.id}</td>
                <td style="max-width:250px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${s.title || '—'}</td>
                <td>${s.channel_id}</td>
                <td><span class="status status-${s.status}">${s.status}</span></td>
                <td>${formatDate(s.created_at)}</td>
                <td>
                    <button class="btn btn-sm btn-secondary" onclick="viewScript(${s.id})">View</button>
                    <button class="btn btn-sm btn-danger" onclick="deleteScript(${s.id})">Delete</button>
                </td>
            </tr>
        `).join('') || '<tr><td colspan="6" style="text-align:center;color:var(--text-muted)">No scripts generated</td></tr>';
    } catch (e) {
        console.error('Failed to load scripts:', e);
    }
}

async function viewScript(id) {
    try {
        const res = await fetch(`${API}/scripts/${id}`);
        const s = await res.json();

        document.getElementById('script-detail-content').innerHTML = `
            <div class="detail-grid" style="margin-bottom:20px">
                <div class="detail-field">
                    <label>Title</label>
                    <div class="value">${s.title || '—'}</div>
                </div>
                <div class="detail-field">
                    <label>Channel</label>
                    <div class="value">${s.channel_id}</div>
                </div>
                <div class="detail-field">
                    <label>Source Article</label>
                    <div class="value"><a href="${s.article_url || '#'}" target="_blank" style="color:var(--accent)">${s.article_title || '—'}</a></div>
                </div>
                <div class="detail-field">
                    <label>Status</label>
                    <div class="value"><span class="status status-${s.status}">${s.status}</span></div>
                </div>
            </div>
            <label style="font-size:12px;color:var(--text-muted);text-transform:uppercase;font-weight:600">Full Script</label>
            <div class="script-preview">${escapeHtml(s.full_script || 'No script content')}</div>
        `;
        openModal('modal-script-detail');
    } catch (e) {
        showToast('Failed to load script', 'error');
    }
}

async function deleteScript(id) {
    if (!confirm('Delete this script?')) return;
    try {
        await fetch(`${API}/scripts/${id}`, { method: 'DELETE' });
        showToast('Script deleted', 'success');
        loadScripts();
    } catch (e) {
        showToast('Failed to delete script', 'error');
    }
}

// ─── Videos ──────────────────────────────────────────────
async function loadVideos() {
    try {
        const res = await fetch(`${API}/videos`);
        const data = await res.json();
        const tbody = document.getElementById('videos-body');
        if (!tbody) return;

        tbody.innerHTML = data.videos.map(v => `
            <tr>
                <td>${v.id}</td>
                <td>${v.channel_id}</td>
                <td><span class="status status-${v.status}">${v.status}</span></td>
                <td>
                    <div class="progress-bar" style="width:80px;display:inline-block;vertical-align:middle">
                        <div class="fill" style="width:${(v.progress * 100).toFixed(0)}%"></div>
                    </div>
                    <span style="font-size:12px;margin-left:6px">${(v.progress * 100).toFixed(0)}%</span>
                </td>
                <td>${v.error_message ? '<span style="color:var(--error)">' + v.error_message.substring(0, 40) + '</span>' : '—'}</td>
                <td>${formatDate(v.created_at)}</td>
                <td>
                    ${v.final_video_path ? '<button class="btn btn-sm btn-primary" onclick="previewVideo(' + v.id + ')">Preview</button>' : ''}
                </td>
            </tr>
        `).join('') || '<tr><td colspan="7" style="text-align:center;color:var(--text-muted)">No videos in queue</td></tr>';
    } catch (e) {
        console.error('Failed to load videos:', e);
    }
}

function previewVideo(id) {
    window.open(`${API}/videos/${id}/preview`, '_blank');
}

// ─── Channels ────────────────────────────────────────────
async function loadChannels() {
    try {
        const res = await fetch(`${API}/channels`);
        const data = await res.json();
        const tbody = document.getElementById('channels-body');
        if (!tbody) return;

        tbody.innerHTML = data.channels.map(c => `
            <tr>
                <td><strong>${c.name}</strong><br><span style="color:var(--text-muted);font-size:11px">${c.id}</span></td>
                <td>${c.voice_id}</td>
                <td>${c.voice_engine}</td>
                <td>${c.video_style}</td>
                <td><code style="font-size:12px">${c.schedule_cron}</code></td>
                <td>${c.upload_privacy}</td>
                <td><span class="status status-${c.enabled ? 'done' : 'error'}">${c.enabled ? 'Active' : 'Disabled'}</span></td>
                <td>
                    <button class="btn btn-sm btn-secondary" onclick="editChannel('${c.id}')">Edit</button>
                    <button class="btn btn-sm btn-danger" onclick="deleteChannel('${c.id}')">Delete</button>
                </td>
            </tr>
        `).join('') || '<tr><td colspan="8" style="text-align:center;color:var(--text-muted)">No channels configured</td></tr>';
    } catch (e) {
        console.error('Failed to load channels:', e);
    }
}

async function addChannel() {
    const id = document.getElementById('channel-id').value.trim();
    const name = document.getElementById('channel-name').value.trim();
    const voice_id = document.getElementById('channel-voice').value;
    const voice_engine = document.getElementById('channel-engine').value;
    const video_style = document.getElementById('channel-style').value;
    const schedule_cron = document.getElementById('channel-cron').value.trim();
    const upload_privacy = document.getElementById('channel-privacy').value;

    if (!id || !name) {
        showToast('ID and Name are required', 'error');
        return;
    }

    try {
        const res = await fetch(`${API}/channels`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id, name, voice_id, voice_engine, video_style, schedule_cron, upload_privacy }),
        });

        if (res.ok) {
            showToast('Channel created', 'success');
            closeModal('modal-add-channel');
            loadChannels();
        } else {
            const err = await res.json();
            showToast(err.detail || 'Failed to create channel', 'error');
        }
    } catch (e) {
        showToast('Network error', 'error');
    }
}

async function deleteChannel(id) {
    if (!confirm(`Delete channel "${id}"?`)) return;
    try {
        await fetch(`${API}/channels/${id}`, { method: 'DELETE' });
        showToast('Channel deleted', 'success');
        loadChannels();
    } catch (e) {
        showToast('Failed to delete channel', 'error');
    }
}

async function editChannel(id) {
    showToast('Edit modal coming soon — use the API directly for now', 'info');
}

// ─── Logs ────────────────────────────────────────────────
async function loadLogs() {
    try {
        const res = await fetch(`${API}/logs?limit=100`);
        const data = await res.json();
        const container = document.getElementById('logs-container');
        if (!container) return;

        container.innerHTML = data.logs.map(l => `
            <div class="log-entry">
                <span class="log-level log-level-${l.level}">${l.level}</span>
                <span class="log-time">${formatDate(l.created_at)}</span>
                <span style="color:var(--accent);font-size:11px;min-width:80px">${l.component || '—'}</span>
                <span class="log-message">${escapeHtml(l.message)}</span>
            </div>
        `).join('') || '<div class="empty-state"><div class="icon">📋</div><p>No logs yet</p></div>';
    } catch (e) {
        console.error('Failed to load logs:', e);
    }
}

async function clearLogs() {
    if (!confirm('Clear all system logs?')) return;
    try {
        await fetch(`${API}/logs`, { method: 'DELETE' });
        showToast('Logs cleared', 'success');
        loadLogs();
    } catch (e) {
        showToast('Failed to clear logs', 'error');
    }
}

// ─── Modals ──────────────────────────────────────────────
function openModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.classList.add('active');
}

function closeModal(id) {
    const modal = document.getElementById(id);
    if (modal) modal.classList.remove('active');
}

// Close modal on overlay click
document.querySelectorAll('.modal-overlay').forEach(m => {
    m.addEventListener('click', (e) => {
        if (e.target === m) m.classList.remove('active');
    });
});

// ─── Utilities ───────────────────────────────────────────
function formatDate(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/\n/g, '<br>');
}

function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(() => toast.remove(), 4000);
}

// ─── Auto-refresh ────────────────────────────────────────
setInterval(() => {
    if (currentSection === 'dashboard') loadDashboard();
    if (currentSection === 'videos') loadVideos();
}, 15000);

// ─── Init ────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
    switchSection('dashboard');
});
