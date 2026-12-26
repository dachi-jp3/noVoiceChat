"""Windows のキー入力・ウィンドウまわり。ctypes だけで書いている。"""

import ctypes
import os
import threading
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):  # INPUT の大きさを合わせるためだけに必要
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


def _declare(function, restype, *argtypes):
    function.restype = restype
    function.argtypes = argtypes


_declare(user32.GetAsyncKeyState, ctypes.c_short, ctypes.c_int)
_declare(user32.SendInput, wintypes.UINT, wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_declare(user32.MapVirtualKeyW, wintypes.UINT, wintypes.UINT, wintypes.UINT)
_declare(user32.GetKeyNameTextW, ctypes.c_int, wintypes.LONG, wintypes.LPWSTR, ctypes.c_int)
_declare(user32.SetWindowsHookExW, wintypes.HHOOK,
         ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD)
_declare(user32.CallNextHookEx, LRESULT,
         wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
_declare(user32.UnhookWindowsHookEx, wintypes.BOOL, wintypes.HHOOK)
_declare(user32.GetMessageW, ctypes.c_int,
         ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT)
_declare(user32.PeekMessageW, wintypes.BOOL,
         ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT)
_declare(user32.PostThreadMessageW, wintypes.BOOL,
         wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
_declare(user32.GetForegroundWindow, wintypes.HWND)
_declare(user32.GetWindowThreadProcessId, wintypes.DWORD,
         wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_declare(user32.OpenClipboard, wintypes.BOOL, wintypes.HWND)
_declare(user32.CloseClipboard, wintypes.BOOL)
_declare(user32.EmptyClipboard, wintypes.BOOL)
_declare(user32.GetClipboardData, wintypes.HANDLE, wintypes.UINT)
_declare(user32.SetClipboardData, wintypes.HANDLE, wintypes.UINT, wintypes.HANDLE)
_declare(kernel32.GlobalAlloc, wintypes.HGLOBAL, wintypes.UINT, ctypes.c_size_t)
_declare(kernel32.GlobalLock, wintypes.LPVOID, wintypes.HGLOBAL)
_declare(kernel32.GlobalUnlock, wintypes.BOOL, wintypes.HGLOBAL)
_declare(kernel32.GetModuleHandleW, wintypes.HMODULE, wintypes.LPCWSTR)
_declare(kernel32.GetCurrentThreadId, wintypes.DWORD)
_declare(kernel32.CreateMutexW, wintypes.HANDLE, wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x01
KEYEVENTF_KEYUP = 0x02
KEYEVENTF_UNICODE = 0x04
MAPVK_VK_TO_VSC_EX = 4
WH_KEYBOARD_LL = 13
LLKHF_INJECTED = 0x10
LLKHF_UP = 0x80
WM_QUIT = 0x0012
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x02
ERROR_ALREADY_EXISTS = 183

VK_LCONTROL = 0xA2
VK_V = 0x56
VK_F1 = 0x70
VK_F24 = 0x87
VK_UNASSIGNED = 0xE8
_ALT_AND_WIN = (0xA4, 0xA5, 0x5B, 0x5C)
_MODIFIERS = (0xA0, 0xA1, 0xA2, 0xA3) + _ALT_AND_WIN
_EITHER_SIDE = (0x10, 0x11, 0x12)  # 左右を区別しない Shift / Ctrl / Alt
_MOUSE_NAMES = {2: "マウス右", 4: "マウス中央", 5: "マウスサイド1", 6: "マウスサイド2"}

_TAP_SEC = 0.03  # ゲームが 1 フレームは押下を拾えるだけの長さ
_CHAR_SEC = 0.005

# 送信中に Windows へ届けていないが、実際には指で押されているキー。
_held = set()


# --- キーの状態 ---------------------------------------------------------------

def is_down(vk):
    return vk in _held or bool(user32.GetAsyncKeyState(vk) & 0x8000)


def pressed_keys(include_mouse):
    """押されているキーの集合(設定画面でキーを選ぶときに使う)。左クリックは含めない。"""
    codes = range(2 if include_mouse else 8, 255)
    return {vk for vk in codes if vk not in _EITHER_SIDE and is_down(vk)}


def key_name(vk):
    if vk in _MOUSE_NAMES:
        return _MOUSE_NAMES[vk]
    if VK_F1 <= vk <= VK_F24:
        return f"F{vk - VK_F1 + 1}"
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC_EX)
    name = ctypes.create_unicode_buffer(64)
    if scan:
        extended = 1 << 24 if scan >> 8 else 0
        user32.GetKeyNameTextW((scan & 0xFF) << 16 | extended, name, len(name))
    return name.value or f"キー 0x{vk:02X}"


# --- ウィンドウ・プロセス -----------------------------------------------------

def foreground_window():
    return user32.GetForegroundWindow()


def is_own_window(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value == os.getpid()


def acquire_single_instance():
    """二重起動すると同じ発言が 2 回送られるため、最初の 1 つだけ True を返す。"""
    global _mutex  # ハンドルはプロセスが終わるまで持ち続ける
    _mutex = kernel32.CreateMutexW(None, False, "noVoiceChat")
    return ctypes.get_last_error() != ERROR_ALREADY_EXISTS


def enable_dpi_awareness():
    ctypes.WinDLL("shcore").SetProcessDpiAwareness(1)


# --- キー送信 -----------------------------------------------------------------

def _send(*events):
    array = (INPUT * len(events))()
    for item, (vk, scan, flags) in zip(array, events):
        item.type = INPUT_KEYBOARD
        item.u.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    if user32.SendInput(len(array), array, ctypes.sizeof(INPUT)) != len(array):
        raise ctypes.WinError(ctypes.get_last_error())


def _key(vk, up=False):
    """キー 1 回分のイベント。スキャンコードの方を見るゲームも多いので、両方を入れておく。"""
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC_EX)
    flags = KEYEVENTF_KEYUP if up else 0
    if scan >> 8:
        flags |= KEYEVENTF_EXTENDEDKEY
    return vk, scan & 0xFF, flags


def _tap(vk):
    _send(_key(vk))
    time.sleep(_TAP_SEC)
    _send(_key(vk, up=True))


def _type(text):
    for char in text:
        # 絵文字などは UTF-16 で 2 つに分かれるので、1 文字分をまとめて送る。
        data = char.encode("utf-16-le")
        units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
        _send(*[(0, unit, KEYEVENTF_UNICODE) for unit in units],
              *[(0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP) for unit in units])
        time.sleep(_CHAR_SEC)


class _KeyboardBlocker:
    """送信している間だけ、実キーボードの「押す」をアプリに届けない。

    移動キーを押したまま話すと、開いたチャット欄に「wwww」と入ってしまうのを防ぐ。
    「離す」は通すので、キーが押しっぱなしになることはない。終わった時点でまだ
    押されているキーは押し直して、操作を元の状態に戻す。
    """

    def __enter__(self):
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait()
        self._release_modifiers()

    def __exit__(self, *_):
        user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._thread.join()

    def _run(self):
        message = wintypes.MSG()
        self._thread_id = kernel32.GetCurrentThreadId()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # メッセージキューを作らせる
        callback = HOOKPROC(self._on_key)
        hook = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, callback, kernel32.GetModuleHandleW(None), 0)
        self._ready.set()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            pass
        if hook:
            user32.UnhookWindowsHookEx(hook)
        for vk in list(_held):
            _send(_key(vk))
        _held.clear()

    def _on_key(self, code, wparam, lparam):
        if code == 0:
            event = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
            if not event.flags & LLKHF_INJECTED:
                if event.flags & LLKHF_UP:
                    _held.discard(event.vkCode)
                else:
                    _held.add(event.vkCode)
                    return 1
        return user32.CallNextHookEx(None, code, wparam, lparam)

    def _release_modifiers(self):
        """Shift+Enter が全体チャットになるゲームなどがあるので、修飾キーは離しておく。"""
        for vk in _MODIFIERS:
            if user32.GetAsyncKeyState(vk) & 0x8000:
                _held.add(vk)
                if vk in _ALT_AND_WIN:
                    # Alt や Win は単独で離すとメニューが開くので、無害なキーを挟む。
                    _send((VK_UNASSIGNED, 0, 0), (VK_UNASSIGNED, 0, KEYEVENTF_KEYUP))
                _send(_key(vk, up=True))


def send_chat(text, chat_key, send_key, open_delay, paste):
    """前面のウィンドウでチャット欄を開き、文字を入れて送信する。"""
    with _KeyboardBlocker():
        if chat_key:
            _tap(chat_key)
            time.sleep(open_delay)
        if paste:
            previous = _swap_clipboard(text)
            _send(_key(VK_LCONTROL))
            _tap(VK_V)
            _send(_key(VK_LCONTROL, up=True))
            time.sleep(0.1)
        else:
            _type(text)
        time.sleep(0.05)
        if send_key:
            _tap(send_key)
            time.sleep(0.05)  # チャット欄が閉じる前に、押し直したキーが入らないように
        if paste and previous is not None:
            _swap_clipboard(previous)


# --- クリップボード -----------------------------------------------------------

def _swap_clipboard(text):
    """クリップボードを text にして、元のテキストを返す。テキストでなければ None。"""
    for _ in range(20):  # 他のアプリが使用中なら少し待つ
        if user32.OpenClipboard(None):
            break
        time.sleep(0.01)
    else:
        raise RuntimeError("クリップボードを開けませんでした。")
    try:
        previous = None
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if handle:
            previous = ctypes.wstring_at(kernel32.GlobalLock(handle))
            kernel32.GlobalUnlock(handle)
        data = text.encode("utf-16-le") + b"\0\0"
        memory = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        ctypes.memmove(kernel32.GlobalLock(memory), data, len(data))
        kernel32.GlobalUnlock(memory)
        user32.EmptyClipboard()
        user32.SetClipboardData(CF_UNICODETEXT, memory)
        return previous
    finally:
        user32.CloseClipboard()
