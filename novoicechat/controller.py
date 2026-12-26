"""キーの監視 → 録音 → 認識 → チャット送信の流れ。"""

import queue
import threading
import time
import traceback

POLL_SEC = 0.01
# マイクの音は少し遅れて届くので、離した直後のこの時間までは拾う。
TAIL_SEC = 0.15
# モデルが一度に扱える長さの上限。
MAX_SEC = 30


class Controller:
    """notify(種類, 文字列) で画面に状況を伝える。別スレッドから呼ばれる。

    種類: loading / ready / transcribing / sent / test / skipped / silent / error
    """

    def __init__(self, win, settings, recorder, load_recognizer, notify):
        self._win = win
        self._settings = settings
        self._recorder = recorder
        self._load_recognizer = load_recognizer
        self._notify = notify
        self._jobs = queue.Queue()
        self._ready = False
        self.recording = False
        self.paused = False  # 設定画面でキーを選んでいる間は反応させない

    def start(self):
        threading.Thread(target=self._recognize_loop, daemon=True).start()
        threading.Thread(target=self._key_loop, daemon=True).start()

    def _key_loop(self):
        wait_release = True  # 一度離されるまで新しい録音を始めない
        window = started_at = released_at = None
        while True:
            time.sleep(POLL_SEC)
            now = time.monotonic()
            down = self._win.is_down(self._settings.ptt_key)

            if self.paused or not self._ready:
                if self.recording:
                    self.recording = False
                    self._recorder.stop()
                wait_release = True
            elif self.recording:
                if down:
                    released_at = None
                elif released_at is None:
                    released_at = now
                too_long = now - started_at >= MAX_SEC
                if too_long or (released_at and now - released_at >= TAIL_SEC):
                    self.recording = False
                    self._jobs.put((self._recorder.stop(), window))
                    wait_release = too_long
            elif not down:
                wait_release = False
            elif not wait_release:
                try:
                    if not self._recorder.is_open:
                        self._recorder.open(self._settings.microphone)
                    self._recorder.start()
                except Exception as error:
                    self._notify("error", f"マイクを使えません: {error}")
                    wait_release = True
                    continue
                window = self._win.foreground_window()
                started_at, released_at = now, None
                self.recording = True

    def _recognize_loop(self):
        try:
            self._notify("loading", "音声認識を準備しています…")
            recognizer = self._load_recognizer()
        except Exception as error:
            self._notify("error", f"音声認識を準備できませんでした: {error}")
            return
        self._ready = True
        self._notify("ready", "")
        while True:
            audio, window = self._jobs.get()
            self._notify("transcribing", "")
            try:
                text = recognizer.transcribe(audio)
                self._notify(self._deliver(text, window), text)
            except Exception as error:
                traceback.print_exc()
                self._notify("error", f"送信できませんでした: {error}")

    def _deliver(self, text, window):
        """結果を送り、何をしたかを返す。"""
        if not text:
            return "silent"
        if self._win.is_own_window(window):
            return "test"
        # 話した後に別のウィンドウへ移っていたら、無関係な場所に書き込まないよう送らない。
        if self._win.foreground_window() != window:
            return "skipped"
        s = self._settings
        self._win.send_chat(text, s.chat_key, s.send_key, s.open_delay_ms / 1000, s.paste)
        return "sent"
