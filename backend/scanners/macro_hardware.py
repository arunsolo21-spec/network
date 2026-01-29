import wmi
import winreg
import platform
import subprocess
import concurrent.futures
import threading
import json
import socket
import datetime
import logging
# [FIX] Import pythoncom for Threaded WMI
import pythoncom 
from typing import Dict, List, Any, Generator, Optional, Union
from dataclasses import dataclass, field, asdict

# Configure Logger
logger = logging.getLogger("JARVIS-HARDWARE")

@dataclass
class DriverInfo:
    name: str
    display_name: str
    description: str
    path: str
    type: str
    state: str
    status: str
    start_mode: str
    service_specific_exit_code: int
    exit_code: int

@dataclass
class ServiceInfo:
    name: str
    display_name: str
    process_id: int
    state: str
    status: str
    start_mode: str
    account: str
    path: str
    description: str
    dependencies: List[str]

@dataclass
class RegistryValue:
    name: str
    type: str
    value: str
    path: str

@dataclass
class ScheduledTask:
    name: str
    path: str
    state: str
    last_run_time: str
    next_run_time: str
    author: str
    trigger: str

@dataclass
class HardwareComponent:
    category: str
    name: str
    manufacturer: str
    model: str
    status: str
    properties: Dict[str, Any] = field(default_factory=dict)

