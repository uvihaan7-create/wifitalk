import os, json, threading
import requests
from websocket import WebSocketApp
from kivy.app import App
from kivy.metrics import dp
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput

# Set this to your deployed HTTPS server URL.
SERVER_URL = os.getenv("WIFITALK_SERVER", "https://YOUR-SERVER.onrender.com").rstrip("/")
APP_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNT_FILE = os.path.join(App.user_data_dir, "account.json")

BG = (0.055, 0.085, 0.13, 1)
PANEL = (0.105, 0.15, 0.22, 1)
GREEN = (0.10, 0.78, 0.59, 1)
WHITE = (0.94, 0.97, 1, 1)
MUTED = (0.65, 0.72, 0.81, 1)

class Panel(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(*PANEL)
            self.bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(18)])
        self.bind(pos=self._update, size=self._update)
    def _update(self, *_):
        self.bg.pos, self.bg.size = self.pos, self.size

class WiFiTalkApp(App):
    def build(self):
        self.title = "WiFiTalk"
        Window.clearcolor = BG
        self.number = None
        self.token = None
        self.ws = None
        self.ws_app = None
        self.root_box = BoxLayout(orientation="vertical", padding=dp(20), spacing=dp(12))
        self.root_box.add_widget(Label(text="[b]WiFiTalk[/b]", markup=True, font_size="32sp",
                                       color=GREEN, size_hint_y=None, height=dp(55)))
        self.root_box.add_widget(Label(text="PRIVATE INTERNET VOICE CALLING", font_size="11sp",
                                       color=MUTED, size_hint_y=None, height=dp(22)))
        card = Panel(orientation="vertical", padding=dp(16), spacing=dp(8),
                     size_hint_y=None, height=dp(145))
        card.add_widget(Label(text="YOUR CALLING NUMBER", color=MUTED, font_size="12sp"))
        self.number_label = Label(text="NOT ACTIVATED", color=GREEN, bold=True, font_size="29sp")
        card.add_widget(self.number_label)
        self.activate_btn = Button(text="ACTIVATE THIS APP", size_hint_y=None, height=dp(45),
                                   background_normal="", background_color=GREEN, color=BG)
        self.activate_btn.bind(on_press=self.activate)
        card.add_widget(self.activate_btn)
        self.root_box.add_widget(card)
        self.dial = TextInput(hint_text="Enter calling number", multiline=False, readonly=True,
                              halign="center", font_size="24sp", size_hint_y=None, height=dp(54),
                              background_color=PANEL, foreground_color=WHITE)
        self.root_box.add_widget(self.dial)
        grid = GridLayout(cols=3, spacing=dp(8), size_hint_y=None, height=dp(225))
        for digit in ["1","2","3","4","5","6","7","8","9","*","0","⌫"]:
            b = Button(text=digit, font_size="22sp", background_normal="", background_color=PANEL)
            b.bind(on_press=self.press_digit)
            grid.add_widget(b)
        self.root_box.add_widget(grid)
        self.call_btn = Button(text="CALL", size_hint_y=None, height=dp(52),
                               background_normal="", background_color=GREEN, color=BG)
        self.call_btn.bind(on_press=self.call_user)
        self.root_box.add_widget(self.call_btn)
        self.hang_btn = Button(text="END / REJECT", size_hint_y=None, height=dp(46),
                               background_normal="", background_color=(0.78,0.24,0.31,1))
        self.hang_btn.bind(on_press=self.hangup)
        self.root_box.add_widget(self.hang_btn)
        self.status = Label(text="Activate to get your number", color=MUTED, font_size="12sp")
        self.root_box.add_widget(self.status)
        self.restore_account()
        return self.root_box

    def restore_account(self):
        try:
            with open(ACCOUNT_FILE, "r") as f:
                data = json.load(f)
            self.token = data["token"]
            self.number = data["number"]
            self.show_account()
            self.connect_socket()
        except Exception:
            pass

    def activate(self, *_):
        self.status.text = "Activating..."
        threading.Thread(target=self._activate_worker, daemon=True).start()

    def _activate_worker(self):
        try:
            r = requests.post(SERVER_URL + "/api/activate", timeout=20)
            r.raise_for_status()
            data = r.json()
            os.makedirs(os.path.dirname(ACCOUNT_FILE), exist_ok=True)
            with open(ACCOUNT_FILE, "w") as f:
                json.dump(data, f)
            Clock.schedule_once(lambda dt: self._activation_done(data), 0)
        except Exception as e:
            Clock.schedule_once(lambda dt: setattr(self.status, "text", "Activation failed: " + str(e)), 0)

    def _activation_done(self, data):
        self.number, self.token = data["number"], data["token"]
        self.show_account()
        self.connect_socket()

    def show_account(self):
        self.number_label.text = self.number
        self.activate_btn.text = "ACCOUNT ACTIVATED"
        self.activate_btn.disabled = True
        self.status.text = "Account ready"

    def connect_socket(self):
        def run():
            url = SERVER_URL.replace("https://","wss://").replace("http://","ws://")
            self.ws_app = WebSocketApp(url + f"/ws/{self.number}/{self.token}",
                on_open=lambda ws: Clock.schedule_once(lambda dt: setattr(self.status,"text","Connected • Ready"),0),
                on_message=self.on_message,
                on_error=lambda ws,err: Clock.schedule_once(lambda dt: setattr(self.status,"text","Connection error"),0),
                on_close=lambda ws,*args: Clock.schedule_once(lambda dt: setattr(self.status,"text","Disconnected"),0))
            self.ws_app.run_forever()
        threading.Thread(target=run, daemon=True).start()

    def on_message(self, ws, message):
        try:
            msg = json.loads(message)
            kind = msg.get("type")
            if kind == "ready":
                text = "Connected • Your number: " + self.number
            elif kind == "call":
                text = "Incoming call from " + msg.get("from","unknown") + ". Audio calling is not enabled in this build."
            elif kind == "error":
                text = msg.get("message","Server error")
            else:
                text = "Call signal: " + str(kind)
            Clock.schedule_once(lambda dt: setattr(self.status,"text",text),0)
        except Exception:
            pass

    def press_digit(self, button):
        if button.text == "⌫":
            self.dial.text = self.dial.text[:-1]
        elif len(self.dial.text) < 12:
            self.dial.text += button.text

    def send(self, payload):
        if self.ws_app and self.ws_app.sock and self.ws_app.sock.connected:
            self.ws_app.send(json.dumps(payload))
            return True
        self.status.text = "Not connected to cloud server"
        return False

    def call_user(self, *_):
        target = self.dial.text.strip()
        if not self.number:
            self.status.text = "Activate first"
        elif not target.isdigit() or target == self.number:
            self.status.text = "Enter a valid different number"
        else:
            self.send({"type":"call","to":target})
            self.status.text = "Call request sent; voice media is not yet integrated."

    def hangup(self, *_):
        self.status.text = "No active audio session"
        # A future WebRTC media layer will use the hangup signal.

    def on_stop(self):
        try:
            if self.ws_app: self.ws_app.close()
        except Exception:
            pass

if __name__ == "__main__":
    WiFiTalkApp().run()
