# WiFiTalk Cloud Project

This ZIP contains:
- `server/`: FastAPI cloud registration + sequential number allocation + online signalling.
- `client/`: Kivy native Python UI for Windows and Android.
- `render.yaml`: starter Render deployment configuration.

## Important status disclosure

This is a **cloud registration and signalling prototype**, NOT a finished voice-calling app.
It allocates persistent sequential numbers, authenticates app installations with a token,
shows a native Kivy dial-pad UI, and routes basic call invitation signals to online users.
It does **not** transmit microphone audio yet. Real voice calls require a WebRTC media
implementation and usually a TURN relay for reliable connectivity. Do not treat the CALL
button as a completed voice call.

## 1. Deploy the server

1. Create a private GitHub repository and upload the contents of this ZIP.
2. Create a Render web service from that repository.
3. Set the service root directory to `server`, build command to
   `pip install -r requirements.txt`, and start command to
   `uvicorn main:app --host 0.0.0.0 --port $PORT`.
4. Add a persistent disk and set `DATABASE_PATH` to a file on that disk, e.g.
   `/var/data/wifitalk.db`. Without persistent storage, free hosting may lose accounts
   when the service restarts or redeploys.
5. Use HTTPS URL provided by the host.

Free hosting may sleep, have limited resources, and may not include persistent storage
without a paid plan. Check current provider terms before relying on it.

## 2. Configure the app

Open `client/wifitalk.py` and replace:
`https://YOUR-SERVER.onrender.com`
with your actual deployed server URL.

## 3. Run on Windows

Install Python 3.11 (64-bit), then in CMD:

```bat
cd client
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python wifitalk.py
```

## 4. Build a Windows EXE

On Windows, with the virtual environment active:

```bat
pip install pyinstaller
pyinstaller --noconfirm --windowed --name WiFiTalk wifitalk.py
```

The EXE will be under `client/dist/WiFiTalk/`.

## 5. Android APK

Buildozer builds Android packages on Linux. Use Ubuntu/WSL2 or a Linux machine.
Kivy Android packaging needs Android SDK/NDK setup. Start with:

```bash
cd client
pip install buildozer
buildozer init
```

In `buildozer.spec`, set:
- `title = WiFiTalk`
- `package.name = wifitalk`
- `package.domain = org.example`
- `source.include_exts = py,json`
- `requirements = python3,kivy,requests,websocket-client`
- `android.permissions = INTERNET,RECORD_AUDIO`
- `android.archs = arm64-v8a`

Then build:

```bash
buildozer android debug
```

Android packaging of all Python dependencies can vary by Buildozer/python-for-android version.
Test on a real device.

## Account notes

The account token is stored in the app's private user-data directory. Treat it like a password.
Do not share it. This prototype has no account recovery, blocking, abuse reporting, or
end-to-end encryption. Add those before a public launch.
