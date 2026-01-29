import psutil
import time
import logging
import socket
from typing import Iterator, Dict, Any, List

# Configure Logger
logger = logging.getLogger("JARVIS-MICRO")

class MicroProcessScanner:
    def __init__(self):
        self.hostname = socket.gethostname()
        # [FIX] Cache process objects to calculate CPU usage over time
        self._procs = {} 
        logger.info("Micro Process Scanner initialized")

    def get_system_summary(self) -> Dict[str, Any]:
        """Returns static system identity data."""
        try:
            return {
                'hostname': self.hostname,
                'os': 'Windows',
                'boot_time': psutil.boot_time(),
                'scan_time': time.time()
            }
        except Exception as e:
            logger.error(f"Identity scan failed: {e}")
            return {'hostname': 'UNKNOWN', 'error': str(e)}

    def scan_network_global(self) -> Dict[str, Any]:
        """
        Scans active network interfaces and detailed connections.
        Powers the 'Traffic Map' view.
        """
        try:
            # 1. Interfaces (IPs and Speed)
            stats = psutil.net_if_stats()
            addrs = psutil.net_if_addrs()
            interfaces = []
            
            for name, is_up in stats.items():
                if is_up.isup:
                    ip = 'N/A'
                    if name in addrs:
                        for addr in addrs[name]:
                            if addr.family == socket.AF_INET:
                                ip = addr.address
                                break
                    interfaces.append({'name': name, 'ip': ip, 'speed': is_up.speed})

            # 2. Active Connections (Detailed for Table)
            connections = []
            try:
                # Filter for 'inet' (IPv4/IPv6)
                for c in psutil.net_connections(kind='inet'):
                    # Only show active established traffic to reduce noise in the UI
                    if c.status == 'ESTABLISHED': 
                        connections.append({
                            'fd': c.fd,
                            'type': 'TCP' if c.type == socket.SOCK_STREAM else 'UDP',
                            'laddr': f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else "N/A",
                            'raddr': f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else "N/A",
                            'status': c.status,
                            'pid': c.pid
                        })
            except (psutil.AccessDenied, Exception):
                logger.debug("Network connection details restricted (Run as Admin)")

            # Return structure strictly aligned with frontend state.js
            return {
                'interfaces': interfaces,
                'connection_count': len(connections),
                'connections': connections[:100],  # Limit to top 100 to prevent lag
                'io_counters': psutil.net_io_counters()._asdict()
            }
        except Exception as e:
            logger.error(f"Network scan failed: {e}")
            return {}

    def stream_processes(self, batch_size: int = 20) -> Iterator[Dict[str, Any]]:
        """
        Yields batches of process data.
        Uses a persistent cache to ensure CPU % is calculated correctly.
        """
        batch = []
        total_count = 0
        current_scan_pids = set()
        
        try:
            # 1. Iterate over all running processes
            for proc in psutil.process_iter(['pid', 'name', 'username', 'status', 'create_time', 'memory_info']):
                try:
                    pid = proc.info['pid']
                    create_time = proc.info['create_time']
                    current_scan_pids.add(pid)

                    # 2. Smart Cache Management (Fixes 0% CPU bug)
                    if pid in self._procs:
                        cached_proc = self._procs[pid]
                        # Verify it's the same process ID instance
                        try:
                            if cached_proc.create_time() != create_time:
                                self._procs[pid] = proc
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            self._procs[pid] = proc
                    else:
                        self._procs[pid] = proc

                    # 3. Get Data from CACHED object
                    active_proc = self._procs[pid]
                    
                    with active_proc.oneshot():
                        # interval=None compares against the last call on this object
                        cpu_val = active_proc.cpu_percent(interval=None)
                        mem_info = active_proc.memory_info()
                        mem_percent = active_proc.memory_percent()
                        
                        name = proc.info['name'] or active_proc.name()
                        username = proc.info['username'] or active_proc.username()
                        status = proc.info['status'] or active_proc.status()

                    item = {
                        'pid': pid,
                        'name': name,
                        'username': username,
                        'cpu': cpu_val, 
                        'mem_rss': mem_info.rss,
                        'mem_percent': mem_percent,
                        'status': status,
                        'created': create_time
                    }
                    
                    batch.append(item)
                    total_count += 1
                    
                    if len(batch) >= batch_size:
                        yield {
                            'type': 'process_batch',
                            'data': batch,
                            'total': total_count
                        }
                        batch = []
                        
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                    continue
                except Exception:
                    continue

            # 4. Garbage Collection (Clean up dead pids)
            for pid in list(self._procs.keys()):
                if pid not in current_scan_pids:
                    del self._procs[pid]

            # Yield remaining items
            if batch:
                yield {'type': 'process_batch', 'data': batch, 'count': total_count}

        except Exception as e:
            logger.critical(f"Process stream crashed: {e}", exc_info=True)