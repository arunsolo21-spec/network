import os
import sys
import ctypes
import ctypes.wintypes
import pathlib
import shutil
import time
import threading
import concurrent.futures
# [FIX] Import pythoncom for Threaded WMI
import pythoncom
from typing import Dict, List, Any, Generator, Optional, Tuple
from dataclasses import dataclass, asdict, field

kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
StorageDeviceProperty = 0

class STORAGE_PROPERTY_QUERY(ctypes.Structure):
    _fields_ = [
        ("PropertyId", ctypes.wintypes.DWORD),
        ("QueryType", ctypes.wintypes.DWORD),
        ("AdditionalParameters", ctypes.wintypes.BYTE * 1)
    ]

class STORAGE_DEVICE_DESCRIPTOR(ctypes.Structure):
    _fields_ = [
        ("Version", ctypes.wintypes.DWORD),
        ("Size", ctypes.wintypes.DWORD),
        ("DeviceType", ctypes.wintypes.BYTE),
        ("DeviceTypeModifier", ctypes.wintypes.BYTE),
        ("RemovableMedia", ctypes.wintypes.BOOLEAN),
        ("CommandQueueing", ctypes.wintypes.BOOLEAN),
        ("VendorIdOffset", ctypes.wintypes.DWORD),
        ("ProductIdOffset", ctypes.wintypes.DWORD),
        ("ProductRevisionOffset", ctypes.wintypes.DWORD),
        ("SerialNumberOffset", ctypes.wintypes.DWORD),
        ("BusType", ctypes.wintypes.DWORD),
        ("RawPropertiesLength", ctypes.wintypes.DWORD),
        ("RawDeviceProperties", ctypes.wintypes.BYTE * 1)
    ]

@dataclass
class DiskInfo:
    id: int
    device_path: str
    media_type: str = "Unknown"
    bus_type: str = "Unknown"
    capacity_bytes: int = 0
    model: str = "Generic Disk"
    serial: str = ""
    partitions: List[str] = field(default_factory=list)

