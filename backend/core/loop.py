import asyncio
import time
import logging
from typing import Dict, Any, List, Set, Callable
from concurrent.futures import ThreadPoolExecutor

try:
    from scanners.nano_memory import NanoMemoryScanner
    from scanners.micro_process import MicroProcessScanner
    from scanners.macro_hardware import MacroHardwareScanner
    from scanners.deep_storage import DeepStorageScanner
except ImportError:
    import sys
    from pathlib import Path
    sys.path.append(str(Path(__file__).parents[1]))
    from scanners.nano_memory import NanoMemoryScanner
    from scanners.micro_process import MicroProcessScanner
    from scanners.macro_hardware import MacroHardwareScanner
    from scanners.deep_storage import DeepStorageScanner

logger = logging.getLogger("JARVIS-LOOP")
logger.setLevel(logging.INFO)

def safe_next(iterator):
    try:
        return next(iterator)
    except StopIteration:
        return None
    except Exception:
        return None

def fetch_batch(iterator, batch_size: int) -> List[Any]:
    items = []
    try:
        for _ in range(batch_size):
            item = next(iterator)
            items.append(item)
    except StopIteration:
        pass
    except Exception as e:
        logger.error(f"Batch fetch error: {e}")
    return items

class DataQueue:
    def __init__(self):
        self._fast_lane = asyncio.Queue()  
        self._slow_lane = asyncio.Queue()  
        self._event_lane = asyncio.Queue() 

    async def push_fast(self, data: Dict[str, Any]):
        if self._fast_lane.qsize() > 10:
            try:
                self._fast_lane.get_nowait()
            except asyncio.QueueEmpty:
                pass
        await self._fast_lane.put(data)

    async def push_slow(self, data: Dict[str, Any]):
        await self._slow_lane.put(data)

    async def push_event(self, data: Dict[str, Any]):
        await self._event_lane.put(data)

    async def get_next_batch(self) -> List[Dict[str, Any]]:
        batch = []
        
        try:
            while not self._event_lane.empty():
                batch.append(await self._event_lane.get())
        except Exception:
            pass

        try:
            if not self._fast_lane.empty():
                batch.append(await self._fast_lane.get())
        except Exception:
            pass
            
        try:
            if not self._slow_lane.empty() and len(batch) < 50:
                for _ in range(5): 
                    if self._slow_lane.empty(): break
                    batch.append(await self._slow_lane.get())
        except Exception:
            pass
            
        return batch

