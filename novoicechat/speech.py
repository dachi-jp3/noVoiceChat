"""音声認識。モデルは初回に取得し、認識はすべてこの PC の中で行う。"""

import hashlib
import tarfile
import urllib.request
from pathlib import Path

import numpy as np
import sherpa_onnx

from .recorder import SAMPLE_RATE

MODEL_DIR = Path(__file__).resolve().parent.parent / "models"

_RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
ASR_URL = _RELEASE + "sherpa-onnx-zipformer-ja-reazonspeech-2024-08-01.tar.bz2"
VAD_URL = _RELEASE + "silero_vad.onnx"

ENCODER = "encoder-epoch-99-avg-1.int8.onnx"
DECODER = "decoder-epoch-99-avg-1.onnx"
JOINER = "joiner-epoch-99-avg-1.int8.onnx"
TOKENS = "tokens.txt"
VAD = "silero_vad.onnx"

SHA256 = {
    ENCODER: "2c7bd08a8a99f9ddd0d9e458456577b1f6279214e51426f114f9eced44c54e1d",
    DECODER: "58b18211ae06265466bfa17172dab574df94f76c8bcb61a3640c28ba860e4124",
    JOINER: "49cc7ea1d3d35a40a27442db5e89996da64bf0e683a903dce76e99e57a12e4de",
    TOKENS: "2c3ac659818a48a0c04010e0593bbc4d7c8a24a054340b01131499c05fd52def",
    VAD: "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
}

# モデルは極端に短い音声を受け付けないため、前後に無音を足してから渡す。
_PADDING = np.zeros(SAMPLE_RATE * 3 // 10, np.float32)
_MARGIN = SAMPLE_RATE // 4


def _lead_in(audio):
    """録音の前に足す 0.3 秒の助走。

    助走が無いと、押してすぐの「はい」のような短い発話を検出できない。ただの無音だと、
    マイクの雑音との境目を声と間違えるので、録音の一番静かな所と同じ大きさの雑音にする。
    """
    frames = audio[:len(audio) // 320 * 320].reshape(-1, 320)
    level = np.sqrt((frames ** 2).mean(axis=1)).min()
    return np.random.default_rng(0).normal(0, level, len(_PADDING)).astype(np.float32)


class _ProgressReader:
    """読み込んだ割合 (0.0〜1.0) を通知するファイルもどき。"""

    def __init__(self, response, progress):
        self._response = response
        self._total = int(response.headers.get("Content-Length") or 0)
        self._done = 0
        self._progress = progress

    def read(self, size=-1):
        data = self._response.read(size)
        self._done += len(data)
        if self._total:
            self._progress(self._done / self._total)
        return data


def _save(source, name, directory):
    """ハッシュを確かめてから本来の名前にするので、途中で落ちても壊れたファイルは残らない。"""
    digest = hashlib.sha256()
    part = directory / (name + ".part")
    with part.open("wb") as out:
        while chunk := source.read(1 << 20):
            digest.update(chunk)
            out.write(chunk)
    if digest.hexdigest() != SHA256[name]:
        part.unlink()
        raise RuntimeError(f"{name} のダウンロードに失敗しました(内容が壊れています)。")
    part.replace(directory / name)


def download_models(progress, directory=MODEL_DIR):
    """足りないモデルだけを取得する。"""
    directory.mkdir(parents=True, exist_ok=True)
    missing = {name for name in SHA256 if not (directory / name).exists()}

    if VAD in missing:
        with urllib.request.urlopen(VAD_URL, timeout=30) as response:
            _save(response, VAD, directory)
        missing.remove(VAD)

    if missing:
        # 配布物には使わないファイルも多いので、展開しながら必要な分だけ保存する。
        with urllib.request.urlopen(ASR_URL, timeout=30) as response:
            reader = _ProgressReader(response, progress)
            with tarfile.open(fileobj=reader, mode="r|bz2") as archive:
                for member in archive:
                    name = member.name.rsplit("/", 1)[-1]
                    if name in missing:
                        _save(archive.extractfile(member), name, directory)
                        missing.remove(name)
                    if not missing:
                        break
        if missing:
            raise RuntimeError(f"モデルに {', '.join(sorted(missing))} が含まれていません。")


class Recognizer:
    def __init__(self, directory=MODEL_DIR):
        # ゲームの邪魔をしないよう、使う CPU は 2 スレッドまでにする。
        self._asr = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(directory / ENCODER),
            decoder=str(directory / DECODER),
            joiner=str(directory / JOINER),
            tokens=str(directory / TOKENS),
            num_threads=2,
        )
        vad = sherpa_onnx.VadModelConfig()
        vad.silero_vad.model = str(directory / VAD)
        vad.silero_vad.min_speech_duration = 0.1
        vad.silero_vad.min_silence_duration = 0.5
        vad.sample_rate = SAMPLE_RATE
        self._vad = sherpa_onnx.VoiceActivityDetector(vad, buffer_size_in_seconds=60)
        self._window = vad.silero_vad.window_size

    def transcribe(self, audio):
        """認識した文字列を返す。声が入っていなければ空文字。"""
        if len(audio) < SAMPLE_RATE // 10:
            return ""
        audio = np.concatenate([_lead_in(audio), audio])
        texts = [self._decode(audio[start:end]) for start, end in self._speech_ranges(audio)]
        return " ".join(text for text in texts if text)

    def _speech_ranges(self, audio):
        """声が入っている範囲を、間 (0.5 秒の無音) で区切って返す。

        このモデルは無音だけでも「えっ」などと認識し、間のある発話をまとめて渡すと
        片方の文を落とすことがあるので、声のある部分ごとに分けて認識する。
        """
        self._vad.reset()
        for start in range(0, len(audio), self._window):
            self._vad.accept_waveform(audio[start:start + self._window])
        self._vad.flush()
        ranges = []
        while not self._vad.empty():
            segment = self._vad.front
            end = segment.start + len(segment.samples)
            # 検出は声の出だしや語尾を少し削りがちなので、前後 0.25 秒を含める。
            ranges.append((max(0, segment.start - _MARGIN), end + _MARGIN))
            self._vad.pop()
        return ranges

    def _decode(self, audio):
        stream = self._asr.create_stream()
        stream.accept_waveform(SAMPLE_RATE, np.concatenate([_PADDING, audio, _PADDING]))
        self._asr.decode_stream(stream)
        # 制御文字(改行など)が混ざるとチャットが途中で送信されてしまう。
        return "".join(c for c in stream.result.text if c.isprintable()).strip()
