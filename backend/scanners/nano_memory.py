import ctypes
import ctypes.wintypes
import time
import logging
from typing import Dict, Any, List, Tuple
from dataclasses import dataclass, asdict

# Configure Logger
logger = logging.getLogger("JARVIS-NANO")

kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
psapi = ctypes.WinDLL('psapi', use_last_error=True)
pdh = ctypes.WinDLL('pdh', use_last_error=True)

class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ('dwLength', ctypes.wintypes.DWORD),
        ('dwMemoryLoad', ctypes.wintypes.DWORD),
        ('ullTotalPhys', ctypes.c_ulonglong),
        ('ullAvailPhys', ctypes.c_ulonglong),
        ('ullTotalPageFile', ctypes.c_ulonglong),
        ('ullAvailPageFile', ctypes.c_ulonglong),
        ('ullTotalVirtual', ctypes.c_ulonglong),
        ('ullAvailVirtual', ctypes.c_ulonglong),
        ('ullAvailExtendedVirtual', ctypes.c_ulonglong),
    ]

class PERFORMANCE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ('cb', ctypes.wintypes.DWORD),
        ('CommitTotal', ctypes.c_size_t),
        ('CommitLimit', ctypes.c_size_t),
        ('CommitPeak', ctypes.c_size_t),
        ('PhysicalTotal', ctypes.c_size_t),
        ('PhysicalAvailable', ctypes.c_size_t),
        ('SystemCache', ctypes.c_size_t),
        ('KernelTotal', ctypes.c_size_t),
        ('KernelPaged', ctypes.c_size_t),
        ('KernelNonpaged', ctypes.c_size_t),
        ('PageSize', ctypes.c_size_t),
        ('HandleCount', ctypes.wintypes.DWORD),
        ('ProcessCount', ctypes.wintypes.DWORD),
        ('ThreadCount', ctypes.wintypes.DWORD),
    ]

class FILETIME(ctypes.Structure):
    _fields_ = [
        ('dwLowDateTime', ctypes.wintypes.DWORD),
        ('dwHighDateTime', ctypes.wintypes.DWORD),
    ]

@dataclass
class SystemVitals:
    cpu_global_load: float
    ram_load_percent: float
    ram_total_mb: float
    ram_available_mb: float
    commit_total_mb: float
    commit_limit_mb: float
    kernel_paged_mb: float
    kernel_nonpaged_mb: float
    system_cache_mb: float
    handle_count: int
    thread_count: int
    process_count: int
    uptime_seconds: float
    # [FIX] Added Disk Activity field for the Dashboard Widget
    disk_load_percent: float = 0.0

