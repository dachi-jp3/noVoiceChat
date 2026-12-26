import sys
import traceback


def main():
    if sys.platform != "win32":
        sys.exit("noVoiceChat は Windows 専用です。")
    from tkinter import messagebox

    # pythonw で起動するとコンソールが無いので、起動時の失敗はダイアログで見せる。
    try:
        from . import win32
        from .app import App

        if not win32.acquire_single_instance():
            messagebox.showinfo("noVoiceChat", "すでに起動しています。")
            return
        win32.enable_dpi_awareness()
        App(win32).run()
    except Exception:
        messagebox.showerror("noVoiceChat", traceback.format_exc())


if __name__ == "__main__":
    main()
