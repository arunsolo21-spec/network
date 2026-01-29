import subprocess
import sys
import time
import os
import socket
import webbrowser
import importlib.util
from pathlib import Path

# --- CONFIGURATION ---
LAUNCHER_DIR = Path(__file__).resolve().parent
BACKEND_DIR = LAUNCHER_DIR / "backend"
SCRIPT_PATH = BACKEND_DIR / "core" / "main.py"
HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"

REQUIRED_MODULES = [
    "fastapi", "uvicorn", "psutil", "wmi", "win32api", "win32security", "pythoncom"
]

def check_dependencies():
    """Verifies that all required system libraries are installed."""
    print("[*] Verifying System Integrity...")
    missing = []
    
    # Map import names to pip package names if they differ
    package_map = {
        "win32api": "pywin32",
        "win32security": "pywin32",
        "pythoncom": "pywin32"
    }

    for module in REQUIRED_MODULES:
        if importlib.util.find_spec(module) is None:
            # Check if it's a win32 sub-module which might be hidden
            try:
                __import__(module)
            except ImportError:
                missing.append(package_map.get(module, module))
    
    # Remove duplicates
    missing = list(set(missing))

    if missing:
        print("\n[!] CRITICAL: Missing Core Components.")
        print(f"    Please run the following command to repair:")
        print(f"\n    pip install {' '.join(missing)}")
        print("\n")
        input("Press Enter to exit...")
        sys.exit(1)

def wait_for_server(host, port, timeout=10):
    """Polls the server port until it accepts connections."""
    start_time = time.time()
    while time.time() - start_time < timeout:
        try:
            with socket.create_connection((host, port), timeout=1):
                return True
        except (OSError, ConnectionRefusedError):
            time.sleep(0.5)
    return False

def main():
    os.system('cls' if os.name == 'nt' else 'clear')
    print("""
    ╔════════════════════════════════════════╗
    ║      JARVIS NEURAL CORE  v3.3          ║
    ║      System Initialization...          ║
    ╚════════════════════════════════════════╝
    """)

    # 1. Integrity Checks
    if not SCRIPT_PATH.exists():
        print(f"[!] ERROR: Core file missing at {SCRIPT_PATH}")
        input("Press Enter to exit...")
        return
    
    check_dependencies()

    print(f"[*] Core Target: {SCRIPT_PATH.name}")
    
    # 2. Prepare Environment
    env = os.environ.copy()
    current_path = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(BACKEND_DIR) + os.pathsep + current_path

    try:
        # 3. Launch Backend
        print("[*] Igniting Backend Engine...")
        process = subprocess.Popen(
            [sys.executable, str(SCRIPT_PATH)],
            cwd=str(BACKEND_DIR),
            env=env,
            stdout=sys.stdout,
            stderr=sys.stderr,
            text=True
        )
        
        print(f"[+] Engine running (PID: {process.pid})")
        
        # 4. Smart Wait for Connection
        print("[*] Establishing Uplink...", end="", flush=True)
        if wait_for_server(HOST, PORT):
            print(" CONNECTED.")
            print(f"[+] Interface: {URL}")
            try:
                webbrowser.open(URL)
            except Exception:
                print(f"[!] Failed to auto-open browser. Please visit {URL}")
        else:
            print("\n[!] TIMEOUT: Backend is taking too long to respond.")
            print("    Check the console logs above for errors.")
        
        print("\n[ SYSTEM ONLINE ] Press Ctrl+C to shutdown.")
        
        # 5. Monitor Loop
        while True:
            time.sleep(1)
            if process.poll() is not None:
                print("\n[!] CRITICAL: Backend process died unexpectedly.")
                break

    except KeyboardInterrupt:
        print("\n\n[*] Shutdown Signal Received...")
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
        print("[*] System Halted.")
        
    except Exception as e:
        print(f"\n[!] UNEXPECTED ERROR: {e}")
        if 'process' in locals():
            process.kill()
        input("Press Enter to exit...")

if __name__ == "__main__":
    main()