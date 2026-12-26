"""設定と状況表示の画面。"""

import queue
import tkinter as tk
from tkinter import ttk

from .controller import Controller
from .recorder import Recorder
from .settings import Settings

FONT = "Yu Gothic UI"
VK_ESCAPE = 0x1B
TICK_MS = 50
LOG_LINES = 200
DEFAULT_MICROPHONE = "(Windows の既定のマイク)"

GRAY, BLUE, RED, GREEN, ORANGE = "#5f6368", "#1a5fb4", "#c01c28", "#26734d", "#a35200"

# 種類: (状況表示, 色, 履歴の印)。履歴の印が None のものは履歴に残さない。
STATUS = {
    "loading": ("準備中", GRAY, None),
    "ready": ("待機中", BLUE, None),
    "transcribing": ("変換中…", ORANGE, None),
    "sent": ("送信しました", GREEN, "送信"),
    "test": ("テスト: 送信はしていません", BLUE, "テスト"),
    "skipped": ("ウィンドウが切り替わったので送信をやめました", ORANGE, "中止"),
    "silent": ("声が入っていませんでした", GRAY, None),
    "error": ("エラー", RED, "エラー"),
}


class KeyRow:
    """キーを 1 つ割り当てる行。ボタンを押してから、割り当てたいキーを押す。"""

    def __init__(self, app, row, label, field, include_mouse=False, unset_text=None):
        self._app = app
        self._field = field
        self._include_mouse = include_mouse
        self._unset_text = unset_text
        app.add_label(row, label)
        self._button = ttk.Button(app.form, command=self._start)
        self._button.grid(row=row, column=1, sticky="ew", pady=3)
        if unset_text:
            ttk.Button(app.form, text="なし", width=5, command=lambda: self._assign(0)).grid(
                row=row, column=2, padx=(6, 0))
        self._show()

    def _show(self):
        vk = getattr(self._app.settings, self._field)
        self._button["text"] = self._app.win.key_name(vk) if vk else self._unset_text

    def _start(self):
        if self._app.controller.paused:
            return
        self._app.controller.paused = True
        self._button["text"] = "キーを押してください(Esc で中止)"
        self._app.root.focus_set()  # スペースなどでボタンがもう一度押されるのを防ぐ
        self._already_down = self._app.win.pressed_keys(self._include_mouse)
        self._app.root.after(TICK_MS, self._wait)

    def _wait(self):
        down = self._app.win.pressed_keys(self._include_mouse)
        pressed = down - self._already_down
        self._already_down &= down
        if not pressed:
            self._app.root.after(20, self._wait)
        elif VK_ESCAPE in pressed:
            self._finish()
        else:
            self._assign(min(pressed))

    def _assign(self, vk):
        setattr(self._app.settings, self._field, vk)
        self._app.settings.save()
        self._finish()

    def _finish(self):
        self._app.controller.paused = False
        self._show()


