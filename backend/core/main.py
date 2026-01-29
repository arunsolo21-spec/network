import sys
import os
import logging
import uvicorn
import psutil
import json
import time
import platform
from typing import Union, List
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Body, HTTPException, Request, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

# --- SECURITY CONFIGURATION ---
API_TOKEN = "JARVIS_SECURE_TOKEN_V1"

# --- PATH INJECTION ---
# Resolve paths relative to this file (backend/core/main.py)
CORE_DIR = Path(__file__).resolve().parent
BACKEND_DIR = CORE_DIR.parent
ROOT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = ROOT_DIR / "frontend"

# Ensure backend modules are discoverable
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(CORE_DIR))

# --- LOGGING SETUP ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("JARVIS-CORE")

# --- PLATFORM SAFETY CHECK ---
if platform.system() != "Windows":
    logger.critical("❌ STARTUP ABORTED: This system is designed for Windows only.")
    sys.exit(1)

# --- CORE IMPORTS ---
try:
    from loop import SystemEventLoop
    from protocol import CommandParser, Packet, PacketType
    from privileges import secure_environment
except ImportError as e:
    logger.critical(f"Backend Integrity Error: {e}")
    sys.exit(1)

# --- DATA MODELS ---
class KillRequest(BaseModel):
    pid: int

class ServiceState:
    loop: SystemEventLoop = None
    active_connections: list[WebSocket] = []

state = ServiceState()

async def broadcast(message: Union[dict, Packet]):
    """
    Push updates to all connected clients.
    Automatically serializes Packet objects to JSON.
    """
    if not state.active_connections: return
    
    try:
        # Serializer: Handle Packet objects vs Legacy Dicts
        if isinstance(message, Packet):
            msg_text = message.to_json()
        else:
            msg_text = json.dumps(message)

        # Broadcast to all active clients
        for ws in state.active_connections[:]:
            try:
                await ws.send_text(msg_text)
            except Exception as e:
                logger.warning(f"Broadcast error (dropping client): {e}")
                if ws in state.active_connections:
                    state.active_connections.remove(ws)
    except Exception as e:
        logger.error(f"Serialization error: {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Secure Environment (Privilege Check)
    secure_environment()
    
    # 2. Start Event Loop
    state.loop = SystemEventLoop(websocket_broadcaster=broadcast)
    await state.loop.start()
    logger.info("System Loop Started")
    
    yield
    
    # 3. Cleanup on Shutdown
    logger.info("System Loop Stopping...")
    await state.loop.stop()

app = FastAPI(lifespan=lifespan)

# --- CORS & MIDDLEWARE ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows local development (file:// or localhost)
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- API ENDPOINTS ---

@app.get("/api/health")
async def health():
    return {"status": "online", "system": "JARVIS-CORE", "secured": True}

@app.post("/api/kill")
async def kill_process(req: KillRequest, request: Request):
    # Security: Localhost Only
    if request.client.host != "127.0.0.1":
        logger.warning(f"Unauthorized kill attempt from {request.client.host}")
        raise HTTPException(status_code=403, detail="Action restricted to localhost")

    if req.pid <= 0:
        raise HTTPException(status_code=400, detail="Invalid PID")

    try:
        proc = psutil.Process(req.pid)
        proc.terminate()
        logger.info(f"Terminated process PID {req.pid}")
        return {"status": "success", "pid": req.pid, "message": "Terminated"}
    except psutil.NoSuchProcess:
        raise HTTPException(status_code=404, detail="Process not found")
    except psutil.AccessDenied:
        raise HTTPException(status_code=403, detail="Access denied")
    except Exception as e:
        logger.error(f"Kill failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket, token: str = Query(None)):
    # 1. Security Check
    if token != API_TOKEN:
        logger.warning("WebSocket connection rejected: Invalid Token")
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    state.active_connections.append(websocket)
    logger.info("Client connected to Neural Link")
    
    try:
        # 2. Initial Handshake
        handshake = Packet.create_handshake_ack("Core Identity Verified")
        await websocket.send_text(handshake.to_json())
        
        # 3. Command Loop
        while True:
            data = await websocket.receive_text()
            cmd = CommandParser.parse(data)
            action = cmd.get('action')
            
            if action == 'PING':
                pong = Packet.create(PacketType.PONG, int(time.time()))
                await websocket.send_text(pong.to_json())
            
            # Hook Frontend commands to Backend Loop logic
            elif action == 'START_AUDIT' and state.loop:
                state.loop.trigger_audit()
                
            elif action == 'START_DEEP_SCAN' and state.loop:
                state.loop.trigger_deep_scan()

    except WebSocketDisconnect:
        logger.info("Client disconnected")
        if websocket in state.active_connections:
            state.active_connections.remove(websocket)
    except Exception as e:
        logger.error(f"WebSocket Error: {e}")
        if websocket in state.active_connections:
            state.active_connections.remove(websocket)

# --- STATIC FILE SERVING (FRONTEND) ---

@app.get("/")
async def serve_index():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return JSONResponse({"error": "UI Missing - Check frontend folder"}, 404)

# Serve assets (JS, CSS) if the folder exists
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend")

if __name__ == "__main__":
    # Ensure correct working directory for imports
    os.chdir(str(BACKEND_DIR))
    logger.info(f"Starting Core on http://0.0.0.0:8000 (Token required)")
    uvicorn.run("core.main:app", host="0.0.0.0", port=8000, reload=False)