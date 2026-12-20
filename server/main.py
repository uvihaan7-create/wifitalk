import os, sqlite3, json, secrets, time
from contextlib import contextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DB_PATH = os.getenv("DATABASE_PATH", "wifitalk.db")
app = FastAPI(title="WiFiTalk Cloud Signalling Server", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

online = {}
call_rooms = {}

@contextmanager
def db():
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()

def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            number TEXT UNIQUE NOT NULL,
            token TEXT UNIQUE NOT NULL,
            created_at INTEGER NOT NULL
        )""")

init_db()

class Auth(BaseModel):
    token: str

@app.get("/")
def health():
    return {"service":"WiFiTalk","status":"online","note":"Signalling server; audio media requires WebRTC media integration."}

@app.post("/api/activate")
def activate():
    token = secrets.token_urlsafe(32)
    with db() as con:
        cur = con.execute("INSERT INTO users(number, token, created_at) VALUES('', ?, ?)", (token, int(time.time())))
        number = str(cur.lastrowid).zfill(6)
        con.execute("UPDATE users SET number=? WHERE id=?", (number, cur.lastrowid))
    return {"number": number, "token": token}

@app.post("/api/verify")
def verify(data: Auth):
    with db() as con:
        row = con.execute("SELECT number FROM users WHERE token=?", (data.token,)).fetchone()
    if not row:
        raise HTTPException(401, "Invalid account token")
    return {"number": row["number"]}

@app.get("/api/users/{number}")
def lookup(number: str):
    with db() as con:
        row = con.execute("SELECT number FROM users WHERE number=?", (number,)).fetchone()
    if not row:
        raise HTTPException(404, "Number not registered")
    return {"number": row["number"], "online": number in online}

async def send_to(number, payload):
    ws = online.get(number)
    if not ws:
        return False
    await ws.send_json(payload)
    return True

@app.websocket("/ws/{number}/{token}")
async def socket(ws: WebSocket, number: str, token: str):
    with db() as con:
        row = con.execute("SELECT number FROM users WHERE number=? AND token=?", (number, token)).fetchone()
    if not row:
        await ws.close(code=1008)
        return
    await ws.accept()
    old = online.get(number)
    online[number] = ws
    if old and old is not ws:
        try: await old.close()
        except Exception: pass
    try:
        await ws.send_json({"type":"ready","number":number})
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type")
            target = str(msg.get("to",""))
            if kind not in {"call","accept","reject","hangup","offer","answer","ice"}:
                await ws.send_json({"type":"error","message":"Unsupported signal"})
                continue
            if not target.isdigit() or len(target) > 12 or target == number:
                await ws.send_json({"type":"error","message":"Invalid destination number"})
                continue
            if kind == "call":
                with db() as con:
                    exists = con.execute("SELECT 1 FROM users WHERE number=?", (target,)).fetchone()
                if not exists:
                    await ws.send_json({"type":"error","message":"Number not registered"})
                    continue
                if target not in online:
                    await ws.send_json({"type":"error","message":"User is offline"})
                    continue
            delivered = await send_to(target, {"type":kind, "from":number, "data":msg.get("data")})
            if not delivered:
                await ws.send_json({"type":"error","message":"User is offline"})
    except WebSocketDisconnect:
        pass
    finally:
        if online.get(number) is ws:
            online.pop(number, None)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=int(os.getenv("PORT","8000")))
