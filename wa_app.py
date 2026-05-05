# wa_app.py
import ctypes

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    ctypes.windll.user32.SetProcessDPIAware()

import re
import time
import threading
import tkinter as tk
from tkinter import ttk, messagebox
import pyautogui
import os

from wa_config import DEFAULT_FONT_SIZE
from wa_anchor import AnchorOverlay
from wa_prompt_lib import PromptLibrary
from wa_notes import NoteManager, NoteListPanel, NoteChip
from wa_code_importer import CodeImporter
from wa_session import SessionManager


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("桌面助手")
        self.geometry("1400x900")
        self.font_size = tk.IntVar(value=DEFAULT_FONT_SIZE)
        self.font_size.trace_add("write", lambda *_: self._refresh_fonts())
        self.anchor = AnchorOverlay(self)
        self._paste_enter = tk.BooleanVar(value=False)

        style = ttk.Style()
        style.configure("Treeview", font=("", 10))
        style.configure("Treeview.Heading", font=("", 10, "bold"))

        self._build_ui()
        self.attributes('-topmost', True)
        self._session = SessionManager(self)
        self._rebuild_tab_bar()

        # 延迟到窗口完全显示后设置焦点
        self.after(100, self._init_focus)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _init_focus(self):
        """窗口显示后初始化焦点"""
        self.editor.focus_force()

    def _build_ui(self):
        self._build_toolbar()
        self._build_main_panes()

    def _set_ui_enabled(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        self.editor.configure(state=state)
        for w in self._right_btns:
            w.configure(state=state)

    def _on_close(self):
        self._session._save_cache()
        self.destroy()

    def _build_toolbar(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=8, pady=4)
        ttk.Label(top, text="字号:").pack(side="left")
        ttk.Spinbox(top, from_=8, to=24, textvariable=self.font_size,
                    width=4).pack(side="left", padx=4)

        session_menu = tk.Menu(self, tearoff=0)
        session_menu.add_command(label="新建会话", command=lambda: self._session.new_session())
        session_menu.add_command(label="保存会话", command=lambda: self._session.save_session())
        session_menu.add_command(label="保存所有会话", command=lambda: self._session.save_all_sessions())
        session_menu.add_command(label="另存会话", command=lambda: self._session.save_session_as())
        session_menu.add_command(label="载入会话", command=lambda: self._session.load_session())
        session_menu.add_separator()
        session_menu.add_command(label="关闭会话", command=lambda: self._session.close_tab(self._session.current_tab))

        session_btn = ttk.Button(top, text="会话 ▾", width=7)
        session_btn.configure(command=lambda b=session_btn: session_menu.post(
            b.winfo_rootx(), b.winfo_rooty() + b.winfo_height()))
        session_btn.pack(side="left", padx=4)

        self._collapsed = False
        self._collapse_btn = ttk.Button(top, text="▲", width=2, command=self._toggle_collapse)
        self._collapse_btn.pack(side="left", padx=6)

        self._right_btns = []
        for text, cmd in [
            ("粘贴到锚点", self._copy_and_paste_to_anchor),
            ("合并并复制", self._merge_and_copy),
            ("只复制", self._copy_only),
            ("合并", self._merge_only),
            ("⊕ 锚点", self._open_anchor),
        ]:
            btn = ttk.Button(top, text=text, command=cmd)
            btn.pack(side="right", padx=2)
            self._right_btns.append(btn)

        self._right_btns[0].bind("<Button-3>", self._on_paste_anchor_right_click)

    def _build_tab_bar(self):
        tab_bar = ttk.Frame(self)
        tab_bar.pack(fill="x", padx=8, pady=(0, 2))
        self._tab_bar = tab_bar
        self._tab_buttons = {}
        self._rebuild_tab_bar()

    def _build_main_panes(self):
        outer = ttk.Frame(self)
        outer.pack(fill="both", expand=True, padx=8, pady=4)

        # 固定宽度的 session tab 列
        self._tab_bar = tk.Frame(outer, width=240)
        self._tab_bar.pack(side="left", fill="y")
        self._tab_bar.pack_propagate(False)
        self._tab_buttons = {}

        h_paned = ttk.PanedWindow(outer, orient="horizontal")
        h_paned.pack(side="left", fill="both", expand=True)
        self._h_paned = h_paned

        left_paned = ttk.PanedWindow(h_paned, orient="vertical")
        h_paned.add(left_paned, weight=1)
        self._build_prompt_lib(left_paned)
        self._build_note_panel(left_paned)
        self._build_code_importer(left_paned)

        right_paned = ttk.PanedWindow(h_paned, orient="vertical")
        h_paned.add(right_paned, weight=10)
        self._build_editor(right_paned)
        self._build_preview(right_paned)

        self.note_mgr.bind_editor(self.editor)
        self.note_mgr.on_fold = self._do_merge
        self.bind("<Map>", lambda e: self.after(50, lambda: self._h_paned.sashpos(0, 800)))

    def _build_prompt_lib(self, parent):
        lib_frame = ttk.Frame(parent)
        parent.add(lib_frame, weight=1)
        self.prompt_lib = PromptLibrary(lib_frame, self.font_size)
        self.prompt_lib.pack(fill="both", expand=True)

    def _build_note_panel(self, parent):
        note_frame = ttk.Frame(parent)
        parent.add(note_frame, weight=1)
        self.note_mgr = NoteManager(self, self.font_size)
        self.note_list = NoteListPanel(note_frame, self.note_mgr)
        self.note_mgr.list_panel = self.note_list
        self.note_list.pack(fill="both", expand=True)
        if hasattr(self.note_mgr, '_pending_tree') and self.note_mgr._pending_tree:
            self.note_list.tree_data = self.note_mgr._pending_tree
            self.note_list._root_dict = self.note_list.tree_data
        self.note_list.refresh()

    def _build_code_importer(self, parent):
        code_frame = ttk.Frame(parent)
        parent.add(code_frame, weight=4)
        ttk.Label(code_frame, text="【代码导入】", font=("", 10, "bold")).pack(anchor="w")
        self.code_importer = CodeImporter(code_frame, self.font_size)
        self.code_importer.pack(fill="both", expand=True)

    def _build_editor(self, parent):
        editor_frame = ttk.Frame(parent)
        parent.add(editor_frame, weight=1)

        editor_header = ttk.Frame(editor_frame)
        editor_header.pack(fill="x")
        self._editor_enabled = tk.BooleanVar(value=True)
        self._editor_label = tk.Label(editor_header, text="【修改要求（主编辑区）】",
                                      font=("", 10, "bold"), fg="black")
        self._editor_label.pack(side="left")
        self._editor_label.bind("<Button-3>", self._on_editor_label_right_click)

        editor_scroll = ttk.Scrollbar(editor_frame, orient="vertical")
        editor_scroll.pack(side="right", fill="y")
        self.editor = tk.Text(editor_frame, font=("", self.font_size.get()), wrap="word",
                              yscrollcommand=editor_scroll.set, takefocus=True)
        self.editor.pack(fill="both", expand=True)
        editor_scroll.config(command=self.editor.yview)
        self.editor.bind("<Button-3>", self._on_editor_right_click)
        # 添加点击时获取焦点的绑定
        self.editor.bind("<Button-1>", lambda e: self.editor.focus_set(), add="+")

    def _build_preview(self, parent):
        preview_frame = ttk.Frame(parent)
        parent.add(preview_frame, weight=1)
        ttk.Label(preview_frame, text="【合并预览】", font=("", 10, "bold")).pack(anchor="w")
        preview_scroll = ttk.Scrollbar(preview_frame, orient="vertical")
        preview_scroll.pack(side="right", fill="y")
        self.preview = tk.Text(preview_frame, font=("", self.font_size.get()),
                               wrap="word", state="disabled", bg="#f5f5f5",
                               yscrollcommand=preview_scroll.set)
        self.preview.pack(fill="both", expand=True)
        preview_scroll.config(command=self.preview.yview)

    def _on_editor_right_click(self, event):
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="清除全部文本", command=self._editor_clear_all)
        menu.add_command(label="全部启用", command=lambda: self._editor_set_all_chips(True))
        menu.add_command(label="全部禁用", command=lambda: self._editor_set_all_chips(False))
        menu.post(event.x_root, event.y_root)

    def _editor_clear_all(self):
        self.editor.delete("1.0", "end")

    def _editor_set_all_chips(self, enabled: bool):
        for key, value, index in self.editor.dump("1.0", "end", window=True):
            if key == "window":
                try:
                    widget = self.editor.nametowidget(value)
                except Exception:
                    continue
                if not getattr(widget, "_note_chip_id", None):
                    continue
                if getattr(widget, "_enabled", True) != enabled:
                    widget._enabled = enabled
                    if enabled:
                        widget.config(bg="#4a90d9")
                    else:
                        widget.config(bg="#4caf50")
                    # 同步菜单文字（通过 chip 的 _menu）
                    chip_menu = getattr(widget, "_chip_menu_ref", None)
                    if chip_menu:
                        chip_menu.entryconfig(1, label="禁用（合并时跳过内容）" if enabled else "启用（合并时替换内容）")

    def _on_editor_label_right_click(self, event):
        menu = tk.Menu(self, tearoff=0)
        if self._editor_enabled.get():
            menu.add_command(label="禁用（合并时跳过）", command=self._disable_editor)
        else:
            menu.add_command(label="启用（合并时包含）", command=self._enable_editor)
        menu.post(event.x_root, event.y_root)

    def _disable_editor(self):
        self._editor_enabled.set(False)
        self._editor_label.config(fg="gray")

    def _enable_editor(self):
        self._editor_enabled.set(True)
        self._editor_label.config(fg="black")

    def _toggle_collapse(self):
        if self._collapsed:
            self._h_paned.pack(fill="both", expand=True, padx=8, pady=4)
            x, y = self.winfo_x(), self.winfo_y()
            self.geometry(f"{self._saved_size}+{x}+{y}")
            self._collapse_btn.config(text="▲")
            self._collapsed = False
        else:
            self._saved_size = f"{self.winfo_width()}x{self.winfo_height()}"
            self._h_paned.pack_forget()
            self.update_idletasks()
            w = self.winfo_width()
            h = self.winfo_reqheight()
            x, y = self.winfo_x(), self.winfo_y()
            self.geometry(f"{w}x{h}+{x}+{y}")
            self._collapse_btn.config(text="▼")
            self._collapsed = True

    def _on_paste_anchor_right_click(self, event):
        menu = tk.Menu(self, tearoff=0)
        label = "✓ 粘贴后自动回车" if self._paste_enter.get() else "粘贴后自动回车"
        menu.add_command(label=label, command=self._toggle_paste_enter)
        menu.post(event.x_root, event.y_root)

    def _toggle_paste_enter(self):
        self._paste_enter.set(not self._paste_enter.get())

    def _copy_and_paste_to_anchor(self):
        if not self.anchor.visible:
            messagebox.showwarning("提示", "请先显示锚点")
            return
        merged = self._do_merge()
        self.clipboard_clear()
        self.clipboard_append(merged)
        cx, cy = self.anchor.get_anchor_pos()
        orig_x, orig_y = pyautogui.position()
        do_enter = self._paste_enter.get()

        def do_paste():
            pyautogui.moveTo(cx, cy)
            self.after(0, self.anchor.hide)
            time.sleep(0.1)
            pyautogui.click()
            time.sleep(0.1)
            pyautogui.hotkey("ctrl", "v")
            if do_enter:
                time.sleep(0.1)
                pyautogui.press("enter")
            time.sleep(0.1)
            self.after(0, self.anchor.show)
            pyautogui.moveTo(orig_x, orig_y)

        threading.Thread(target=do_paste, daemon=True).start()

    def _copy_and_paste_content_to_anchor(self, content):
        """直接将指定内容粘贴到锚点（供便签窗口/列表调用）"""
        if not self.anchor.visible:
            messagebox.showwarning("提示", "请先显示锚点")
            return
        self.clipboard_clear()
        self.clipboard_append(content)
        cx, cy = self.anchor.get_anchor_pos()
        orig_x, orig_y = pyautogui.position()
        do_enter = self._paste_enter.get()

        def do_paste():
            pyautogui.moveTo(cx, cy)
            self.after(0, self.anchor.hide)
            time.sleep(0.1)
            pyautogui.click()
            time.sleep(0.1)
            pyautogui.hotkey("ctrl", "v")
            if do_enter:
                time.sleep(0.1)
                pyautogui.press("enter")
            time.sleep(0.1)
            self.after(0, self.anchor.show)
            pyautogui.moveTo(orig_x, orig_y)

        threading.Thread(target=do_paste, daemon=True).start()

    def _do_merge(self):
        instructions = self.prompt_lib.get_selected_contents()
        instr_block = "\n".join(instructions)

        if self._editor_enabled.get():
            editor = self.editor
            template_parts = []
            for key, value, index in editor.dump("1.0", "end-1c", text=True, window=True):
                if key == "text":
                    template_parts.append(value)
                elif key == "window":
                    widget = editor.nametowidget(value)
                    note_id = getattr(widget, "_note_chip_id", None)
                    if note_id and getattr(widget, "_enabled", True):
                        template_parts.append(f"{{{{{note_id}}}}}")
            template = "".join(template_parts)
            note_contents = self.note_mgr.get_note_contents()

            def replace_slot(m):
                key = m.group(1)
                return note_contents.get(key, m.group(0))

            req_block = re.sub(r"\{\{([^}]+)\}\}", replace_slot, template)
        else:
            req_block = ""

        code_block = self.code_importer.get_code_block()

        parts = []
        if instr_block.strip():
            parts.append(f"── 修改指令 ──────────────────\n{instr_block}")
        if req_block.strip():
            parts.append(f"── 用户要求 ──────────────────\n{req_block}")
        if code_block.strip():
            parts.append(f"── 代码或文件 ──────────────────────\n{code_block}")
        merged = "\n\n".join(parts)

        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", merged)
        self.preview.configure(state="disabled")

        if self.note_list:
            self.note_list.refresh()
        return merged

    def _merge_only(self):
        self._do_merge()

    def _copy_only(self):
        content = self.preview.get("1.0", "end-1c")
        if content.strip():
            self.clipboard_clear()
            self.clipboard_append(content)

    def _merge_and_copy(self):
        merged = self._do_merge()
        self.clipboard_clear()
        self.clipboard_append(merged)

    def _refresh_fonts(self):
        sz = self.font_size.get()
        self.editor.configure(font=("", sz))
        self.preview.configure(font=("", sz))
        self.prompt_lib.refresh_fonts()
        self.note_mgr.refresh_fonts()

    def get_editor_enabled(self):
        return self._editor_enabled.get()

    def set_editor_enabled(self, value: bool):
        if value:
            self._enable_editor()
        else:
            self._disable_editor()

    def _open_anchor(self):
        if self.anchor.visible:
            self.anchor.hide()
        else:
            self.anchor.show()

    def _rebuild_tab_bar(self):
        for w in self._tab_bar.winfo_children():
            w.destroy()
        self._tab_buttons = {}
        if not hasattr(self, '_session'):
            return

        scrollbar = ttk.Scrollbar(self._tab_bar, orient="vertical")
        scrollbar.pack(side="right", fill="y")

        canvas = tk.Canvas(self._tab_bar, yscrollcommand=scrollbar.set, width=110, highlightthickness=0)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=canvas.yview)

        inner = ttk.Frame(canvas)
        canvas_win = canvas.create_window((0, 0), window=inner, anchor="nw")

        def _on_configure(e):
            canvas.configure(scrollregion=canvas.bbox("all"))

        inner.bind("<Configure>", _on_configure)

        for tab_id in self._session.tabs:
            self._add_tab_button(tab_id, inner)

    def _add_tab_button(self, tab_id, parent=None):
        if parent is None:
            parent = self._tab_bar
        tab = self._session.tabs[tab_id]
        is_active = (tab_id == self._session.current_tab)
        frame = ttk.Frame(parent, relief="sunken" if is_active else "flat", borderwidth=1)
        frame.pack(fill="x", padx=2, pady=1)
        name = os.path.basename(tab["path"]) if tab["path"] else "未命名"
        close_btn = tk.Button(frame, text="×", relief="flat", fg="gray",
                              font=("", 8), padx=2,
                              command=lambda tid=tab_id: self._session.close_tab(tid))
        close_btn.pack(side="left", pady=1)
        btn = tk.Button(frame, text=name, relief="flat", anchor="w",
                        bg="#d0e8ff" if is_active else "#f0f0f0",
                        command=lambda tid=tab_id: self._session.switch_tab(tid))
        btn.pack(side="left", fill="x", expand=True, padx=(2, 4), pady=1)
        self._tab_buttons[tab_id] = (frame, btn)


if __name__ == "__main__":
    app = App()
    app.mainloop()