class SystemEventLoop:
    MAX_TASKS = 50 

    def __init__(self, websocket_broadcaster: Callable[[Dict], Any]):
        self._broadcaster = websocket_broadcaster
        self._running = False
        self._queue = DataQueue()
        self._executor = ThreadPoolExecutor(max_workers=8)
        
        self._nano = NanoMemoryScanner()
        self._micro = MicroProcessScanner()
        self._macro = MacroHardwareScanner()
        self._storage = DeepStorageScanner()
        
        self._active_tasks: Set[asyncio.Task] = set()
        
        self._is_auditing = False
        self._is_deep_scanning = False

    async def start(self):
        self._running = True
        logger.info("[SYSTEM] Starting Neural Loops...")
        
        self._create_task(self._run_nano_loop(), "nano_loop")
        self._create_task(self._run_micro_loop(), "micro_loop")
        self._create_task(self._broadcast_loop(), "broadcast_loop")
        
        await self._queue.push_event({
            'type': 'system_identity',
            'data': self._micro.get_system_summary()
        })
        await self._queue.push_event({
            'type': 'handshake_ack',
            'data': {'msg': 'System Loop Active'}
        })

    async def stop(self):
        self._running = False
        self._storage.stop_scan()
        self._nano.cleanup()
        
        logger.info("[SYSTEM] Stopping tasks...")
        for task in self._active_tasks:
            task.cancel()
        
        if self._active_tasks:
            await asyncio.gather(*self._active_tasks, return_exceptions=True)
            
        self._executor.shutdown(wait=False)

    def trigger_audit(self):
        if self._is_auditing:
            return
            
        logger.info("[SYSTEM] Triggering Hardware Audit...")
        self._is_auditing = True
        self._create_task(self._run_macro_audit(), "macro_audit")

    def trigger_deep_scan(self):
        if self._is_deep_scanning:
            return

        logger.info("[SYSTEM] Triggering Deep Storage Scan...")
        self._is_deep_scanning = True
        self._create_task(self._run_storage_scan(), "storage_scan")

    def _create_task(self, coro, name: str):
        if len(self._active_tasks) >= self.MAX_TASKS:
            coro.close()
            return

        task = asyncio.create_task(coro, name=name)
        self._active_tasks.add(task)
        task.add_done_callback(self._active_tasks.discard)

    async def _run_nano_loop(self):
        while self._running:
            try:
                start_time = time.time()
                data = await asyncio.get_running_loop().run_in_executor(
                    None, 
                    self._nano.scan
                )
                await self._queue.push_fast({
                    'type': 'vitals',
                    'data': data,
                    'timestamp': start_time
                })
                elapsed = time.time() - start_time
                sleep_time = max(0.05, 1.0 - elapsed) 
                await asyncio.sleep(sleep_time)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(1)

    async def _run_micro_loop(self):
        while self._running:
            try:
                start_time = time.time()
                net_data = await asyncio.get_running_loop().run_in_executor(
                    None,
                    self._micro.scan_network_global
                )
                await self._queue.push_fast({
                    'type': 'network_global',
                    'data': net_data,
                    'timestamp': start_time
                })
                
                iterator = iter(self._micro.stream_processes())
                while self._running:
                    batch = await asyncio.get_running_loop().run_in_executor(
                        self._executor, 
                        safe_next, 
                        iterator
                    )
                    if batch is None:
                        break
                    await self._queue.push_slow(batch)
                    await asyncio.sleep(0.01)

                elapsed = time.time() - start_time
                sleep_time = max(1.0, 3.0 - elapsed) 
                await asyncio.sleep(sleep_time)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(5)

    async def _run_macro_audit(self):
        try:
            loop = asyncio.get_running_loop()
            iterator = iter(self._macro.run_full_audit())
            
            while self._running:
                batch = await loop.run_in_executor(self._executor, fetch_batch, iterator, 10)
                
                if not batch:
                    logger.info("[AUDIT] Scan Complete.")
                    break
                    
                for item in batch:
                    await self._queue.push_slow(item)
                
                await asyncio.sleep(0.01)
        except Exception:
            logger.exception("[AUDIT ERROR]")
        finally:
            self._is_auditing = False

    async def _run_storage_scan(self):
        try:
            loop = asyncio.get_running_loop()
            iterator = iter(self._storage.run_deep_scan())
            
            while self._running:
                batch = await loop.run_in_executor(self._executor, fetch_batch, iterator, 25)
                
                if not batch:
                    logger.info("[STORAGE] Scan Complete.")
                    break
                    
                for item in batch:
                    await self._queue.push_slow(item)
                    
                await asyncio.sleep(0.01)
        except Exception:
            logger.exception("[STORAGE ERROR]")
        finally:
            self._is_deep_scanning = False

    async def _broadcast_loop(self):
        while self._running:
            try:
                batch = await self._queue.get_next_batch()
                if batch:
                    vitals_idx = -1
                    for i in range(len(batch) - 1, -1, -1):
                        if batch[i] and batch[i].get('type') == 'vitals':
                            if vitals_idx == -1: vitals_idx = i
                            else: batch[i] = None
                    
                    clean_batch = [b for b in batch if b is not None]
                    
                    if clean_batch:
                        payload = clean_batch[0] if len(clean_batch) == 1 else {
                            'type': 'batch_update',
                            'items': clean_batch,
                            'timestamp': time.time()
                        }
                        await self._broadcaster(payload)
                
                await asyncio.sleep(0.05) 
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(0.1)

    def get_status(self) -> Dict[str, Any]:
        return {
            'running': self._running,
            'active_tasks': [t.get_name() for t in self._active_tasks],
            'task_count': len(self._active_tasks),
            'executor_threads': self._executor._max_workers,
            'audit_active': self._is_auditing,
            'scan_active': self._is_deep_scanning
        }