class MacroHardwareScanner:
    # 1. Hardening Constants
    MAX_REG_DEPTH = 3
    MAX_REG_ITEMS = 500

    def __init__(self):
        self._hostname = socket.gethostname()
        self._perm_error_logged = False

    def _log_permission_error(self, context: str, e: Exception):
        if not self._perm_error_logged:
            logger.warning(f"[Registry Security] Access Denied during {context}: {e} (Suppressing further warnings)")
            self._perm_error_logged = True

    def get_hardware_tree(self) -> Dict[str, Any]:
        """
        Constructs a hierarchical view of the system hardware.
        """
        # [FIX] Initialize COM for this thread
        pythoncom.CoInitialize()
        
        tree = {
            'processor': [],
            'memory': [],
            'motherboard': [],
            'bios': [],
            'gpu': [],
            'network_adapter': []
        }
        
        try:
            c = wmi.WMI()
            
            # Processor
            for cpu in c.Win32_Processor():
                tree['processor'].append(asdict(HardwareComponent(
                    category='Processor',
                    name=cpu.Name,
                    manufacturer=cpu.Manufacturer,
                    model=cpu.Caption,
                    status=cpu.Status,
                    properties={
                        'cores': cpu.NumberOfCores,
                        'threads': cpu.NumberOfLogicalProcessors,
                        'max_clock': f"{cpu.MaxClockSpeed} MHz",
                        'socket': cpu.SocketDesignation
                    }
                )))

            # GPU
            for gpu in c.Win32_VideoController():
                tree['gpu'].append(asdict(HardwareComponent(
                    category='GPU',
                    name=gpu.Name,
                    manufacturer=gpu.AdapterCompatibility or "Unknown",
                    model=gpu.VideoProcessor or "Unknown",
                    status=gpu.Status,
                    properties={
                        'ram': f"{int(gpu.AdapterRAM or 0) / (1024**2):.0f} MB",
                        'driver_version': gpu.DriverVersion,
                        'resolution': f"{gpu.CurrentHorizontalResolution}x{gpu.CurrentVerticalResolution}"
                    }
                )))

            # Motherboard
            for board in c.Win32_BaseBoard():
                tree['motherboard'].append(asdict(HardwareComponent(
                    category='Motherboard',
                    name=board.Product,
                    manufacturer=board.Manufacturer,
                    model=board.Version,
                    status=board.Status,
                    properties={'serial': board.SerialNumber}
                )))

            # BIOS
            for bios in c.Win32_BIOS():
                tree['bios'].append(asdict(HardwareComponent(
                    category='BIOS',
                    name=bios.Name,
                    manufacturer=bios.Manufacturer,
                    model=bios.Version,
                    status=bios.Status,
                    properties={'serial': bios.SerialNumber}
                )))

        except Exception as e:
            logger.error(f"WMI Scan Error: {e}")
        finally:
            # [FIX] Uninitialize COM
            pythoncom.CoUninitialize()

        return tree

    def stream_services(self) -> Generator[Dict[str, Any], None, None]:
        # [FIX] Initialize COM for this thread
        pythoncom.CoInitialize()
        try:
            c = wmi.WMI()
            for s in c.Win32_Service():
                yield {
                    'type': 'service_update',
                    'data': asdict(ServiceInfo(
                        name=s.Name,
                        display_name=s.DisplayName,
                        process_id=s.ProcessId,
                        state=s.State,
                        status=s.Status,
                        start_mode=s.StartMode,
                        account=s.StartName,
                        path=s.PathName or "",
                        description=s.Description or "",
                        dependencies=[] 
                    ))
                }
        except Exception:
            pass
        finally:
            pythoncom.CoUninitialize()

    def stream_drivers(self) -> Generator[Dict[str, Any], None, None]:
        # [FIX] Initialize COM for this thread
        pythoncom.CoInitialize()
        try:
            c = wmi.WMI()
            count = 0
            for d in c.Win32_SystemDriver():
                count += 1
                if count > 200: break 
                
                yield {
                    'type': 'driver_update',
                    'data': asdict(DriverInfo(
                        name=d.Name,
                        display_name=d.DisplayName,
                        description=d.Description or "",
                        path=d.PathName or "",
                        type=d.ServiceType or "",
                        state=d.State,
                        status=d.Status,
                        start_mode=d.StartMode,
                        service_specific_exit_code=d.ServiceSpecificExitCode,
                        exit_code=d.ExitCode
                    ))
                }
        except Exception:
            pass
        finally:
            pythoncom.CoUninitialize()
            
    def stream_startup_apps(self) -> Generator[Dict[str, Any], None, None]:
        # [FIX] Initialize COM for this thread
        pythoncom.CoInitialize()
        try:
            c = wmi.WMI()
            for s in c.Win32_StartupCommand():
                yield {
                    'type': 'startup_item',
                    'data': {
                        'name': s.Name,
                        'command': s.Command,
                        'location': s.Location,
                        'user': s.User
                    }
                }
        except Exception:
            pass
        finally:
            pythoncom.CoUninitialize()

    def scan_scheduled_tasks(self) -> Generator[Dict[str, Any], None, None]:
        try:
            cmd = "Get-ScheduledTask | Select-Object TaskName,TaskPath,State | ConvertTo-Json"
            result = subprocess.run(["powershell", "-Command", cmd], capture_output=True, text=True)
            if result.returncode == 0:
                tasks = json.loads(result.stdout)
                if isinstance(tasks, dict): tasks = [tasks] 
                
                for t in tasks:
                    yield {
                        'type': 'scheduled_task',
                        'data': {
                            'name': t.get('TaskName'),
                            'path': t.get('TaskPath'),
                            'state': t.get('State')
                        }
                    }
        except Exception:
            pass

    def get_installed_software(self) -> List[Dict[str, Any]]:
        software = []
        roots = [
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall")
        ]

        for root, subkey_path in roots:
            try:
                with winreg.OpenKey(root, subkey_path) as key:
                    num_subkeys = winreg.QueryInfoKey(key)[0]
                    limit = min(num_subkeys, self.MAX_REG_ITEMS)
                    
                    for i in range(limit):
                        try:
                            subkey_name = winreg.EnumKey(key, i)
                            with winreg.OpenKey(key, subkey_name) as subkey:
                                try:
                                    name = self._safe_reg_read(subkey, "DisplayName")
                                    if not name: continue
                                    
                                    software.append({
                                        'name': name,
                                        'version': self._safe_reg_read(subkey, "DisplayVersion"),
                                        'publisher': self._safe_reg_read(subkey, "Publisher"),
                                        'install_date': self._safe_reg_read(subkey, "InstallDate"),
                                        'install_location': self._safe_reg_read(subkey, "InstallLocation"),
                                        'uninstall_string': self._safe_reg_read(subkey, "UninstallString"),
                                        'source': 'Registry'
                                    })
                                except OSError:
                                    continue
                        except OSError as e:
                            self._log_permission_error(f"EnumKey at index {i}", e)
                            continue
            except OSError as e:
                self._log_permission_error(f"OpenKey {subkey_path}", e)
                continue

        return sorted(software, key=lambda x: x['name'])

    def _safe_reg_read(self, key, value_name) -> str:
        try:
            return str(winreg.QueryValueEx(key, value_name)[0])
        except OSError:
            return ""

    def run_full_audit(self) -> Generator[Dict[str, Any], None, None]:
        yield {'type': 'audit_start', 'timestamp': datetime.datetime.now().isoformat()}
        
        yield {'type': 'hardware_tree', 'data': self.get_hardware_tree()}
        
        yield from self.stream_startup_apps()
        
        yield from self.stream_drivers()
        
        yield from self.stream_services()
        
        installed = self.get_installed_software()
        chunk_size = 10
        for i in range(0, len(installed), chunk_size):
            yield {
                'type': 'software_list_chunk',
                'data': installed[i:i + chunk_size],
                'progress': min(100, int((i / len(installed)) * 100))
            }

        yield from self.scan_scheduled_tasks()
        
        yield {'type': 'audit_complete', 'timestamp': datetime.datetime.now().isoformat()}