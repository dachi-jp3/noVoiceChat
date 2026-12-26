"""キー操作から送信までの流れを、偽の Windows・マイク・音声認識で確かめる。"""

import time
from contextlib import contextmanager

import pytest

from novoicechat import controller as module
from novoicechat.controller import Controller
from novoicechat.settings import Settings

GAME, OTHER, OWN = 1, 2, 3


class FakeWin:
    def __init__(self):
        self.down = False
        self.window = GAME
        self.sent = []

    def is_down(self, _vk):
        return self.down

    def foreground_window(self):
        return self.window

    def is_own_window(self, window):
        return window == OWN

    def send_chat(self, text, chat_key, send_key, open_delay, paste):
        self.sent.append(text)


class FakeRecorder:
    is_open = True

    def __init__(self):
        self.starts = 0

    def start(self):
        self.starts += 1

    def stop(self):
        return f"発言{self.starts}"


class FakeRecognizer:
    def __init__(self):
        self.delay = 0

    def transcribe(self, audio):
        time.sleep(self.delay)
        return audio


class Rig:
    def __init__(self):
        self.win, self.recorder, self.recognizer = FakeWin(), FakeRecorder(), FakeRecognizer()
        self.events = []
        self.controller = Controller(
            self.win, Settings(), self.recorder, lambda: self.recognizer,
            lambda kind, text: self.events.append((kind, text)))
        self.controller.start()
        self.wait(lambda: ("ready", "") in self.events)
        time.sleep(0.05)  # キーが離れている状態を一度は見せる(準備中からの押しっぱなしは無視される)

    @staticmethod
    def wait(condition):
        deadline = time.monotonic() + 3
        while not condition():
            assert time.monotonic() < deadline, "時間内に終わらなかった"
            time.sleep(0.005)

    def wait_event(self, kind):
        self.wait(lambda: kind in [k for k, _ in self.events])

    @contextmanager
    def talking(self):
        self.win.down = True
        self.wait(lambda: self.controller.recording)
        yield
        self.win.down = False
        self.wait(lambda: not self.controller.recording)


@pytest.fixture
def rig():
    return Rig()


def test_sends_once_after_release(rig):
    with rig.talking():
        time.sleep(0.05)
        assert rig.win.sent == []
    rig.wait_event("sent")
    assert rig.win.sent == ["発言1"]


def test_does_nothing_without_key(rig):
    time.sleep(0.1)
    assert rig.recorder.starts == 0


def test_two_messages_keep_order(rig):
    rig.recognizer.delay = 0.2
    with rig.talking():
        pass
    with rig.talking():
        pass
    rig.wait(lambda: len(rig.win.sent) == 2)
    assert rig.win.sent == ["発言1", "発言2"]


def test_does_not_send_when_window_changed(rig):
    with rig.talking():
        rig.win.window = OTHER
    rig.wait_event("skipped")
    assert rig.win.sent == []


def test_own_window_is_only_a_test(rig):
    rig.win.window = OWN
    with rig.talking():
        pass
    rig.wait_event("test")
    assert rig.win.sent == []


def test_silence_is_not_sent(rig):
    rig.recognizer.transcribe = lambda _: ""
    with rig.talking():
        pass
    rig.wait_event("silent")
    assert rig.win.sent == []


def test_too_long_recording_stops_and_needs_release(rig, monkeypatch):
    monkeypatch.setattr(module, "MAX_SEC", 0.1)
    rig.win.down = True
    rig.wait(lambda: rig.win.sent)
    time.sleep(0.2)
    assert rig.win.sent == ["発言1"]  # 押し続けても次の録音は始まらない
    rig.win.down = False
    time.sleep(0.05)
    rig.win.down = True
    rig.wait(lambda: len(rig.win.sent) == 2)


def test_key_held_while_choosing_key_does_not_record(rig):
    rig.controller.paused = True
    rig.win.down = True
    time.sleep(0.05)
    rig.controller.paused = False
    time.sleep(0.05)
    assert rig.recorder.starts == 0  # 割り当てたときの押下では録音しない


def test_microphone_error_is_reported_and_recovers(rig):
    rig.recorder.is_open = False

    def fail(_name):
        raise RuntimeError("壊れたマイク")

    rig.recorder.open = fail
    rig.win.down = True
    rig.wait_event("error")
    assert not rig.controller.recording
    rig.win.down = False
    time.sleep(0.05)
    rig.recorder.is_open = True
    with rig.talking():
        pass
    rig.wait_event("sent")


def test_failed_send_does_not_stop_the_tool(rig):
    original, rig.win.send_chat = rig.win.send_chat, lambda *_: 1 / 0
    with rig.talking():
        pass
    rig.wait_event("error")
    rig.win.send_chat = original
    with rig.talking():
        pass
    rig.wait_event("sent")