class DeepStorageScanner:
    def __init__(self):
        self._stop_event = threading.Event()

    def stop_scan(self):
        """Signals the running scan to abort immediately."""
        self._stop_event.set()

    def _get_bus_type_str(self, bus_type_code: int) -> str:
        types = {
            0: "Unknown", 1: "SCSI", 2: "ATAPI", 3: "ATA", 4: "IEEE 1394",
            5: "SSA", 6: "Fibre Channel", 7: "USB", 8: "RAID", 9: "iSCSI",
            10: "SAS", 11: "SATA", 12: "SD", 13: "MMC", 14: "Virtual", 15: "File Backed Virtual"
        }
        return types.get(bus_type_code, "Other")

    def get_physical_disk_info(self, disk_index: int) -> Optional[DiskInfo]:
        device_path = f"\\\\.\\PhysicalDrive{disk_index}"
        
        try:
            handle = kernel32.CreateFileW(
                device_path,
                0, # No access required for query
                0x00000001 | 0x00000002, # FILE_SHARE_READ | FILE_SHARE_WRITE
                None,
                3, # OPEN_EXISTING
                0,
                None
            )

            if handle == -1:
                return None

            query = STORAGE_PROPERTY_QUERY()
            query.PropertyId = StorageDeviceProperty
            query.QueryType = 0 # PropertyStandardQuery

            descriptor = STORAGE_DEVICE_DESCRIPTOR()
            bytes_returned = ctypes.wintypes.DWORD()

            # First call to get size
            success = kernel32.DeviceIoControl(
                handle,
                IOCTL_STORAGE_QUERY_PROPERTY,
                ctypes.byref(query),
                ctypes.sizeof(query),
                ctypes.byref(descriptor),
                ctypes.sizeof(descriptor),
                ctypes.byref(bytes_returned),
                None
            )

            if not success:
                kernel32.CloseHandle(handle)
                return None

            # Allocate full buffer
            buffer_size = descriptor.Size
            buffer = (ctypes.c_byte * buffer_size)()
            
            success = kernel32.DeviceIoControl(
                handle,
                IOCTL_STORAGE_QUERY_PROPERTY,
                ctypes.byref(query),
                ctypes.sizeof(query),
                buffer,
                buffer_size,
                ctypes.byref(bytes_returned),
                None
            )
            
            kernel32.CloseHandle(handle)

            if not success:
                return None

            # Parse Descriptor
            desc = ctypes.cast(buffer, ctypes.POINTER(STORAGE_DEVICE_DESCRIPTOR)).contents
            
            def get_str(offset):
                if offset == 0: return ""
                # Strings are null terminated in the buffer after the struct
                addr = ctypes.addressof(desc) + offset
                return ctypes.string_at(addr).decode('utf-8', errors='ignore').strip()

            vendor = get_str(desc.VendorIdOffset)
            product = get_str(desc.ProductIdOffset)
            model = f"{vendor} {product}".strip() or "Generic Disk"
            
            return DiskInfo(
                id=disk_index,
                device_path=device_path,
                bus_type=self._get_bus_type_str(desc.BusType),
                model=model,
                serial=get_str(desc.SerialNumberOffset)
            )

        except Exception:
            return None

    def scan_physical_drives(self) -> Generator[Dict[str, Any], None, None]:
        # [FIX] Initialize COM for this thread
        pythoncom.CoInitialize()
        try:
            # WMI Fallback/Augmentation for size
            import wmi
            c = wmi.WMI()
            for disk in c.Win32_DiskDrive():
                if self._stop_event.is_set():
                    return
                
                try:
                    idx = int(disk.Index)
                    info = self.get_physical_disk_info(idx)
                    
                    if not info:
                        info = DiskInfo(id=idx, device_path=f"\\\\.\\PhysicalDrive{idx}")
                    
                    info.capacity_bytes = int(disk.Size) if disk.Size else 0
                    info.model = disk.Model or info.model
                    info.media_type = disk.MediaType or "Fixed Hard Disk Media"
                    
                    yield {
                        'type': 'PHYSICAL_DISK',
                        'id': info.id,
                        'capacity_bytes': info.capacity_bytes,
                        'details': asdict(info)
                    }
                except ValueError:
                    continue
        except ImportError:
            pass
        except Exception:
            pass
        finally:
            # [FIX] Uninitialize COM
            pythoncom.CoUninitialize()

    def scan_logical_volumes(self) -> Generator[Dict[str, Any], None, None]:
        drives = [f"{d}:\\" for d in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{d}:")]
        
        for drive in drives:
            if self._stop_event.is_set():
                return

            try:
                usage = shutil.disk_usage(drive)
                yield {
                    'type': 'LOGICAL_VOLUME',
                    'mount': drive,
                    'total': usage.total,
                    'used': usage.used,
                    'free': usage.free,
                    'percent': round((usage.used / usage.total) * 100, 1)
                }
            except Exception:
                continue

    def scan_large_files(self, root_path: str, limit: int = 50, min_size_mb: int = 100) -> Generator[Dict[str, Any], None, None]:
        min_bytes = min_size_mb * 1024 * 1024
        count = 0
        
        try:
            for root, dirs, files in os.walk(root_path):
                if self._stop_event.is_set():
                    return

                # Optimize: Skip system/hidden folders
                if '$' in root or 'Windows' in root:
                    continue
                    
                for name in files:
                    if self._stop_event.is_set():
                        return
                        
                    try:
                        fpath = os.path.join(root, name)
                        # Quick stat
                        size = os.path.getsize(fpath)
                        
                        if size > min_bytes:
                            count += 1
                            yield {
                                'type': 'LARGE_FILE_FOUND',
                                'path': fpath,
                                'size_bytes': size,
                                'extension': os.path.splitext(name)[1].lower()
                            }
                            if count >= limit:
                                return
                    except (OSError, PermissionError):
                        continue
        except Exception:
            pass

    def get_shadow_copies(self) -> List[Dict[str, str]]:
        if self._stop_event.is_set():
            return []

        # Uses vssadmin (Requires Admin)
        shadows = []
        try:
            import subprocess
            cmd = "vssadmin list shadows"
            result = subprocess.run(cmd, capture_output=True, text=True, shell=True)
            
            current_shadow = {}
            for line in result.stdout.splitlines():
                if self._stop_event.is_set():
                    break

                line = line.strip()
                if "Shadow Copy ID:" in line:
                    if current_shadow: shadows.append(current_shadow)
                    current_shadow = {'id': line.split(':')[1].strip()}
                elif "Original Volume:" in line:
                    current_shadow['volume'] = line.split(':')[1].strip()
                elif "Creation Time:" in line:
                    current_shadow['created'] = line.split('Time:')[1].strip()
            if current_shadow: shadows.append(current_shadow)
        except:
            pass
        return shadows

    def run_deep_scan(self) -> Generator[Dict[str, Any], None, None]:
        # Reset stop event at start of new run
        self._stop_event.clear()
        
        yield {'type': 'storage_scan_start', 'timestamp': time.time()}
        
        if not self._stop_event.is_set():
            yield from self.scan_logical_volumes()
        
        if not self._stop_event.is_set():
            yield from self.scan_physical_drives()
        
        if not self._stop_event.is_set():
            shadows = self.get_shadow_copies()
            if shadows:
                yield {'type': 'shadow_copies', 'count': len(shadows), 'data': shadows}
            
        # Prioritize user directories for large file scan
        user_profile = os.environ.get('USERPROFILE')
        scan_roots = [
            os.path.join(user_profile, 'Downloads'),
            os.path.join(user_profile, 'Documents'),
            os.path.join(user_profile, 'Desktop'),
            os.path.join(user_profile, 'Videos'),
            "C:\\"
        ]
        
        # Filter existing
        scan_roots = [p for p in scan_roots if p and os.path.exists(p)]
        
        for root in scan_roots:
            if self._stop_event.is_set():
                break
            yield from self.scan_large_files(root, limit=20)

        yield {'type': 'storage_scan_complete', 'timestamp': time.time()}