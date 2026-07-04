from __future__ import annotations

from tkinter import Tk, ttk

from app.ui import App

def main() -> None:
    root = Tk()
    try:
        ttk.Style(root).theme_use("clam")
    except Exception:
        pass
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
