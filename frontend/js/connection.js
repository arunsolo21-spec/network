/**
 * JARVIS // NEURAL LINK MANAGER
 * Handles WebSocket communication, authentication, and protocol normalization.
 * Attached to window for global access.
 */
window.ConnectionManager = (function() {
    let ws = null;
    let reconnectTimer = null;
    let retryCount = 0;
    const MAX_RETRIES = 99; 
    const BASE_DELAY = 1000;
    const API_TOKEN = "JARVIS_SECURE_TOKEN_V1"; // Must match backend/core/main.py
    
    const CONFIG = {
        DEFAULT_HOST: '127.0.0.1',
        DEFAULT_PORT: '8000'
    };
    
    const ENDPOINTS = {
        HEALTH: '/api/health',
        SOCKET: '/ws',
        KILL: '/api/kill'
    };

    /**
     * Constructs the WebSocket URL with authentication token.
     */
    function getWsUrl() {
        let host = window.location.hostname;
        let protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        let port = CONFIG.DEFAULT_PORT;

        if (!host || window.location.protocol === 'file:') {
            host = CONFIG.DEFAULT_HOST;
            protocol = 'ws:';
        }
        // 1. Add Auth Token to Query Params
        return `${protocol}//${host}:${port}${ENDPOINTS.SOCKET}?token=${API_TOKEN}`;
    }

    function getApiUrl() {
        let host = window.location.hostname;
        let protocol = window.location.protocol;
        let port = CONFIG.DEFAULT_PORT;

        if (!host || window.location.protocol === 'file:') {
            host = CONFIG.DEFAULT_HOST;
            protocol = 'http:';
        }
        return `${protocol}//${host}:${port}`;
    }

    async function init() {
        if (typeof Renderer !== 'undefined') {
            Renderer.log('System', 'Initializing neural link...');
            Renderer.updateStatus('SEARCHING', 'scanning');
        }
        await checkHealth();
    }

    async function checkHealth() {
        const url = `${getApiUrl()}${ENDPOINTS.HEALTH}`;
        try {
            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), 2000);
            
            const response = await fetch(url, { signal: controller.signal });
            clearTimeout(timeoutId);

            if (response.ok) {
                const data = await response.json();
                if (typeof Renderer !== 'undefined') {
                    Renderer.log('Network', `Core Detected: ${data.status || 'Active'}`);
                }
                connectSocket();
            } else {
                throw new Error('Health check rejected');
            }
        } catch (e) {
            setTimeout(checkHealth, 2000);
        }
    }

    function connectSocket() {
        // 4. Reconnect Safety: Prevent multiple sockets
        if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
            return;
        }

        ws = new WebSocket(getWsUrl());
        
        ws.onopen = handleOpen;
        ws.onmessage = handleMessage;
        ws.onclose = handleClose;
        ws.onerror = (e) => { console.error("WebSocket Error:", e); }; 
    }

    function handleOpen() {
        if (typeof Renderer !== 'undefined') {
            Renderer.log('Network', 'Uplink Established');
            Renderer.updateStatus('ONLINE', 'online');
        }
        
        if (window.AppState) AppState.dispatch('HANDSHAKE_ACK', { msg: 'Connected' });
        
        retryCount = 0;
        
        // 3. Trigger Backend Scans (Matches backend/core/main.py CommandParser)
        setTimeout(() => sendCommand('PING'), 100);
        setTimeout(() => sendCommand('START_AUDIT'), 500);      // For Hardware & Inventory
        setTimeout(() => sendCommand('START_DEEP_SCAN'), 1000); // For Storage & Files
    }

    function handleMessage(event) {
        try {
            const raw = JSON.parse(event.data);
            
            // 2. Normalize Packets: Handle Batch Updates
            if (raw.type === 'batch_update' || raw.t === 'BATCH_UPDATE' || raw.type === 'BATCH_UPDATE') {
                const items = raw.items || raw.d || raw.payload || [];
                items.forEach(item => processNormalizedPacket(item));
                return;
            }

            processNormalizedPacket(raw);

        } catch (e) {
            console.error('[Neural Link] Packet Processing Error:', e);
        }
    }

    /**
     * Unifies different packet formats into the standard Frontend AppState format.
     */
    function processNormalizedPacket(packet) {
        if (!window.AppState) return;

        // 2. Normalize Incoming Keys (Support t, type, d, data, payload)
        // Backend Protocol uses 'type' (PacketType enum)
        // Legacy/Compact uses 't'
        let type = (packet.t || packet.type || '').toUpperCase();
        
        let payload = packet.d || packet.data || packet.payload;

        if (type && payload) {
            AppState.dispatch(type, payload);
        }
    }

    function handleClose(event) {
        if (window.AppState) AppState.dispatch('DISCONNECTED', null);
        
        if (typeof Renderer !== 'undefined') {
            Renderer.updateStatus('OFFLINE', 'offline');
            // Check for Auth Failure Code 1008
            if (event.code === 1008) {
                Renderer.log('Critical', 'Authentication Failed: Invalid Token');
                return; // Do not retry if token is wrong
            }
        }
        scheduleReconnect();
    }

    function scheduleReconnect() {
        if (retryCount >= MAX_RETRIES) {
            if (typeof Renderer !== 'undefined') {
                Renderer.log('Critical', 'Neural link severed. Manual reset required.');
            }
            return;
        }

        const delay = Math.min(5000, BASE_DELAY * Math.pow(1.2, retryCount));
        retryCount++;
        
        if (reconnectTimer) clearTimeout(reconnectTimer);
        reconnectTimer = setTimeout(connectSocket, delay);
    }

    function sendCommand(action, params = {}) {
        if (!ws || ws.readyState !== WebSocket.OPEN) return;
        
        // Matches CommandParser.parse() in backend
        ws.send(JSON.stringify({
            action: action,
            params: params,
            timestamp: Date.now()
        }));
    }

    function killProcess(pid) {
        // 5. Match Backend API Expectation (POST JSON body)
        fetch(`${getApiUrl()}${ENDPOINTS.KILL}`, {
            method: 'POST',
            headers: { 
                'Content-Type': 'application/json' 
            },
            body: JSON.stringify({ pid: parseInt(pid) })
        })
        .then(async (response) => {
            if (response.ok) {
                if (typeof Renderer !== 'undefined') {
                    Renderer.log('Security', `PID ${pid} purged from system.`);
                }
                // Optimistic UI update
                if (window.AppState) AppState.removeProcess(pid);
            } else {
                const err = await response.json();
                console.error("Kill failed:", err);
                if (typeof Renderer !== 'undefined') {
                    Renderer.log('Error', `Failed to kill PID ${pid}: ${err.detail || 'Access Denied'}`);
                }
            }
        })
        .catch(err => {
            console.error("Network error during kill command:", err);
        });
    }

    return {
        init,
        sendCommand,
        killProcess
    };
})();