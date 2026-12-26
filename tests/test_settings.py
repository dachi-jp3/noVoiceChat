from novoicechat.settings import Settings


def test_round_trip(tmp_path):
    path = tmp_path / "settings.json"
    settings = Settings(ptt_key=0x05, chat_key=0, paste=True, microphone="マイク (USB)")
    settings.save(path)
    assert Settings.load(path) == settings


def test_missing_or_broken_file_gives_defaults(tmp_path):
    path = tmp_path / "settings.json"
    assert Settings.load(path) == Settings()
    for text in ("{", "[]", "null"):
        path.write_text(text)
        assert Settings.load(path) == Settings()


def test_ignores_unknown_and_mistyped_values(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text('{"ptt_key": "F8", "paste": 1, "open_delay_ms": 300, "unknown": 1}')
    assert Settings.load(path) == Settings(open_delay_ms=300)
