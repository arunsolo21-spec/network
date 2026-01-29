import sys
import ctypes
import os
import logging

# Configure Logger
logger = logging.getLogger("JARVIS-SECURE")

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except:
        return False

def require_admin():
    if not is_admin():
        logger.warning("="*60)
        logger.warning(" [WARNING] RUNNING IN RESTRICTED MODE")
        logger.warning(" To enable Deep Scans & Process Killing:")
        logger.warning(" 1. Close this terminal")
        logger.warning(" 2. Right-click VS Code -> 'Run as Administrator'")
        logger.warning(" 3. Run this script again")
        logger.warning("="*60)
        return False
    return True

def secure_environment():
    if is_admin():
        try:
            import win32security
            import win32api
            import win32con
            
            flags = win32security.TOKEN_ADJUST_PRIVILEGES | win32security.TOKEN_QUERY
            token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), flags)
            priv_id = win32security.LookupPrivilegeValue(None, win32security.SE_DEBUG_NAME)
            
            privilege = [(priv_id, win32con.SE_PRIVILEGE_ENABLED)]
            win32security.AdjustTokenPrivileges(token, 0, privilege)
            logger.info("[+] SeDebugPrivilege enabled successfully.")
            return True
        except ImportError:
            logger.error("[!] pywin32 not found. Cannot enable SeDebugPrivilege.")
            return False
        except Exception as e:
            logger.error(f"[!] Failed to enable debug privileges: {e}")
            return False
    return False