class App:
    def __init__(self, win):
        self.win = win
        self.settings = Settings.load()
        self._events = queue.Queue()
        self._current = STATUS["loading"][:2]  # 録音中でないときに出す状況
        self._recorder = Recorder()
        self.controller = Controller(
            win, self.settings, self._recorder, self._load_recognizer, self._notify)

        self.root = tk.Tk()
        self.root.title("noVoiceChat")
        self.root.option_add("*Font", (FONT, 10))
        ttk.Style().configure(".", font=(FONT, 10))
        self._build()
        self.root.update_idletasks()
        self.root.minsize(self.root.winfo_reqwidth(), self.root.winfo_reqheight())

    def run(self):
        self._open_microphone()
        self.controller.start()
        self._tick()
        self.root.mainloop()

    # --- 画面 -----------------------------------------------------------------

    def _build(self):
        self._status = tk.Label(
            self.root, fg="white", bg=GRAY, font=(FONT, 14, "bold"), pady=12, padx=12)
        self._status.pack(fill="x")

        self.form = ttk.Frame(self.root, padding=(14, 12, 14, 4))
        self.form.pack(fill="x")
        self.form.columnconfigure(1, weight=1)

        KeyRow(self, 0, "話すキー(押している間だけ)", "ptt_key", include_mouse=True)
        KeyRow(self, 1, "チャットを開くキー", "chat_key", unset_text="なし(開かずに入力する)")
        KeyRow(self, 2, "送信キー", "send_key", unset_text="なし(入力だけして送信しない)")

        self.add_label(3, "開くまでの待ち時間(ミリ秒)")
        self._delay = tk.StringVar(value=str(self.settings.open_delay_ms))
        ttk.Spinbox(self.form, textvariable=self._delay, from_=0, to=2000, increment=50).grid(
            row=3, column=1, sticky="ew", pady=3)
        self._delay.trace_add("write", lambda *_: self._change_delay())

        self.add_label(4, "マイク")
        self._microphone = ttk.Combobox(self.form, state="readonly", width=34)
        self._microphone.set(self.settings.microphone or DEFAULT_MICROPHONE)
        self._microphone["postcommand"] = self._list_microphones
        self._microphone.bind("<<ComboboxSelected>>", lambda _: self._change_microphone())
        self._microphone.grid(row=4, column=1, sticky="ew", pady=3)

        self._paste = tk.BooleanVar(value=self.settings.paste)
        ttk.Checkbutton(
            self.form, text="貼り付け(Ctrl+V)で入力する — 文字が入らないゲーム向け",
            variable=self._paste, command=self._change_paste,
        ).grid(row=5, column=0, columnspan=3, sticky="w", pady=(6, 3))

        frame = ttk.Frame(self.root, padding=(14, 4, 14, 14))
        frame.pack(fill="both", expand=True)
        self._log = tk.Text(frame, height=9, width=50, wrap="char", state="disabled",
                            relief="solid", borderwidth=1, padx=8, pady=6)
        scrollbar = ttk.Scrollbar(frame, command=self._log.yview)
        self._log["yscrollcommand"] = scrollbar.set
        scrollbar.pack(side="right", fill="y")
        self._log.pack(side="left", fill="both", expand=True)
        for _, color, tag in STATUS.values():
            if tag:
                self._log.tag_configure(tag, foreground=color)

    def add_label(self, row, text):
        ttk.Label(self.form, text=text).grid(row=row, column=0, sticky="w", padx=(0, 12))

    def _set_status(self, text, color):
        self._status.configure(text=text, bg=color)

    def _append_log(self, tag, text):
        self._log["state"] = "normal"
        self._log.insert("end", f"[{tag}] ", tag)
        self._log.insert("end", text + "\n")
        self._log.delete("1.0", f"end-{LOG_LINES + 1}l")
        self._log["state"] = "disabled"
        self._log.see("end")

    # --- 状況の反映 -----------------------------------------------------------

    def _notify(self, kind, text):
        # tkinter は別スレッドから触れないので、キューに積んで _tick で反映する。
        self._events.put((kind, text))

    def _tick(self):
        while not self._events.empty():
            kind, text = self._events.get()
            label, color, tag = STATUS[kind]
            self._current = (text if kind == "loading" else label, color)
            if tag:
                self._append_log(tag, text)
        if self.controller.recording:
            self._set_status("● 録音中", RED)
        else:
            self._set_status(*self._current)
        self.root.after(TICK_MS, self._tick)

    def _load_recognizer(self):
        from . import speech  # 読み込みに時間がかかるので、画面を出してから行う

        speech.download_models(lambda ratio: self._notify(
            "loading", f"音声認識モデルをダウンロード中… {ratio:.0%}"))
        self._notify("loading", "音声認識を準備しています…")
        return speech.Recognizer()

    # --- 設定の変更 -----------------------------------------------------------

    def _change_delay(self):
        try:
            delay = int(self._delay.get())
        except ValueError:
            return  # 入力の途中
        if 0 <= delay <= 5000:
            self.settings.open_delay_ms = delay
            self.settings.save()

    def _change_paste(self):
        self.settings.paste = self._paste.get()
        self.settings.save()

    def _list_microphones(self):
        self._microphone["values"] = [DEFAULT_MICROPHONE, *self._recorder.device_names()]

    def _change_microphone(self):
        name = self._microphone.get()
        self.settings.microphone = "" if name == DEFAULT_MICROPHONE else name
        self.settings.save()
        self._open_microphone()

    def _open_microphone(self):
        try:
            self._recorder.open(self.settings.microphone)
        except Exception as error:
            self._notify("error", f"マイクを使えません: {error}")
