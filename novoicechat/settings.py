"""設定の読み書き。キーは Windows の仮想キーコードで持つ。"""

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "settings.json"

VK_RETURN = 0x0D
VK_F8 = 0x77


@dataclass
class Settings:
    ptt_key: int = VK_F8
    chat_key: int = VK_RETURN  # 0 ならチャット欄を開く操作をしない
    send_key: int = VK_RETURN  # 0 なら入力だけして送信しない
    open_delay_ms: int = 150  # チャット欄が開くのを待つ時間
    paste: bool = False  # True なら 1 文字ずつではなく Ctrl+V で入力する
    microphone: str = ""  # 空なら Windows の既定のマイク

    @classmethod
    def load(cls, path=PATH):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        # 型の合わない値は捨てて既定値に戻す。
        return cls(**{
            f.name: data[f.name]
            for f in fields(cls)
            if f.name in data and type(data[f.name]) is type(f.default)
        })

    def save(self, path=PATH):
        path.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
        )
