import sys
import ctypes
import os

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except:
        return False

def require_admin():
    if not is_admin():
        print("\n" + "="*60)
        print(" [WARNING] RUNNING IN RESTRICTED MODE")
        print(" To enable Deep Scans & Process Killing:")
        print(" 1. Close this terminal")
        print(" 2. Right-click VS Code -> 'Run as Administrator'")
        print(" 3. Run this script again")
        print("="*60 + "\n")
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
            return True
        except ImportError:
            print("[!] pywin32 not found. Cannot enable SeDebugPrivilege.")
            return False
        except Exception as e:
            print(f"[!] Failed to enable debug privileges: {e}")
            return False
    return False
