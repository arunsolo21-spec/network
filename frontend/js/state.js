/**
 * JARVIS // CENTRAL NERVOUS SYSTEM
 * Manages application state, normalizes incoming payloads, and creates a reactive data store.
 * Fully aligned with Backend Packet Protocol (v3.3).
 */
window.AppState = (function() {
    // Configuration
    const MAX_HISTORY = 60;
    const PROCESS_TTL = 10000; // 10s Time-To-Live for processes
    
    // Central Store
    const store = {
        meta: {
            hostname: 'UNKNOWN',
            os: 'UNKNOWN',
            bootTime: 0,
            isConnected: false,
            lastUpdate: 0
        },
        vitals: {
            cpu: 0,
            memory: 0,
            uptime: 0,
            disk: 0,
            threads: 0,
            handles: 0,
            network: { up: 0, down: 0, totalUp: 0, totalDown: 0 },
            temperature: 0,
            cpu_freq: 0
        },
        history: {
            cpu: new Array(MAX_HISTORY).fill(0),
            memory: new Array(MAX_HISTORY).fill(0),
            network: new Array(MAX_HISTORY).fill(0),
            disk: new Array(MAX_HISTORY).fill(0),
            timestamps: new Array(MAX_HISTORY).fill(0)
        },
        processes: {
            map: new Map(),
            list: [],
            count: 0,
            sortField: 'cpu',
            sortDesc: true,
            filter: ''
        },
        inventory: {
            list: [],
            count: 0
        },
        storage: {
            disks: [],
            volumes: [],
            largeFiles: []
        },
        network: {
            interfaces: [],
            connections: [], // [FIX] Stores active connections for Traffic Map
            stats: {}
        },
        hardware: {
            tree: {}
        },
        ui: {
            currentView: 'dashboard',
            notifications: [],
            modalOpen: false
        }
    };

    const listeners = new Map();

    // --- GARBAGE COLLECTION ---
    setInterval(() => {
        const now = Date.now();
        let changed = false;
        
        for (const [pid, proc] of store.processes.map) {
            if (now - proc.lastSeen > PROCESS_TTL) {
                store.processes.map.delete(pid);
                changed = true;
            }
        }
        
        if (changed) {
            rebuildProcessList();
            notify('processes', store.processes);
        }
    }, 5000);

    // --- EVENT SYSTEM ---

    function subscribe(key, callback) {
        if (!listeners.has(key)) {
            listeners.set(key, new Set());
        }
        listeners.get(key).add(callback);
    }

    function notify(key, data) {
        if (listeners.has(key)) {
            listeners.get(key).forEach(cb => cb(data));
        }
    }

    // --- DISPATCHER (The Bridge to Backend) ---

    function dispatch(type, payload) {
        if (!type) return;

        // 1. Handle Batch Updates Recursively
        if (type === 'BATCH_UPDATE') {
            const items = payload.items || payload; 
            if (Array.isArray(items)) {
                items.forEach(item => {
                    const t = (item.t || item.type || '').toUpperCase();
                    const d = item.d || item.data || item.payload;
                    if (t && d) dispatch(t, d);
                });
            }
            return;
        }

        // 2. Route Standard Packets
        switch (type) {
            case 'HANDSHAKE_ACK':
                setConnectionStatus(true);
                break;
            
            case 'VITALS':
                updateVitals(payload);
                break;
            
            case 'NETWORK_GLOBAL':
                updateNetwork(payload);
                break;
            
            case 'PROCESS_BATCH':
                updateProcessBatch(payload);
                break;
            
            case 'SYSTEM_IDENTITY':
                updateSystemIdentity(payload);
                break;
            
            case 'HARDWARE_TREE':
                updateHardware(payload);
                break;

            case 'PHYSICAL_DISK':
            case 'LOGICAL_VOLUME':
            case 'LARGE_FILE':
            case 'LARGE_FILE_FOUND':
                updateStorage(type, payload);
                break;

            case 'SOFTWARE_LIST_CHUNK': 
            case 'SOFTWARE_CHUNK':
                updateInventoryChunk(payload);
                break;
            
            case 'DISCONNECTED':
                setConnectionStatus(false);
                break;
        }
    }

    // --- UPDATE LOGIC ---

    function updateVitals(payload) {
        const cpu = payload.c ?? payload.cpu_global_load ?? 0;
        const mem = payload.r ?? payload.ram_load_percent ?? 0;
        const uptime = payload.u ?? payload.uptime_seconds ?? 0;
        
        const raw = payload.raw || payload;
        const disk = raw.disk_load_percent ?? 0;
        const threads = raw.thread_count ?? 0;
        const handles = raw.handle_count ?? 0;
        
        store.vitals.cpu = cpu;
        store.vitals.memory = mem;
        store.vitals.uptime = uptime;
        store.vitals.disk = disk;
        store.vitals.threads = threads;
        store.vitals.handles = handles;

        store.history.cpu.push(cpu);
        store.history.cpu.shift();
        
        store.history.memory.push(mem);
        store.history.memory.shift();
        
        store.history.disk.push(disk);
        store.history.disk.shift();
        
        store.history.timestamps.push(Date.now());
        store.history.timestamps.shift();

        notify('vitals', store.vitals);
        notify('history', store.history);
    }

    function updateNetwork(payload) {
        const io = payload.io_counters || payload;
        
        if (io && (io.bytes_sent !== undefined || io.sent !== undefined)) {
            const now = Date.now();
            const timeDiff = (now - store.meta.lastUpdate) / 1000;
            
            if (timeDiff > 0 && store.meta.lastUpdate !== 0) {
                const newBytesSent = io.bytes_sent ?? io.sent ?? 0;
                const newBytesRecv = io.bytes_recv ?? io.recv ?? 0;
                
                const upSpeed = (newBytesSent - store.vitals.network.totalUp) / timeDiff;
                const downSpeed = (newBytesRecv - store.vitals.network.totalDown) / timeDiff;
                
                store.vitals.network.up = Math.max(0, upSpeed);
                store.vitals.network.down = Math.max(0, downSpeed);
                
                store.history.network.push(store.vitals.network.down);
                store.history.network.shift();
            }

            store.vitals.network.totalUp = io.bytes_sent ?? io.sent ?? store.vitals.network.totalUp;
            store.vitals.network.totalDown = io.bytes_recv ?? io.recv ?? store.vitals.network.totalDown;
            store.meta.lastUpdate = now;
        }

        if (payload.interfaces) {
            store.network.interfaces = payload.interfaces;
        }
        
        // [FIX] Stores active connections for Traffic Map
        if (payload.connections) {
            store.network.connections = payload.connections;
        }

        if (payload.connection_count !== undefined) {
            store.network.stats.connections = payload.connection_count;
        }
        
        notify('network', store.network);
    }

    function updateProcessBatch(payload) {
        const items = Array.isArray(payload) ? payload : (payload.items || payload.data || []);
        const now = Date.now();
        
        items.forEach(proc => {
            if (proc.pid) {
                proc.lastSeen = now;
                store.processes.map.set(proc.pid, proc);
            }
        });
        
        store.processes.count = store.processes.map.size;
        rebuildProcessList();
        notify('processes', store.processes);
    }

    function rebuildProcessList() {
        let arr = Array.from(store.processes.map.values());
        
        if (store.processes.filter) {
            const term = store.processes.filter.toLowerCase();
            arr = arr.filter(p => 
                (p.name && p.name.toLowerCase().includes(term)) || 
                String(p.pid).includes(term)
            );
        }

        arr.sort((a, b) => {
            let valA = a[store.processes.sortField];
            let valB = b[store.processes.sortField];
            
            if (typeof valA === 'string') valA = valA.toLowerCase();
            if (typeof valB === 'string') valB = valB.toLowerCase();
            
            if (valA < valB) return store.processes.sortDesc ? 1 : -1;
            if (valA > valB) return store.processes.sortDesc ? -1 : 1;
            return 0;
        });

        store.processes.list = arr;
    }

    function setProcessSort(field) {
        if (store.processes.sortField === field) {
            store.processes.sortDesc = !store.processes.sortDesc;
        } else {
            store.processes.sortField = field;
            store.processes.sortDesc = true;
        }
        rebuildProcessList();
        notify('processes', store.processes);
    }

    function setProcessFilter(term) {
        store.processes.filter = term;
        rebuildProcessList();
        notify('processes', store.processes);
    }

    function removeProcess(pid) {
        if (store.processes.map.has(pid)) {
            store.processes.map.delete(pid);
            rebuildProcessList();
            notify('processes', store.processes);
        }
    }

    function updateInventoryChunk(payload) {
        const items = Array.isArray(payload) ? payload : (payload.data || []);
        store.inventory.list = [...store.inventory.list, ...items];
        
        const unique = new Map();
        store.inventory.list.forEach(item => {
            const key = `${item.name}|${item.version}`;
            unique.set(key, item);
        });
        
        store.inventory.list = Array.from(unique.values());
        store.inventory.list.sort((a, b) => a.name.localeCompare(b.name));
        
        store.inventory.count = store.inventory.list.length;
        notify('inventory', store.inventory);
    }

    function updateStorage(type, payload) {
        const upsert = (arr, key, item) => {
            const index = arr.findIndex(x => x[key] === item[key]);
            if (index > -1) arr[index] = item;
            else arr.push(item);
        };

        if (type === 'PHYSICAL_DISK') {
            upsert(store.storage.disks, 'id', payload);
        } 
        else if (type === 'LOGICAL_VOLUME') {
            upsert(store.storage.volumes, 'mount', payload);
        }
        else if (type === 'LARGE_FILE' || type === 'LARGE_FILE_FOUND') {
            const fileData = payload.data || payload; 
            if (!store.storage.largeFiles.some(f => f.path === fileData.path)) {
                store.storage.largeFiles.push(fileData);
                store.storage.largeFiles.sort((a, b) => b.size_bytes - a.size_bytes);
                if (store.storage.largeFiles.length > 100) {
                    store.storage.largeFiles.length = 100;
                }
            }
        }
        notify('storage', store.storage);
    }
    
    function updateHardware(payload) {
        store.hardware.tree = payload.data || payload;
        notify('hardware', store.hardware.tree);
    }

    function updateSystemIdentity(payload) {
        store.meta.hostname = payload.hostname || payload.host || 'UNKNOWN';
        store.meta.os = payload.os || 'Windows';
        store.meta.bootTime = payload.boot_time || payload.boot || 0;
        notify('meta', store.meta);
    }

    function setConnectionStatus(status) {
        store.meta.isConnected = status;
        notify('connection', status);
    }

    return {
        dispatch,
        get: () => store,
        subscribe,
        setProcessSort,
        setProcessFilter,
        removeProcess,
        forceUpdate: () => notify('vitals', store.vitals) 
    };
})();