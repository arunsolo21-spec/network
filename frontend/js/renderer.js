/**
 * JARVIS // UI RENDERING ENGINE
 * Manages DOM updates, real-time charting, and view switching.
 * Hardened to handle partial, missing, or malformed data gracefully.
 */
window.Renderer = (function() {
    
    // --- CACHE & CONFIG ---
    const DOM = {
        views: {},
        navItems: [],
        charts: {},
        tables: { 
            process: null, 
            dashboardProcess: null, 
            inventory: null 
        },
        grids: {
            hardware: null,
            storage: null
        },
        status: { 
            dot: null, 
            text: null, 
            time: null, 
            threads: null 
        },
        terminal: null
    };

    const VIRTUAL_CONFIG = {
        rowHeight: 32,
        buffer: 10
    };

    function init() {
        cacheDOM();
        bindEvents();
        initCharts();
        startClock();
        initVirtualScroll();
        
        // --- DATA SUBSCRIPTIONS ---
        if (window.AppState) {
            // 1. Vitals (Charts & Header)
            AppState.subscribe('vitals', (data) => {
                if (data) renderVitals(data);
            });
            
            // 2. Processes (List & Dashboard Widget)
            AppState.subscribe('processes', (data) => {
                if (!data) return;
                // Always update the dashboard widget
                renderTopConsumers(data);
                // Only do heavy render if visible
                if (AppState.get().ui.currentView === 'processes') {
                    renderProcessesVirtual(data);
                }
            });
            
            // 3. Inventory
            AppState.subscribe('inventory', (data) => {
                if (data) renderInventory(data);
            });
            
            // 4. Storage (Disks & Large Files)
            AppState.subscribe('storage', (data) => {
                if (data) renderStorage(data);
            });
            
            // 5. Hardware (Tree View)
            AppState.subscribe('hardware', (data) => {
                if (data) renderHardware(data);
            });
            
            // 6. Meta & Connection
            AppState.subscribe('meta', (data) => {
                if (data) renderMeta(data);
            });
            AppState.subscribe('connection', (data) => {
                if (data !== undefined) renderConnectionState(data);
            });

            // 7. Network (Traffic Map) [FIXED]
            AppState.subscribe('network', (data) => {
                // Only render if the view is active to save performance
                if (AppState.get().ui.currentView === 'network' && data) {
                    renderNetwork(data);
                }
            });
        }
    }

    function cacheDOM() {
        DOM.views = {
            dashboard: document.getElementById('view-dashboard'),
            processes: document.getElementById('view-processes'),
            network: document.getElementById('view-network'),
            inventory: document.getElementById('view-inventory'),
            storage: document.getElementById('view-storage'),
            system: document.getElementById('view-system'),
            performance: document.getElementById('view-performance')
        };

        DOM.navItems = document.querySelectorAll('.nav-item');
        DOM.status.dot = document.getElementById('connection-dot');
        DOM.status.text = document.getElementById('connection-text');
        DOM.status.time = document.getElementById('server-time');
        DOM.status.threads = document.getElementById('sys-status-threads');
        DOM.terminal = document.getElementById('terminal-log');
        
        // Tables & Grids
        DOM.tables.process = document.getElementById('proc-table-body');
        DOM.tables.dashboardProcess = document.getElementById('dash-proc-table');
        DOM.tables.inventory = document.getElementById('inventory-table-body');
        DOM.grids.hardware = document.getElementById('hardware-grid');
        DOM.grids.storage = document.getElementById('storage-grid');
        
        // Map Chart Canvases
        ['chart-cpu', 'chart-mem', 'chart-net', 'chart-cpu-history', 'chart-mem-history', 'chart-disk-history', 'chart-network-history'].forEach(id => {
            const canvas = document.getElementById(id);
            if (canvas) {
                DOM.charts[id] = {
                    canvas: canvas,
                    ctx: canvas.getContext('2d'),
                    color: getComputedStyle(canvas).getPropertyValue('--chart-color') || '#0A84FF'
                };
            }
        });
    }

    function bindEvents() {
        // Navigation View Switching
        DOM.navItems.forEach(item => {
            item.addEventListener('click', () => {
                const viewId = item.getAttribute('data-view');
                if (viewId) switchView(viewId);
            });
        });
        
        // Security Actions (Process Killing)
        document.addEventListener('click', (e) => {
            if (e.target && e.target.classList.contains('kill-process')) {
                const pid = parseInt(e.target.dataset.pid);
                if (pid && confirm(`FORCE TERMINATION OF PID ${pid}?`)) {
                    if (window.ConnectionManager) {
                        ConnectionManager.killProcess(pid);
                    }
                }
            }
        });
        
        // Responsive Charts
        let resizeTimeout;
        window.addEventListener('resize', () => {
            clearTimeout(resizeTimeout);
            resizeTimeout = setTimeout(() => {
                Object.values(DOM.charts).forEach(chart => {
                    if (window.ChartEngine) ChartEngine.resize(chart);
                });
            }, 100);
        });
    }

    function switchView(viewId) {
        // 1. Hide all views
        Object.values(DOM.views).forEach(el => {
            if (el) { el.classList.remove('active'); el.style.display = 'none'; }
        });
        DOM.navItems.forEach(el => el.classList.remove('active'));

        // 2. Show target view
        const target = DOM.views[viewId];
        const nav = document.querySelector(`.nav-item[data-view="${viewId}"]`);

        if (target) {
            target.style.display = 'block';
            setTimeout(() => target.classList.add('active'), 10);
        }
        if (nav) nav.classList.add('active');
        
        // 3. Update State & Force Render from Cache
        if (window.AppState) {
            const state = AppState.get();
            state.ui.currentView = viewId;
            
            try {
                if(viewId === 'processes' && state.processes) renderProcessesVirtual(state.processes);
                if(viewId === 'inventory' && state.inventory) renderInventory(state.inventory);
                if(viewId === 'storage' && state.storage) renderStorage(state.storage);
                if(viewId === 'system' && state.hardware) renderHardware(state.hardware.tree || {});
                
                // [FIX] Force render network view when switching to it
                if(viewId === 'network' && state.network) renderNetwork(state.network);
                
                if(viewId === 'performance') {
                    setTimeout(() => window.dispatchEvent(new Event('resize')), 50);
                }
            } catch (e) {
                console.warn("View render warning:", e);
            }
        }
    }

    function updateStatus(text, className) {
        if (DOM.status.text) DOM.status.text.innerText = text || 'UNKNOWN';
        if (DOM.status.dot) DOM.status.dot.className = `status-dot ${className || ''}`;
    }

    function startClock() {
        setInterval(() => {
            if (DOM.status.time) {
                DOM.status.time.innerText = new Date().toISOString().split('T')[1].split('.')[0] + ' UTC';
            }
        }, 1000);
    }

    function log(source, message) {
        if (DOM.terminal) {
            const time = new Date().toLocaleTimeString();
            DOM.terminal.innerText = `[${time}] ${source}: ${message || ''}`;
            DOM.terminal.classList.remove('terminal-line');
            void DOM.terminal.offsetWidth; 
            DOM.terminal.classList.add('terminal-line');
        }
    }

    // --- CHARTING ENGINE ---

    function initCharts() {
        if (!window.ChartEngine) return;
        
        const chartIds = [
            'chart-cpu', 'chart-mem', 'chart-net', 
            'chart-cpu-history', 'chart-mem-history', 
            'chart-disk-history', 'chart-network-history'
        ];
        
        chartIds.forEach(id => {
            const chartObj = ChartEngine.register(id);
            if (chartObj) {
                DOM.charts[id] = chartObj;
                ChartEngine.resize(chartObj); 
            }
        });
    }

    // --- DOM RENDERERS ---

    function renderVitals(vitals) {
        if (!vitals) return;

        setText('dash-cpu-val', `${Math.round(vitals.cpu || 0)}%`);
        setText('dash-mem-val', `${Math.round(vitals.memory || 0)}%`);
        setText('dash-disk-val', `${Math.round(vitals.disk || 0)}%`);
        setText('dash-cpu-freq', `${(vitals.cpu_freq || 0).toFixed(2)} GHz`);
        setText('sys-status-uptime', `UPTIME: ${formatUptime(vitals.uptime || 0)}`);
        
        if (DOM.status.threads) {
            DOM.status.threads.innerText = vitals.threads || '--';
        }

        setStyle('dash-mem-bar', 'width', `${vitals.memory || 0}%`);
        setStyle('dash-disk-bar', 'width', `${vitals.disk || 0}%`);

        if (vitals.network) {
            setText('dash-net-up', formatBytes(vitals.network.up || 0) + '/s');
            setText('dash-net-down', formatBytes(vitals.network.down || 0) + '/s');
        }

        if (window.AppState && window.ChartEngine) {
            const history = AppState.get().history;
            if (history) {
                const draw = ChartEngine.draw;
                const cpuHist = (history.cpu || []).slice(-30);
                const memHist = (history.memory || []).slice(-30);
                const netHist = (history.network || []).slice(-30).map(n => Math.min((n || 0)/1024/1024, 100));

                if (DOM.charts['chart-cpu']) draw(DOM.charts['chart-cpu'], cpuHist, 'rgb(10, 132, 255)');
                if (DOM.charts['chart-mem']) draw(DOM.charts['chart-mem'], memHist, 'rgb(50, 215, 75)');
                if (DOM.charts['chart-net']) draw(DOM.charts['chart-net'], netHist, 'rgb(191, 90, 242)');

                if (AppState.get().ui.currentView === 'performance') {
                    if (DOM.charts['chart-cpu-history']) draw(DOM.charts['chart-cpu-history'], history.cpu || [], 'rgb(10, 132, 255)');
                    if (DOM.charts['chart-mem-history']) draw(DOM.charts['chart-mem-history'], history.memory || [], 'rgb(50, 215, 75)');
                    if (DOM.charts['chart-disk-history']) draw(DOM.charts['chart-disk-history'], history.disk || [], 'rgb(255, 214, 10)');
                    if (DOM.charts['chart-network-history']) draw(DOM.charts['chart-network-history'], (history.network || []).map(n => Math.min((n || 0)/1024, 100)), 'rgb(191, 90, 242)');
                }
            }
        }
    }
    
    // [FIX] Renders the Traffic Map with Interface Cards and Connection Table
    function renderNetwork(data) {
        const view = DOM.views.network;
        if (!view) return;

        // 1. Initialize Layout (if first run)
        if (!view.querySelector('.network-layout')) {
            view.innerHTML = `
                <div class="view-header">
                    <div class="view-title">
                        <h1>Traffic Map</h1>
                        <span>Active Connections</span>
                    </div>
                </div>
                <div class="network-layout" style="display:flex; flex-direction:column; gap:16px; height:calc(100% - 80px);">
                    <div id="net-interfaces" style="display:grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap:16px;"></div>
                    <div class="card" style="flex:1; overflow:hidden;">
                        <div class="card-label">Connection Matrix (Established)</div>
                        <div class="table-container">
                            <table class="data-table">
                                <thead><tr><th>Proto</th><th>Local</th><th>Remote</th><th>PID</th><th>Status</th></tr></thead>
                                <tbody id="net-conn-body"></tbody>
                            </table>
                        </div>
                    </div>
                </div>
            `;
        }

        // 2. Render Interfaces
        const intContainer = view.querySelector('#net-interfaces');
        if (intContainer && data.interfaces && Array.isArray(data.interfaces)) {
            intContainer.innerHTML = data.interfaces.map(iface => `
                <div class="card">
                    <div class="card-label">${iface.name}</div>
                    <div class="metric-value" style="font-size:20px;">${iface.ip || 'N/A'}</div>
                    <div class="metric-sub">${iface.speed > 0 ? iface.speed + ' Mb/s' : 'Virtual/Loopback'}</div>
                </div>
            `).join('');
        }

        // 3. Render Connections
        const connBody = view.querySelector('#net-conn-body');
        if (connBody && data.connections && Array.isArray(data.connections)) {
            connBody.innerHTML = data.connections.map(c => `
                <tr>
                    <td><span class="badge badge-info">${c.type}</span></td>
                    <td class="cell-mono">${c.laddr}</td>
                    <td class="cell-mono">${c.raddr}</td>
                    <td class="cell-dim">${c.pid || '-'}</td>
                    <td><span class="badge badge-ok">${c.status}</span></td>
                </tr>
            `).join('');
        }
    }

    function renderTopConsumers(processData) {
        if (!DOM.tables.dashboardProcess || !processData || !processData.list) return;
        
        const top5 = [...processData.list]
            .sort((a, b) => (b.cpu || 0) - (a.cpu || 0))
            .slice(0, 5);
            
        DOM.tables.dashboardProcess.innerHTML = top5.map(p => `
            <tr>
                <td class="cell-mono">${p.pid || '?'}</td>
                <td class="text-truncate" style="max-width: 120px;">${p.name || 'Unknown'}</td>
                <td class="text-right cell-mono ${(p.cpu || 0) > 50 ? 'text-red' : 'text-blue'}">${(p.cpu || 0).toFixed(1)}%</td>
            </tr>
        `).join('');
    }

    function initVirtualScroll() {
        const container = document.querySelector('#view-processes .table-container');
        if (container) {
            container.style.overflowY = 'auto';
            container.style.height = 'calc(100vh - 200px)';
            container.addEventListener('scroll', () => {
                if (AppState.get().ui.currentView === 'processes') {
                    renderProcessesVirtual(AppState.get().processes);
                }
            });
        }
    }

    function renderProcessesVirtual(processData) {
        if (!DOM.tables.process || !processData || !processData.list) return;
        
        const list = processData.list;
        if (!Array.isArray(list)) return;

        const container = document.querySelector('#view-processes .table-container');
        const scrollTop = container ? container.scrollTop : 0;
        const containerHeight = container ? container.clientHeight : 600;

        const startIndex = Math.max(0, Math.floor(scrollTop / VIRTUAL_CONFIG.rowHeight) - VIRTUAL_CONFIG.buffer);
        const endIndex = Math.min(list.length, startIndex + Math.ceil(containerHeight / VIRTUAL_CONFIG.rowHeight) + (VIRTUAL_CONFIG.buffer * 2));

        DOM.tables.process.innerHTML = '';
        
        const topSpacer = document.createElement('tr');
        topSpacer.style.height = `${startIndex * VIRTUAL_CONFIG.rowHeight}px`;
        DOM.tables.process.appendChild(topSpacer);

        const fragment = document.createDocumentFragment();
        for (let i = startIndex; i < endIndex; i++) {
            const p = list[i];
            if (!p) continue;

            const tr = document.createElement('tr');
            tr.style.height = `${VIRTUAL_CONFIG.rowHeight}px`;
            
            const cpuVal = p.cpu || 0;
            const memPct = p.mem_percent || 0;
            const memRss = p.mem_rss || 0;

            tr.innerHTML = `
                <td class="cell-mono">${p.pid || '?'}</td>
                <td class="text-truncate" style="max-width: 200px;">${p.name || 'Unknown'}</td>
                <td class="cell-dim">${p.username || 'SYSTEM'}</td>
                <td class="text-right cell-mono ${cpuVal > 50 ? 'text-red' : ''}">${cpuVal.toFixed(1)}%</td>
                <td class="text-right cell-mono">${memPct.toFixed(1)}%</td>
                <td class="text-right cell-mono">${formatBytes(memRss)}</td>
                <td><span class="badge badge-ok">${p.status || 'RUNNING'}</span></td>
                <td><button class="btn btn-danger kill-process" data-pid="${p.pid}">KILL</button></td>
            `;
            fragment.appendChild(tr);
        }
        DOM.tables.process.appendChild(fragment);

        const bottomSpacer = document.createElement('tr');
        bottomSpacer.style.height = `${Math.max(0, (list.length - endIndex) * VIRTUAL_CONFIG.rowHeight)}px`;
        DOM.tables.process.appendChild(bottomSpacer);
        
        setText('nav-proc-count', list.length);
    }

    function renderInventory(invData) {
        if (!DOM.tables.inventory || !invData || !invData.list) return;
        setText('nav-app-count', invData.list.length);
        const displayList = invData.list.slice(0, 100);
        
        DOM.tables.inventory.innerHTML = displayList.map(app => `
            <tr>
                <td class="text-truncate" style="max-width: 250px; color: var(--accent-blue);">${app.name || 'Unknown App'}</td>
                <td class="cell-mono">${app.version || '--'}</td>
                <td class="cell-dim">${app.publisher || 'Unknown'}</td>
                <td><span class="badge badge-info">${app.type || 'App'}</span></td>
                <td class="cell-dim text-truncate" style="max-width: 200px;">${app.install_location || '--'}</td>
                <td class="cell-mono">${app.install_date || '--'}</td>
            </tr>
        `).join('');
    }

    function renderStorage(data) {
        if (!DOM.grids.storage || !data) return;
        let html = '';
        
        if (data.volumes && Array.isArray(data.volumes)) {
             html += data.volumes.map(v => `
                <div class="card">
                    <div class="card-label">VOLUME ${v.mount || '?'}</div>
                    <div class="metric-value">${v.percent || 0}%</div>
                    <div class="metric-sub">${formatBytes(v.used || 0)} / ${formatBytes(v.total || 0)}</div>
                    <div class="chart-container">
                        <div style="width:100%; height:6px; background:var(--bg-hover); margin-top:10px;">
                            <div style="height:100%; width:${Math.min(v.percent || 0, 100)}%; background:${(v.percent||0)>90 ? 'var(--signal-red)' : 'var(--signal-blue)'}"></div>
                        </div>
                    </div>
                </div>
             `).join('');
        }

        if (data.disks && Array.isArray(data.disks)) {
            html += data.disks.map(d => {
                const details = d.details || {};
                return `
                <div class="card">
                    <div class="card-label">DISK ${d.id}</div>
                    <div class="metric-value">${formatBytes(d.capacity_bytes || 0)}</div>
                    <div class="metric-sub text-truncate">${details.model || 'Generic Drive'}</div>
                    <div class="metric-sub" style="color:var(--signal-ok)">${details.media_type || 'Unknown Media'}</div>
                </div>
            `}).join('');
        } 

        if (data.largeFiles && Array.isArray(data.largeFiles)) {
            html += `<div class="card col-4" style="grid-row: span 2; min-height: 300px;">
                <div class="card-label">LARGE FILES SCAN</div>
                <div class="table-container">
                    <table class="data-table">
                        <thead><tr><th>Path</th><th class="text-right">Size</th></tr></thead>
                        <tbody>
                            ${data.largeFiles.slice(0, 20).map(f => `
                                <tr>
                                    <td class="text-truncate" style="max-width: 400px; font-family:var(--font-mono)">${f.path || 'Unknown'}</td>
                                    <td class="text-right text-yellow">${formatBytes(f.size_bytes || 0)}</td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                </div>
            </div>`;
        }

        if (html) DOM.grids.storage.innerHTML = html;
    }

    function renderHardware(tree) {
        if (!DOM.grids.hardware) return;
        
        const createCard = (title, items) => {
            if (!items || !Array.isArray(items) || items.length === 0) return '';
            const rows = items.map(item => `
                <div style="margin-bottom: 12px; border-bottom: 1px solid var(--border-dim); padding-bottom: 8px;">
                    <div style="color:var(--accent-blue); margin-bottom:4px;">${item.name || 'Unknown Device'}</div>
                    <div class="cell-dim" style="font-size:10px;">${item.manufacturer || ''}</div>
                    ${Object.entries(item.properties || {}).map(([k, v]) => `
                        <div style="display:flex; justify-content:space-between; font-size:10px; color:var(--text-secondary);">
                            <span>${k}</span><span class="cell-mono">${v}</span>
                        </div>
                    `).join('')}
                </div>
            `).join('');
            
            return `
                <div class="card">
                    <div class="card-label">${title}</div>
                    <div style="overflow-y:auto; max-height:250px;">${rows}</div>
                </div>
            `;
        };

        if (tree && typeof tree === 'object') {
            let html = '';
            html += createCard('MOTHERBOARD', tree.motherboard);
            html += createCard('CPU', tree.processor);
            html += createCard('GPU', tree.gpu);
            html += createCard('BIOS', tree.bios);
            
            if (html) DOM.grids.hardware.innerHTML = html;
        } else {
             DOM.grids.hardware.innerHTML = '<div style="padding:20px; color:var(--text-tertiary)">Hardware Scan In Progress...</div>';
        }
    }

    function renderMeta(meta) { 
        if (!meta) return;
        if (meta.hostname && meta.hostname !== 'UNKNOWN') {
            document.title = `JARVIS // ${meta.hostname}`; 
        }
    }
    
    function renderConnectionState(isConnected) { 
        updateStatus(isConnected ? 'ONLINE' : 'OFFLINE', isConnected ? 'online' : 'offline'); 
    }
    
    function setText(id, val) { const el = document.getElementById(id); if (el) el.innerText = val; }
    function setStyle(id, prop, val) { const el = document.getElementById(id); if (el) el.style[prop] = val; }
    
    function formatBytes(b) { 
        if(!b || isNaN(b) || b === 0) return '0 B'; 
        const k=1024; 
        const s=['B','KB','MB','GB','TB']; 
        const i=Math.floor(Math.log(b)/Math.log(k)); 
        return parseFloat((b/Math.pow(k,i)).toFixed(2))+' '+s[i]; 
    }
    
    function formatUptime(s) { 
        if (!s || isNaN(s)) return '0h 0m';
        const h=Math.floor(s/3600); 
        const m=Math.floor((s%3600)/60); 
        return `${h}h ${m}m`; 
    }

    return { init, updateStatus, log };
})();

document.addEventListener('DOMContentLoaded', () => {
    // Only init if dependencies are loaded
    if (window.Renderer) Renderer.init();
    if (window.ConnectionManager) {
        window.ConnectionManager.init(); 
    }
});