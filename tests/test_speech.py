"""音声認識のテスト。モデルを取得済みのときだけ、モデルを使うテストを実行する。"""

import numpy as np
import pytest

pytest.importorskip("sherpa_onnx")
try:
    from novoicechat import speech
except OSError as error:  # Linux で PortAudio が入っていない場合
    pytest.skip(str(error), allow_module_level=True)

needs_model = pytest.mark.skipif(
    not all((speech.MODEL_DIR / name).exists() for name in speech.SHA256),
    reason="モデルが未取得")


@pytest.fixture(scope="module")
def recognizer():
    return speech.Recognizer()


@needs_model
@pytest.mark.parametrize("seconds", [0, 0.02, 0.1, 1])
def test_silence_is_empty(recognizer, seconds):
    assert recognizer.transcribe(np.zeros(int(16000 * seconds), np.float32)) == ""


@needs_model
@pytest.mark.parametrize("level", [0.003, 0.01, 0.03])
def test_noise_is_empty(recognizer, level):
    noise = np.random.default_rng(0).normal(0, level, 32000).astype(np.float32)
    assert recognizer.transcribe(noise) == ""


def test_broken_download_is_not_kept(tmp_path):
    import io

    with pytest.raises(RuntimeError):
        speech._save(io.BytesIO(b"broken"), speech.TOKENS, tmp_path)
    assert list(tmp_path.iterdir()) == []
