from enum import Enum
from typing import Dict, Any, List, Optional, Union
from dataclasses import dataclass, asdict
import json
import time

class PacketType(str, Enum):
    HANDSHAKE_ACK = "HANDSHAKE_ACK"
    SYSTEM_IDENTITY = "SYSTEM_IDENTITY"
    SYSTEM_HANDSHAKE = "SYSTEM_HANDSHAKE"
    ERROR = "ERROR"
    PONG = "PONG"
    
    VITALS = "VITALS"
    NETWORK_FAST = "NETWORK_FAST"
    NETWORK_GLOBAL = "NETWORK_GLOBAL"
    
    PROCESS_BATCH = "PROCESS_BATCH"
    SERVICE_UPDATE = "SERVICE_UPDATE"
    DRIVER_UPDATE = "DRIVER_UPDATE"
    STARTUP_ITEM = "STARTUP_ITEM"
    SCHEDULED_TASK = "SCHEDULED_TASK"
    
    PHYSICAL_DISK = "PHYSICAL_DISK"
    LOGICAL_VOLUME = "LOGICAL_VOLUME"
    LARGE_FILE = "LARGE_FILE"
    STORAGE_COMPLETE = "STORAGE_COMPLETE"
    
    HARDWARE_TREE = "HARDWARE_TREE"
    SOFTWARE_CHUNK = "SOFTWARE_CHUNK"
    SOFTWARE_LIST_CHUNK = "SOFTWARE_LIST_CHUNK"
    AUDIT_COMPLETE = "AUDIT_COMPLETE"
    BATCH_UPDATE = "BATCH_UPDATE"

@dataclass
class Packet:
    type: PacketType
    payload: Union[Dict, List, str, int, float]
    timestamp: float = 0.0
    
    def __post_init__(self):
        if self.timestamp == 0.0:
            self.timestamp = time.time()

    def to_dict(self) -> Dict[str, Any]:
        """
        Converts the packet to a standardized dictionary format.
        Used when the socket sender handles serialization.
        """
        return {
            't': self.type.value,
            'd': self.payload,
            'ts': self.timestamp
        }

    def to_json(self) -> str:
        """
        Serialized JSON string of the packet.
        """
        return json.dumps(self.to_dict())

    # --- FACTORY METHODS ---

    @staticmethod
    def create(packet_type: PacketType, payload: Any) -> 'Packet':
        """Generic factory for any packet type."""
        return Packet(type=packet_type, payload=payload)

    @staticmethod
    def create_handshake_ack(message: str = "Connected") -> 'Packet':
        return Packet(
            type=PacketType.HANDSHAKE_ACK,
            payload={'msg': message}
        )

    @staticmethod
    def create_vitals(cpu: float, ram: float, uptime: float, raw_data: Dict) -> 'Packet':
        return Packet(
            type=PacketType.VITALS,
            payload={
                'c': cpu,
                'r': ram,
                'u': uptime,
                'raw': raw_data
            }
        )

    @staticmethod
    def create_network_global(data: Dict) -> 'Packet':
        return Packet(
            type=PacketType.NETWORK_GLOBAL,
            payload=data
        )

    @staticmethod
    def create_process_batch(processes: List[Dict], total_count: int) -> 'Packet':
        return Packet(
            type=PacketType.PROCESS_BATCH,
            payload={
                'items': processes,
                'total': total_count
            }
        )

    @staticmethod
    def create_batch(packets: List[Union['Packet', Dict]]) -> 'Packet':
        """
        Wraps multiple packets into a single BATCH_UPDATE packet.
        Accepts both Packet objects and raw dictionaries.
        """
        items = []
        for p in packets:
            if isinstance(p, Packet):
                items.append(p.to_dict())
            else:
                # Assume it's already a dict, possibly needing normalization
                items.append(p)
                
        return Packet(
            type=PacketType.BATCH_UPDATE,
            payload=items
        )

    @staticmethod
    def create_error(code: int, message: str) -> 'Packet':
        return Packet(
            type=PacketType.ERROR,
            payload={
                'code': code,
                'msg': message
            }
        )

    @staticmethod
    def create_system_identity(hostname: str, os_name: str, boot_time: float) -> 'Packet':
        return Packet(
            type=PacketType.SYSTEM_IDENTITY,
            payload={
                'host': hostname,
                'os': os_name,
                'boot': boot_time
            }
        )

class CommandParser:
    @staticmethod
    def parse(raw_msg: str) -> Dict[str, Any]:
        try:
            data = json.loads(raw_msg)
            return {
                'action': data.get('action', 'UNKNOWN'),
                'params': data.get('params', {})
            }
        except json.JSONDecodeError:
            return {'action': 'ERROR', 'params': {'msg': 'Invalid JSON'}}

    @staticmethod
    def validate_action(action: str) -> bool:
        valid_actions = {
            'PING', 
            'START_AUDIT', 
            'START_DEEP_SCAN', 
            'GET_STATUS',
            'SET_CONFIG'
        }
        return action in valid_actions