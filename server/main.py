
"""WiFiTalk cloud registration and call-signalling server."""

import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


DB_PATH = os.environ.get("DATABASE_PATH", "wifitalk.db")
DB_DIR = os.path.dirname(os.path.abspath(DB_PATH))
os.makedirs(DB_DIR, exist_ok=True)

app = FastAPI(title="WiFiTalk Cloud Server", version="1.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

online_users: dict[str, WebSocket] = {}


@contextmanager
def get_db():
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database():
    with get_db() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                number TEXT UNIQUE NOT NULL,
                token TEXT UNIQUE NOT NULL,
                created_at INTEGER NOT NULL
            )
        """)


initialize_database()


class VerifyRequest(BaseModel):
    token: str


def find_user(number: str):
    with get_db() as connection:
        return connection.execute(
            "SELECT id, number, token FROM users WHERE number = ?",
            (number,)
        ).fetchone()


@app.get("/")
async def home():
    return {
        "app": "WiFiTalk",
        "status": "online",
        "online_users": len(online_users),
        "voice_audio_enabled": False,
        "message": "Registration and signalling server is running."
    }


@app.get("/api/health")
async def health():
    return {
        "ok": True,
        "online_users": len(online_users)
    }


@app.post("/api/activate")
async def activate():
    token = secrets.token_urlsafe(32)
    temporary_number = "pending-" + secrets.token_hex(16)

    try:
        with get_db() as connection:
            cursor = connection.execute(
                """INSERT INTO users(number, token, created_at)
                   VALUES (?, ?, ?)""",
                (temporary_number, token, int(time.time()))
            )

            user_id = cursor.lastrowid
            number = str(user_id).zfill(6)

            connection.execute(
                "UPDATE users SET number = ? WHERE id = ?",
                (number, user_id)
            )

    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=500,
            detail="Could not create account"
        ) from exc

    return {
        "success": True,
        "number": number,
        "token": token
    }


@app.post("/api/verify")
async def verify_account(request: VerifyRequest):
    with get_db() as connection:
        user = connection.execute(
            "SELECT number FROM users WHERE token = ?",
            (request.token,)
        ).fetchone()

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid account token"
        )

    return {
        "success": True,
        "number": user["number"]
    }


@app.get("/api/users/{number}")
async def lookup_user(number: str):
    if not number.isdigit():
        raise HTTPException(
            status_code=400,
            detail="Number must contain digits only"
        )

    user = find_user(number)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="Number not registered"
        )

    return {
        "number": user["number"],
        "online": number in online_users
    }


async def send_to_user(number: str, payload: dict[str, Any]) -> bool:
    socket = online_users.get(number)

    if socket is None:
        return False

    try:
        await socket.send_json(payload)
        return True

    except Exception:
        if online_users.get(number) is socket:
            online_users.pop(number, None)
        return False


@app.websocket("/ws/{number}/{token}")
async def websocket_endpoint(
    websocket: WebSocket,
    number: str,
    token: str
):
    with get_db() as connection:
        user = connection.execute(
            """SELECT number FROM users
               WHERE number = ? AND token = ?""",
            (number, token)
        ).fetchone()

    if user is None:
        await websocket.close(
            code=1008,
            reason="Invalid account"
        )
        return

    await websocket.accept()

    previous_socket = online_users.get(number)
    online_users[number] = websocket

    if previous_socket is not None:
        try:
            await previous_socket.close(
                code=4001,
                reason="Connected from another device"
            )
        except Exception:
            pass

    try:
        await websocket.send_json({
            "type": "ready",
            "number": number
        })

        while True:
            message = await websocket.receive_json()

            if not isinstance(message, dict):
                await websocket.send_json({
                    "type": "error",
                    "message": "Invalid message"
                })
                continue

            message_type = str(message.get("type", ""))
            target = str(message.get("to", ""))

            allowed_types = {
                "call",
                "accept",
                "reject",
                "hangup",
                "offer",
                "answer",
                "ice"
            }

            if message_type not in allowed_types:
                await websocket.send_json({
                    "type": "error",
                    "message": "Unsupported signal type"
                })
                continue

            if (
                not target.isdigit()
                or len(target) > 12
                or target == number
            ):
                await websocket.send_json({
                    "type": "error",
                    "message": "Invalid destination number"
                })
                continue

            target_user = find_user(target)

            if target_user is None:
                await websocket.send_json({
                    "type": "error",
                    "message": "Number not registered"
                })
                continue

            payload = {
                "type": message_type,
                "from": number,
                "data": message.get("data")
            }

            delivered = await send_to_user(target, payload)

            if not delivered:
                await websocket.send_json({
                    "type": "error",
                    "message": "User is offline"
                })

    except WebSocketDisconnect:
        pass

    except Exception:
        try:
            await websocket.close(
                code=1003,
                reason="Invalid or interrupted session"
            )
        except Exception:
            pass

    finally:
        if online_users.get(number) is websocket:
            online_users.pop(number, None)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        reload=False
    )
