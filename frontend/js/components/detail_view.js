/**
 * JARVIS // PROCESS INSPECTOR
 * Provides detailed view of a single process.
 * Hardened to handle missing data and state changes.
 */
window.DetailInspector = (function() {
    let overlay = null;
    let container = null;
    let content = null;
    let activePid = null;
    let updateInterval = null;

    const TEMPLATE = `
        <div class="inspector-header">
            <div class="inspector-title">
                <div class="inspector-icon" id="insp-icon"></div>
                <div>
                    <h2 id="insp-name">PROCESS_NAME</h2>
                    <span class="badge badge-info" id="insp-pid">PID: 0000</span>
                    <span class="badge badge-dim" id="insp-user">SYSTEM</span>
                </div>
            </div>
            <div class="inspector-actions">
                <button class="btn btn-danger" id="insp-kill">TERMINATE</button>
                <button class="btn" onclick="DetailInspector.close()">CLOSE</button>
            </div>
        </div>
        
        <div class="inspector-tabs">
            <div class="tab active" data-tab="general">GENERAL</div>
            <div class="tab" data-tab="threads">THREADS</div>
            <div class="tab" data-tab="network">NETWORK</div>
        </div>

        <div class="inspector-body" id="insp-body">
            </div>
    `;

    function init() {
        createDOM();
        bindEvents();
    }

    function createDOM() {
        overlay = document.createElement('div');
        overlay.className = 'inspector-overlay';
        overlay.style.display = 'none';

        container = document.createElement('div');
        container.className = 'inspector-modal';
        container.innerHTML = TEMPLATE;

        overlay.appendChild(container);
        document.body.appendChild(overlay);

        content = document.getElementById('insp-body');
        
        // Inject styles purely for this component to ensure self-containment
        const style = document.createElement('style');
        style.innerHTML = `
            .inspector-overlay {
                position: fixed; top: 0; left: 0; right: 0; bottom: 0;
                background: rgba(0,0,0,0.8); backdrop-filter: blur(4px);
                z-index: 9000; display: flex; align-items: center; justify-content: center;
                opacity: 0; transition: opacity 0.2s; pointer-events: none;
            }
            .inspector-overlay.open {
                opacity: 1; pointer-events: auto;
            }
            .inspector-modal {
                width: 800px; max-width: 95vw; height: 80vh;
                background: var(--bg-panel); border: 1px solid var(--signal-blue-dim);
                box-shadow: 0 0 50px rgba(0,0,0,0.8);
                display: flex; flex-direction: column;
                transform: scale(0.95); transition: transform 0.2s;
            }
            .inspector-overlay.open .inspector-modal {
                transform: scale(1);
            }
            .inspector-header {
                padding: 24px; border-bottom: 1px solid var(--bg-surface);
                display: flex; justify-content: space-between; align-items: center;
            }
            .inspector-title { display: flex; gap: 16px; align-items: center; }
            .inspector-title h2 { margin: 0 0 4px 0; font-size: 20px; color: var(--text-primary); }
            .inspector-tabs {
                display: flex; border-bottom: 1px solid var(--bg-surface);
                background: var(--bg-surface);
            }
            .inspector-tabs .tab {
                padding: 12px 24px; cursor: pointer; color: var(--text-secondary);
                border-bottom: 2px solid transparent; font-size: 11px; font-weight: 700;
            }
            .inspector-tabs .tab:hover { color: var(--text-primary); background: var(--bg-hover); }
            .inspector-tabs .tab.active {
                color: var(--signal-blue); border-bottom-color: var(--signal-blue);
                background: var(--bg-panel);
            }
            .inspector-body {
                flex: 1; overflow-y: auto; padding: 24px;
                font-family: 'JetBrains Mono', monospace; font-size: 12px;
            }
            .kv-grid {
                display: grid; grid-template-columns: repeat(2, 1fr); gap: 16px;
                margin-bottom: 24px;
            }
            .kv-item {
                background: var(--bg-deep); border: 1px solid var(--bg-surface);
                padding: 12px; border-radius: 2px;
            }
            .kv-label { color: var(--text-tertiary); font-size: 10px; margin-bottom: 4px; }
            .kv-val { color: var(--text-accent); }
            .detail-table { width: 100%; border-collapse: collapse; }
            .detail-table th { text-align: left; color: var(--text-tertiary); padding: 8px; border-bottom: 1px solid var(--bg-surface); }
            .detail-table td { padding: 8px; border-bottom: 1px solid var(--bg-surface); color: var(--text-secondary); }
        `;
        document.head.appendChild(style);
    }

    function bindEvents() {
        // Close on background click
        overlay.addEventListener('click', (e) => {
            if (e.target === overlay) close();
        });

        // Tab Switching
        const tabs = container.querySelectorAll('.tab');
        tabs.forEach(tab => {
            tab.addEventListener('click', () => {
                tabs.forEach(t => t.classList.remove('active'));
                tab.classList.add('active');
                updateUI(); // Immediate re-render
            });
        });

        // Kill Process Action
        document.getElementById('insp-kill').addEventListener('click', () => {
            if (activePid) {
                if (confirm(`FORCE TERMINATE PID ${activePid}?`)) {
                    if (window.ConnectionManager) {
                        window.ConnectionManager.killProcess(activePid);
                        close();
                    } else {
                        console.error("ConnectionManager not found");
                    }
                }
            }
        });
    }

    function open(pid) {
        activePid = pid;
        
        // Initial Data Fetch
        updateUI();

        overlay.style.display = 'flex';
        // Force reflow for transition
        overlay.offsetHeight;
        overlay.classList.add('open');

        // Reset to first tab
        container.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
        container.querySelector('[data-tab="general"]').classList.add('active');

        // Start lightweight auto-refresh
        if (updateInterval) clearInterval(updateInterval);
        updateInterval = setInterval(updateUI, 1000);
    }

    function close() {
        overlay.classList.remove('open');
        setTimeout(() => {
            overlay.style.display = 'none';
        }, 200);
        if (updateInterval) clearInterval(updateInterval);
        activePid = null;
    }

    function updateUI() {
        if (!activePid || !overlay.classList.contains('open')) return;

        // 1. Source of Truth: AppState
        // We do NOT fetch here. We only read what the backend has pushed.
        const proc = window.AppState ? window.AppState.get().processes.map.get(activePid) : null;

        // 2. Handle Process Death
        if (!proc) {
            content.innerHTML = `<div style="display:flex; height:100%; align-items:center; justify-content:center; color:var(--signal-red);">
                PROCESS TERMINATED
            </div>`;
            document.getElementById('insp-kill').disabled = true;
            return;
        }

        document.getElementById('insp-kill').disabled = false;

        // 3. Update Header
        document.getElementById('insp-name').textContent = proc.name || 'Unknown';
        document.getElementById('insp-pid').textContent = `PID: ${proc.pid}`;
        document.getElementById('insp-user').textContent = proc.username || 'SYSTEM';

        // 4. Render Active Tab
        const activeTab = container.querySelector('.tab.active').dataset.tab;
        renderTabContent(activeTab, proc);
    }

    function renderTabContent(tabName, proc) {
        let html = '';
        switch(tabName) {
            case 'general':
                html = renderGeneral(proc);
                break;
            case 'threads':
                html = renderThreads(proc);
                break;
            case 'network':
                html = renderNetwork(proc);
                break;
        }
        content.innerHTML = html;
    }

    function renderGeneral(proc) {
        return `
            <div class="kv-grid">
                <div class="kv-item">
                    <div class="kv-label">COMMAND LINE</div>
                    <div class="kv-val" style="word-break: break-all">${proc.cmdline || 'N/A'}</div>
                </div>
                <div class="kv-item">
                    <div class="kv-label">EXECUTABLE PATH</div>
                    <div class="kv-val" style="word-break: break-all">${proc.exe || proc.path || 'N/A'}</div>
                </div>
                <div class="kv-item">
                    <div class="kv-label">START TIME</div>
                    <div class="kv-val">${proc.created ? new Date(proc.created * 1000).toLocaleString() : 'N/A'}</div>
                </div>
                <div class="kv-item">
                    <div class="kv-label">STATUS</div>
                    <div class="kv-val"><span class="badge badge-ok">${proc.status || 'RUNNING'}</span></div>
                </div>
                <div class="kv-item">
                    <div class="kv-label">MEMORY (RSS)</div>
                    <div class="kv-val text-blue">${formatBytes(proc.mem_rss)}</div>
                </div>
                <div class="kv-item">
                    <div class="kv-label">MEMORY %</div>
                    <div class="kv-val">${(proc.mem_percent || 0).toFixed(1)}%</div>
                </div>
                <div class="kv-item">
                    <div class="kv-label">CPU %</div>
                    <div class="kv-val">${(proc.cpu || 0).toFixed(1)}%</div>
                </div>
                <div class="kv-item">
                    <div class="kv-label">PARENT PID</div>
                    <div class="kv-val">${proc.ppid || 'N/A'}</div>
                </div>
            </div>
        `;
    }

    function renderThreads(proc) {
        // 4. Handle Missing Thread Data Safely
        // The lightweight batch usually doesn't include threads.
        if (!proc.threads || !Array.isArray(proc.threads) || proc.threads.length === 0) {
            return `<div style="padding:40px; text-align:center; color:var(--text-tertiary)">
                No detailed thread data in current snapshot.
            </div>`;
        }

        const rows = proc.threads.map(t => `
            <tr>
                <td class="cell-mono">${t.id}</td>
                <td>${t.user_time ? t.user_time.toFixed(2) + 's' : '-'}</td>
                <td>${t.system_time ? t.system_time.toFixed(2) + 's' : '-'}</td>
            </tr>
        `).join('');

        return `
            <table class="detail-table">
                <thead><tr><th>Thread ID</th><th>User Time</th><th>Kernel Time</th></tr></thead>
                <tbody>${rows}</tbody>
            </table>
        `;
    }

    function renderNetwork(proc) {
        // 4. Handle Missing Network Data Safely
        if (!proc.connections || !Array.isArray(proc.connections) || proc.connections.length === 0) {
            return `<div style="padding:40px; text-align:center; color:var(--text-tertiary)">
                No active network connections in current snapshot.
            </div>`;
        }

        const rows = proc.connections.map(c => `
            <tr>
                <td>${c.type || 'TCP'}</td>
                <td class="cell-mono">${c.laddr || '-'}</td>
                <td class="cell-mono">${c.raddr || '-'}</td>
                <td><span class="badge ${c.status === 'ESTABLISHED' ? 'badge-ok' : 'badge-warn'}">${c.status}</span></td>
            </tr>
        `).join('');

        return `
            <table class="detail-table">
                <thead><tr><th>Proto</th><th>Local Address</th><th>Remote Address</th><th>State</th></tr></thead>
                <tbody>${rows}</tbody>
            </table>
        `;
    }

    function formatBytes(bytes) {
        if (!bytes || bytes === 0) return '0 B';
        const k = 1024;
        const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
    }

    return {
        init,
        open,
        close
    };
})();

document.addEventListener('DOMContentLoaded', () => {
    DetailInspector.init();
    
    // Global Event Delegation for opening the inspector from any process list
    document.addEventListener('click', (e) => {
        // Find closest TR (for table) or generic container (for virtual scroll)
        const row = e.target.closest('tr') || e.target.closest('.process-row');
        
        if (row && !e.target.classList.contains('btn') && !e.target.closest('.btn')) {
            // Try to find PID cell
            const pidCell = row.querySelector('.cell-mono') || row.querySelector('[data-pid]');
            let pid = null;
            
            if (pidCell) {
                pid = parseInt(pidCell.innerText || pidCell.dataset.pid);
            } else if (row.dataset.pid) {
                pid = parseInt(row.dataset.pid);
            }

            if (pid) {
                DetailInspector.open(pid);
            }
        }
    });
});