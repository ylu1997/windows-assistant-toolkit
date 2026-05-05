# wa_anchor.py
import ctypes
import ctypes.wintypes
import tkinter as tk
from tkinter import ttk

from wa_config import CROSSHAIR_SIZE


class AnchorOverlay:
    def __init__(self, root):
        self.visible = False
        self._anchor_pos = None

        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.25)
        self.win.configure(bg="#000000")

        sz = CROSSHAIR_SIZE
        self.win.geometry(f"{sz}x{sz}+100+100")

        self.canvas = tk.Canvas(
            self.win, width=sz, height=sz,
            bg="#000000", highlightthickness=0
        )
        self.canvas.pack()
        self._draw(sz)

        self._coord_var = tk.StringVar(value="(100, 100)")
        self._label = tk.Label(
            self.win, textvariable=self._coord_var,
            bg="#000000", fg="#00ff88", font=("", 7)
        )
        self._label.place(x=0, y=sz - 14, width=sz, anchor="nw")

        self.canvas.bind("<ButtonPress-1>",   self._on_press)
        self.canvas.bind("<B1-Motion>",       self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.win.withdraw()

    def _draw(self, sz):
        cx = cy = sz // 2
        half = sz // 2 - 2
        gap = 8
        self.canvas.create_rectangle(cx - half, cy - half, cx + half, cy + half,
                                     fill="", outline="#00ff88", width=2)
        self.canvas.create_line(cx, cy - gap, cx, cy - half, fill="#00ff88", width=1)
        self.canvas.create_line(cx, cy + gap, cx, cy + half, fill="#00ff88", width=1)
        self.canvas.create_line(cx - gap, cy, cx - half, cy, fill="#00ff88", width=1)
        self.canvas.create_line(cx + gap, cy, cx + half, cy, fill="#00ff88", width=1)
        r = 3
        self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r, fill="#00ff88", outline="")

    def show(self):
        self.win.deiconify()
        self.visible = True
        self._update_coord()

    def hide(self):
        self.win.withdraw()
        self.visible = False

    def get_anchor_pos(self):
        sz = CROSSHAIR_SIZE
        cx = self.win.winfo_rootx() + sz // 2
        cy = self.win.winfo_rooty() + sz // 2
        return cx, cy

    def get_rect(self):
        x = self.win.winfo_rootx()
        y = self.win.winfo_rooty()
        sz = CROSSHAIR_SIZE
        return x, y, sz, sz, x + sz // 2, y + sz // 2

    def get_state(self):
        """返回 (visible, x, y)"""
        x = self.win.winfo_x()
        y = self.win.winfo_y()
        return self.visible, x, y

    def set_state(self, visible, x, y):
        self.win.geometry(f"+{x}+{y}")
        if visible:
            self.show()
        else:
            self.win.withdraw()
            self.visible = False

    def _on_press(self, e):
        self._dx, self._dy = e.x, e.y

    def _on_drag(self, e):
        x = self.win.winfo_x() + e.x - self._dx
        y = self.win.winfo_y() + e.y - self._dy
        self.win.geometry(f"+{x}+{y}")

    def _update_coord(self):
        if self._anchor_pos:
            cx, cy = self._anchor_pos
            self._coord_var.set(f"({cx}, {cy})")

    def _get_cursor_pos(self):
        pt = ctypes.wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return pt.x, pt.y

    def _on_release(self, e):
        mouse_x, mouse_y = self._get_cursor_pos()
        self._anchor_pos = (mouse_x, mouse_y)
        wx = mouse_x - CROSSHAIR_SIZE // 2
        wy = mouse_y - CROSSHAIR_SIZE // 2
        self.win.geometry(f"+{wx}+{wy}")
        self._update_coord()
