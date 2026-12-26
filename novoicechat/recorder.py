"""マイク録音。

押した瞬間にマイクを開くと話し始めが欠けるため、ストリームは開いたままにして、
start() から stop() までの音声だけを残す。それ以外の音声はその場で捨てる。
"""

import threading

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000


def _input_devices():
    """既定のホスト API が持つ入力デバイスの {名前: 番号}。"""
    api = sd.query_hostapis(sd.default.hostapi)
    devices = {}
    for index in api["devices"]:
        info = sd.query_devices(index)
        if info["max_input_channels"] > 0:
            devices.setdefault(info["name"], index)
    return devices


class Recorder:
    def __init__(self):
        self._stream = None
        self._open_lock = threading.Lock()
        self._chunks = []
        self._recording = False

    def device_names(self):
        return list(_input_devices())

    def open(self, name=""):
        """名前の一致するマイクを開く。空文字なら既定のマイク。"""
        with self._open_lock:
            self.close()
            # PortAudio は起動時の機器一覧を使い続けるので、抜き差しを拾うために読み直す。
            sd._terminate()
            sd._initialize()
            device = None
            if name:
                device = _input_devices().get(name)
                if device is None:
                    raise RuntimeError(f"マイク「{name}」が見つかりません。")
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="float32",
                device=device,
                latency="low",
                callback=self._on_audio,
            )
            self._stream.start()

    def close(self):
        if self._stream is not None:
            self._stream.close()
            self._stream = None

    @property
    def is_open(self):
        return self._stream is not None and self._stream.active

    def start(self):
        self._chunks = []
        self._recording = True

    def stop(self):
        self._recording = False
        chunks, self._chunks = self._chunks, []
        return np.concatenate(chunks) if chunks else np.zeros(0, np.float32)

    def _on_audio(self, indata, _frames, _time, _status):
        if self._recording:
            self._chunks.append(indata[:, 0].copy())