class NanoMemoryScanner:
    def __init__(self):
        self._last_idle_time = 0
        self._last_kernel_time = 0
        self._last_user_time = 0
        self._system_time_info = FILETIME()
        self._pdh_query = None
        self._pdh_counters = {}
        self._initialize_pdh()
        logger.info("Nano Memory Scanner initialized")

    def _initialize_pdh(self):
        try:
            self._pdh_query = ctypes.c_void_p()
            pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._pdh_query))
            self._add_counter('Interrupts', '\\Processor(_Total)\\% Interrupt Time')
            self._add_counter('DPC', '\\Processor(_Total)\\% DPC Time')
            self._add_counter('PageFaults', '\\Memory\\Page Faults/sec')
            # [FIX] Added Physical Disk Activity Counter
            self._add_counter('DiskTime', '\\PhysicalDisk(_Total)\\% Disk Time')
        except Exception as e:
            logger.warning(f"PDH Initialization failed (Advanced metrics disabled): {e}")

    def _add_counter(self, name: str, path: str):
        counter_handle = ctypes.c_void_p()
        status = pdh.PdhAddCounterW(
            self._pdh_query,
            path,
            0,
            ctypes.byref(counter_handle)
        )
        if status == 0:
            self._pdh_counters[name] = counter_handle

    def _get_pdh_data(self) -> Dict[str, float]:
        if not self._pdh_query:
            return {}
        
        pdh.PdhCollectQueryData(self._pdh_query)
        results = {}
        
        for name, handle in self._pdh_counters.items():
            value = ctypes.c_double()
            type_val = ctypes.wintypes.DWORD()
            
            status = pdh.PdhGetFormattedCounterValue(
                handle,
                0x00000200, 
                ctypes.byref(type_val),
                ctypes.byref(value)
            )
            
            if status == 0:
                results[name] = float(value.value)
            else:
                results[name] = 0.0
                
        return results

    def _get_system_times(self) -> Tuple[float, float, float]:
        idle_time = FILETIME()
        kernel_time = FILETIME()
        user_time = FILETIME()
        
        success = kernel32.GetSystemTimes(
            ctypes.byref(idle_time),
            ctypes.byref(kernel_time),
            ctypes.byref(user_time)
        )
        
        if not success:
            return 0.0, 0.0, 0.0
            
        def ft_to_float(ft):
            return (ft.dwHighDateTime << 32) | ft.dwLowDateTime
            
        return ft_to_float(idle_time), ft_to_float(kernel_time), ft_to_float(user_time)

    def _calculate_cpu_load(self) -> float:
        idle, kernel, user = self._get_system_times()
        
        if self._last_idle_time == 0:
            self._last_idle_time = idle
            self._last_kernel_time = kernel
            self._last_user_time = user
            return 0.0
            
        idle_delta = idle - self._last_idle_time
        kernel_delta = kernel - self._last_kernel_time
        user_delta = user - self._last_user_time
        
        self._last_idle_time = idle
        self._last_kernel_time = kernel
        self._last_user_time = user
        
        sys_time = kernel_delta + user_delta
        if sys_time == 0:
            return 0.0
            
        cpu_load = (sys_time - idle_delta) / sys_time * 100.0
        return max(0.0, min(100.0, cpu_load))

    def _get_memory_status(self) -> MEMORYSTATUSEX:
        mem_status = MEMORYSTATUSEX()
        mem_status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        kernel32.GlobalMemoryStatusEx(ctypes.byref(mem_status))
        return mem_status

    def _get_performance_info(self) -> PERFORMANCE_INFORMATION:
        perf_info = PERFORMANCE_INFORMATION()
        perf_info.cb = ctypes.sizeof(PERFORMANCE_INFORMATION)
        psapi.GetPerformanceInfo(ctypes.byref(perf_info), perf_info.cb)
        return perf_info

    def _get_uptime(self) -> float:
        tick_count = kernel32.GetTickCount64()
        return tick_count / 1000.0

    def scan(self) -> Dict[str, Any]:
        try:
            mem = self._get_memory_status()
            perf = self._get_performance_info()
            cpu_load = self._calculate_cpu_load()
            pdh_data = self._get_pdh_data()
            uptime = self._get_uptime()

            page_size = perf.PageSize
            
            # [FIX] Get Disk Time, capped at 100%
            disk_activity = min(100.0, pdh_data.get('DiskTime', 0.0))

            result = SystemVitals(
                cpu_global_load=round(cpu_load, 2),
                ram_load_percent=float(mem.dwMemoryLoad),
                ram_total_mb=round(mem.ullTotalPhys / (1024 * 1024), 2),
                ram_available_mb=round(mem.ullAvailPhys / (1024 * 1024), 2),
                commit_total_mb=round((perf.CommitTotal * page_size) / (1024 * 1024), 2),
                commit_limit_mb=round((perf.CommitLimit * page_size) / (1024 * 1024), 2),
                kernel_paged_mb=round((perf.KernelPaged * page_size) / (1024 * 1024), 2),
                kernel_nonpaged_mb=round((perf.KernelNonpaged * page_size) / (1024 * 1024), 2),
                system_cache_mb=round((perf.SystemCache * page_size) / (1024 * 1024), 2),
                handle_count=int(perf.HandleCount),
                thread_count=int(perf.ThreadCount),
                process_count=int(perf.ProcessCount),
                uptime_seconds=uptime,
                disk_load_percent=round(disk_activity, 1)
            )

            raw_data = asdict(result)
            
            # Flatten advanced metrics for specific debug views if needed
            raw_data['advanced_metrics'] = {
                'interrupt_time_percent': round(pdh_data.get('Interrupts', 0.0), 2),
                'dpc_time_percent': round(pdh_data.get('DPC', 0.0), 2),
                'page_faults_sec': round(pdh_data.get('PageFaults', 0.0), 2),
                'virtual_memory_total_mb': round(mem.ullTotalVirtual / (1024 * 1024), 2),
                'virtual_memory_avail_mb': round(mem.ullAvailVirtual / (1024 * 1024), 2),
                'pagefile_total_mb': round(mem.ullTotalPageFile / (1024 * 1024), 2),
                'pagefile_avail_mb': round(mem.ullAvailPageFile / (1024 * 1024), 2),
            }

            return raw_data

        except Exception as e:
            logger.error(f"Nano scan failed: {e}", exc_info=True)
            return {
                'error': str(e),
                'timestamp': time.time()
            }

    def cleanup(self):
        if self._pdh_query:
            pdh.PdhCloseQuery(self._pdh_query)
            self._pdh_query = None
        logger.info("Nano Scanner cleanup complete")