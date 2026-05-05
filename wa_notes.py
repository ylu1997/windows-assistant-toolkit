# wa_notes.py
import threading
import asyncio
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from wa_config import DATA_DIR, NOTES_DEFAULT_FILE, DEFAULT_FONT_SIZE
from wa_utils import (build_bar, tree_collect_open_state,
                      tree_refresh_padding, _is_folder,
                      tree_ordered_insert)  # build_bar: 前 max_visible 个渲染为按钮，其余收入 … 下拉菜单
from wa_tree_mixin import TreeDragMixin, TreeNodeMixin


class NoteChip:
    def __init__(self, text_widget, note_id, display_name, font_size):
        self.text_widget = text_widget
        self.note_id = note_id
        self._holder = tk.Frame(text_widget, width=0, height=0)
        self._enabled = True  # True=蓝色启用，False=绿色禁用

        self.label = tk.Label(
            text_widget,
            text=f"[{display_name}]",
            font=("", font_size, "bold"),
            bg="#4a90d9", fg="white",
            relief="raised", padx=3, pady=1,
            cursor="fleur",
        )
        self.label._note_chip_id = note_id
        self.label._enabled = True

        self._cursor_line = tk.Frame(
            text_widget, width=2, bg="#ff6600", cursor="fleur"
        )

        self._drag_data = {}
        self.label.bind("<ButtonPress-1>",   self._on_press)
        self.label.bind("<B1-Motion>",       self._on_drag)
        self.label.bind("<ButtonRelease-1>", self._on_release)
        self.label.bind("<Button-3>",        self._on_right_click)

        self._menu = tk.Menu(self.label, tearoff=0)
        self._menu.add_command(label="取消（删除）", command=self._remove)
        self._menu.add_command(label="禁用（合并时跳过内容）", command=self._toggle_enabled)
        self.label._chip_menu_ref = self._menu  #

    def _toggle_enabled(self):
        self._enabled = not self._enabled
        self.label._enabled = self._enabled
        if self._enabled:
            self.label.config(bg="#4a90d9")
            self._menu.entryconfig(1, label="禁用（合并时跳过内容）")
        else:
            self.label.config(bg="#4caf50")
            self._menu.entryconfig(1, label="启用（合并时替换内容）")


    def _on_right_click(self, e):
        self._menu.post(e.x_root, e.y_root)

    def insert_at(self, index):
        self.text_widget.window_create(index, window=self.label)

    def _get_index(self):
        return self.text_widget.index(self.label)

    def _clear_preview(self):
        self._cursor_line.place_forget()

    def _on_press(self, e):
        self._drag_data = {"moving": False}

    def _on_drag(self, e):
        self._drag_data["moving"] = True
        tw = self.text_widget
        rx = e.x_root - tw.winfo_rootx()
        ry = e.y_root - tw.winfo_rooty()
        idx = tw.index(f"@{rx},{ry}")
        try:
            bbox = tw.bbox(idx)
            if bbox:
                x, y, w, h = bbox
                self._cursor_line.place(x=x, y=y, width=2, height=h)
                self._cursor_line.lift()
        except tk.TclError:
            pass

    def _on_release(self, e):
        self._clear_preview()
        if not self._drag_data.get("moving"):
            return
        tw = self.text_widget
        rx = e.x_root - tw.winfo_rootx()
        ry = e.y_root - tw.winfo_rooty()
        old_idx = self._get_index()
        mark = f"_chip_move_{id(self)}"
        new_idx = tw.index(f"@{rx},{ry}")
        tw.mark_set(mark, new_idx)
        tw.mark_gravity(mark, "left")
        self.label.place(in_=self._holder, x=0, y=0)
        tw.delete(old_idx)
        tw.window_create(mark, window=self.label)
        tw.mark_unset(mark)
        self._drag_data["moving"] = False

    def _remove(self):
        self._clear_preview()
        idx = self._get_index()
        self.text_widget.delete(idx)
        self._holder.destroy()
        self._cursor_line.destroy()
        self.label.destroy()


class NoteWindow:
    def __init__(self, root, note_id, font_var, on_delete, on_insert, on_title_change=None, on_rename=None,
                 on_renamed=None, on_fold=None, on_paste_anchor=None):
        self.note_id = note_id
        self.font_var = font_var
        self.on_delete = on_delete
        self._on_rename = on_rename
        self._on_fold = on_fold
        self._on_paste_anchor = on_paste_anchor  # 新增
        self._is_expanded = True
        self._expanded_geometry = None
        self._on_renamed = on_renamed

        # ... (ws 相关字段不变) ...
        self._ws_loop = None
        self._ws_task = None
        self._ws_connected = False
        self._ws_thread = None
        self._ws_stop_event = threading.Event()
        self._ws = None
        self._ws_url = None

        self.toplevel = tk.Toplevel(root)
        self.toplevel.title(note_id)
        self.toplevel.attributes("-topmost", True)
        self.toplevel.protocol("WM_DELETE_WINDOW", self._fold)

        bar = ttk.Frame(self.toplevel)
        bar.pack(fill="x")
        self.title_var = tk.StringVar(value=note_id)
        if on_title_change:
            self.title_var.trace_add("write", lambda *_: on_title_change())

        ttk.Label(bar, textvariable=self.title_var, width=12, relief="sunken",
                  anchor="w").pack(side="left", padx=2)
        ttk.Button(bar, text="重命名", command=self._rename).pack(side="left", padx=2)
        ttk.Button(bar, text="插入位置",
                   command=lambda: on_insert(self.note_id, None)).pack(side="left", padx=2)
        # 新增：粘贴到锚点按钮
        if on_paste_anchor:
            ttk.Button(bar, text="粘贴到锚点",
                       command=lambda: on_paste_anchor(self.note_id)).pack(side="left", padx=2)

        self._expand_btn = ttk.Button(bar, text="▼", command=self._toggle_expand, width=2)
        self._expand_btn.pack(side="left", padx=2)
        self._ws_btn = ttk.Button(bar, text="抓取WS", command=self._fetch_ws)
        self._ws_btn.pack(side="left", padx=2)
        ttk.Button(bar, text="复制", command=self._copy_text).pack(side="left", padx=2)
        ttk.Button(bar, text="×", command=self._fold, width=2).pack(side="right")

        self.text = tk.Text(self.toplevel, width=30, height=8,
                            font=("", font_var.get()), wrap="word")
        self.text.pack(fill="both", expand=True, padx=4, pady=4)

        bar.bind("<ButtonPress-1>", self._drag_start)
        bar.bind("<B1-Motion>", self._drag_move)
        self._dx = self._dy = 0
        self.toplevel.withdraw()

    def _copy_text(self):
        content = self.get_content()
        self.toplevel.clipboard_clear()
        self.toplevel.clipboard_append(content)

    def _toggle_expand(self):
        if self._is_expanded:
            self._expanded_geometry = self.toplevel.geometry()
            self.text.pack_forget()
            self._expand_btn.config(text="▶")
            self._is_expanded = False
            self.toplevel.update_idletasks()
            w = self.toplevel.winfo_width()
            h = self.toplevel.winfo_reqheight()
            x = self.toplevel.winfo_x()
            y = self.toplevel.winfo_y()
            self.toplevel.geometry(f"{w}x{h}+{x}+{y}")
        else:
            self.text.pack(fill="both", expand=True, padx=4, pady=4)
            self._expand_btn.config(text="▼")
            self._is_expanded = True
            if self._expanded_geometry:
                self.toplevel.geometry(self._expanded_geometry)

    def _fetch_ws(self):
        if self._ws_connected:
            self._stop_ws()
            self._ws_btn.config(text="抓取WS")
            return
        if self._ws_thread and self._ws_thread.is_alive():
            return

        dlg = tk.Toplevel(self.toplevel)
        dlg.title("抓取 WebSocket")
        dlg.attributes("-topmost", True)
        dlg.grab_set()
        dlg.resizable(False, False)

        ttk.Label(dlg, text="服务器地址：").grid(row=0, column=0, padx=8, pady=6, sticky="w")
        url_var = tk.StringVar(value="wss://localhost:8081")
        ttk.Entry(dlg, textvariable=url_var, width=32).grid(row=0, column=1, padx=8, pady=6)

        def confirm():
            url = url_var.get().strip()
            if not url:
                return
            dlg.destroy()
            self.toplevel.lift()
            self._ws_connected = True
            self._ws_btn.config(text="监听中")
            self._ws_thread = threading.Thread(
                target=self._run_ws, args=(url,), daemon=True
            )
            self._ws_thread.start()

        ttk.Button(dlg, text="确定", command=confirm).grid(row=1, column=0, columnspan=2, pady=8)
        dlg.update_idletasks()
        tw = self.toplevel
        x = tw.winfo_rootx() + (tw.winfo_width() - dlg.winfo_width()) // 2
        y = tw.winfo_rooty() - dlg.winfo_height() - 4
        dlg.geometry(f"+{x}+{y}")

    def _run_ws(self, url):
        self._ws_url = url
        self._ws_stop_event.clear()
        self._ws_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._ws_loop)
        try:
            self._ws_loop.run_until_complete(self._ws_client(url))
        finally:
            self._ws_loop.close()
            self._ws_loop = None
            self._ws = None
            self._ws_connected = False

            def _reset_btn():
                try:
                    if self.toplevel.winfo_exists():
                        self._ws_btn.config(text="抓取WS")
                except Exception:
                    pass

            self.toplevel.after(0, _reset_btn)

    def _stop_ws(self):
        self._ws_connected = False
        self._ws_stop_event.set()
        if self._ws and self._ws_loop and self._ws_loop.is_running():
            asyncio.run_coroutine_threadsafe(self._ws.close(), self._ws_loop)

    async def _ws_client(self, uri):
        import ssl, websockets
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE

        while self._ws_connected:
            try:
                async with websockets.connect(
                        uri, ssl=ssl_context if uri.startswith("wss") else None,
                        ping_timeout=10, close_timeout=5, open_timeout=5
                ) as ws:
                    self._ws = ws
                    async for message in ws:
                        if not self._ws_connected:
                            return
                        try:
                            data = json.loads(message)
                            if data.get("message_source") != "user":
                                continue
                            if not data.get("is_user_message", False):
                                continue
                            if data.get("type") != "message":
                                continue
                            if data.get("is_history", False):
                                continue
                            content = data.get("content", "")
                            if content:
                                self.text.delete("1.0", "end")
                                self.text.insert("1.0", content)
                        except json.JSONDecodeError:
                            self.text.delete("1.0", "end")
                            self.text.insert("1.0", message)
            except Exception:
                pass
            finally:
                self._ws = None

            if self._ws_connected:
                for _ in range(30):
                    if self._ws_stop_event.is_set():
                        return
                    await asyncio.sleep(0.1)

    def _rename(self):
        new_name = simpledialog.askstring("重命名", "新名称：", initialvalue=self.title_var.get(),
                                          parent=self.toplevel)
        if not new_name or new_name == self.title_var.get():
            return
        if self._on_rename and not self._on_rename(self.note_id, new_name):
            messagebox.showwarning("重命名失败", f"名称 '{new_name}' 已存在", parent=self.toplevel)
            return
        old_name = self.title_var.get()
        self.title_var.set(new_name)
        if self._on_renamed:
            self._on_renamed(self.note_id, old_name, new_name)

    def _fold(self):
        self.toplevel.withdraw()
        if self._on_fold:
            self._on_fold()


    def delete(self):
        self._stop_ws()
        self.on_delete()
        self.toplevel.destroy()

    def _drag_start(self, e):
        self._dx, self._dy = e.x, e.y

    def _drag_move(self, e):
        x = self.toplevel.winfo_x() + e.x - self._dx
        y = self.toplevel.winfo_y() + e.y - self._dy
        self.toplevel.geometry(f"+{x}+{y}")

    def get_content(self):
        return self.text.get("1.0", "end-1c")

    def refresh_font(self):
        self.text.configure(font=("", self.font_var.get()))


class NoteManager:
    def __init__(self, root, font_var):
        self.root = root
        self.font_var = font_var
        self.notes = {}
        self._counter = 0
        self._slot_pending = False
        self._pending_note_id = None
        self.list_panel = None
        self.on_fold = None

    def _make_note_window(self, note_id):
        return NoteWindow(
            self.root, note_id, self.font_var,
            on_delete=lambda nid=note_id: self._delete_note(nid),
            on_insert=self._start_slot_insert,
            on_title_change=lambda: self.list_panel.refresh() if self.list_panel else None,
            on_rename=self._check_rename,
            on_renamed=self._on_note_renamed,
            on_fold=lambda: self.on_fold() if self.on_fold else None,
            on_paste_anchor=self._paste_note_to_anchor,
        )

    def _paste_note_to_anchor(self, note_id):
        win = self.notes.get(note_id)
        if not win:
            return
        content = win.get_content()
        if hasattr(self.root, '_copy_and_paste_content_to_anchor'):
            self.root._copy_and_paste_content_to_anchor(content)

    def new_note(self, target_dict=None):
        self._counter += 1
        note_id = f"note_{self._counter}"
        win = self._make_note_window(note_id)
        self.notes[note_id] = win
        if target_dict is not None:
            target_dict[note_id] = note_id
        if self.list_panel:
            self.list_panel.refresh()

    def _check_rename(self, note_id, new_name):
        for nid, win in self.notes.items():
            if nid != note_id and win.title_var.get() == new_name:
                return False
        return True

    def _on_note_renamed(self, note_id, old_name, new_name):
        if not hasattr(self, '_editor'):
            return
        editor = self._editor
        for key, value, index in editor.dump("1.0", "end", window=True):
            if key == "window":
                try:
                    widget = editor.nametowidget(value)
                except Exception:
                    continue
                if getattr(widget, "_note_chip_id", None) == note_id:
                    widget.config(text=f"[{new_name}]")

    def _delete_note(self, nid):
        self.notes.pop(nid, None)
        if self.list_panel:
            self.list_panel.refresh()

    def withdraw_all(self):
        for win in self.notes.values():
            win.toplevel.withdraw()

    def show_all(self):
        for win in self.notes.values():
            win.toplevel.deiconify()

    def get_note_contents(self):
        return {nid: win.get_content() for nid, win in self.notes.items()}

    def refresh_fonts(self):
        for win in self.notes.values():
            win.refresh_font()

    def _start_slot_insert(self, note_id, _):
        self._slot_pending = True
        self._pending_note_id = note_id
        # 进入等待点击模式，改变光标提示用户
        if hasattr(self, '_editor'):
            self._editor.config(cursor="crosshair")

    def bind_editor(self, text_widget, note_mgr_ref=None):
        self._editor = text_widget
        text_widget.bind("<Button-1>", self._on_editor_click, add="+")

    def _on_editor_click(self, event):
        if not self._slot_pending:
            return
        widget = event.widget
        idx = widget.index(f"@{event.x},{event.y}")
        win = self.notes.get(self._pending_note_id)
        display = win.title_var.get() if win else self._pending_note_id
        chip = NoteChip(widget, self._pending_note_id, display, self.font_var.get())
        chip.insert_at(idx)
        self._slot_pending = False
        self._pending_note_id = None
        widget.config(cursor="")  # 恢复光标


class NoteListPanel(ttk.Frame, TreeNodeMixin, TreeDragMixin):
    PREVIEW_LEN = 20

    def __init__(self, parent, note_mgr):
        super().__init__(parent)
        self.note_mgr = note_mgr
        self.tree_data = {}
        self._root_dict = self.tree_data
        self._build_ui()

    def _do_refresh(self):
        self.refresh()

    def _insert_nodes(self, parent_iid, node_dict, open_state=None):
        items = sorted(node_dict.items(),
                       key=lambda kv: (0 if _is_folder(kv[1]) else 1))
        for key, val in items:
            iid = (parent_iid + "/" if parent_iid else "") + key
            if _is_folder(val):
                is_open = open_state.get(iid, True) if open_state is not None else True
                self.tree.insert(parent_iid, "end", iid=iid,
                                 text="📁", values=(key, ""), open=is_open)
                self._insert_nodes(iid, val["children"], open_state)
            else:
                win = self.note_mgr.notes.get(val)
                if not win:
                    continue
                title = win.title_var.get()
                content = win.get_content()
                preview = content[:self.PREVIEW_LEN].replace("\n", " ")
                if len(content) > self.PREVIEW_LEN:
                    preview += "…"
                self.tree.insert(parent_iid, "end", iid=iid,
                                 text="📝", values=(title, preview))

    def _build_ui(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 2))
        ttk.Label(bar, text="【便签列表】", font=("", 10, "bold")).pack(side="left")

        self._add_menu = tk.Menu(self, tearoff=0)
        self._add_menu.add_command(label="新建文件夹", command=self._add_folder)
        self._add_menu.add_command(label="新建便签", command=self._new_note)

        add_btn = ttk.Button(bar, text="新建", width=10, command=self._popup_add_menu)
        add_btn.pack(side="left", padx=1)
        self._add_btn = add_btn

        small_btns = [
            ("删除", self._delete_selected),
            ("收起", self.note_mgr.withdraw_all),
            ("展开", self.note_mgr.show_all),
            ("监听WS", self._toggle_ws),
            ("工作流", self._open_workflow),   # ← 新增
        ]
        visible, overflow = small_btns[:3], small_btns[3:]

        for text, cmd in visible:
            ttk.Button(bar, text=text, width=10, command=cmd).pack(side="left", padx=1)
        if overflow:
            omenu = tk.Menu(bar, tearoff=0)
            for text, cmd in overflow:
                omenu.add_command(label=text, command=cmd)
            obtn = ttk.Button(bar, text="…", width=2)
            obtn.configure(command=lambda b=obtn, m=omenu: m.post(
                b.winfo_rootx(), b.winfo_rooty() + b.winfo_height()))
            obtn.pack(side="left", padx=1)

        tree_frame = ttk.Frame(self)
        tree_frame.pack(fill="both", expand=True)

        cols = ("title", "preview")
        self.tree = ttk.Treeview(tree_frame, columns=cols,
                                 show="tree headings",
                                 selectmode="browse", height=6)
        self.tree.heading("#0", text="", anchor="w")
        self.tree.heading("title", text="标题", anchor="w")
        self.tree.heading("preview", text="内容预览", anchor="w")
        self.tree.column("#0", width=80, stretch=False, minwidth=80)
        self.tree.column("title", width=90, stretch=False)
        self.tree.column("preview", width=160, stretch=True)

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<Motion>", self._on_tree_motion)
        self.tree.bind("<Leave>", self._on_tree_leave)

        self._ctx_menu = tk.Menu(self, tearoff=0)
        self._preview_popup = None
        self._preview_after_id = None
        self._preview_iid = None
        self._bind_drag()

    def _open_workflow(self):
        from wa_workflow import WorkflowEditor
        if not hasattr(self, '_workflow_editor'):
            self._workflow_editor = WorkflowEditor(
                self.winfo_toplevel(),
                note_mgr=self.note_mgr,  # 绑定便签管理器
            )
        self._workflow_editor.open()

    def _on_right_click(self, event):
        iid = self.tree.identify_row(event.y)
        menu = self._ctx_menu
        menu.delete(0, "end")
        if not iid:
            menu.add_command(label="新建文件夹", command=self._add_folder)
            menu.add_command(label="新建便签", command=self._new_note)
            menu.post(event.x_root, event.y_root)
            return
        self.tree.selection_set(iid)
        if self._is_folder_iid(iid):
            menu.add_command(label="删除", command=self._delete_selected)
            menu.add_command(label="挪到上一级", command=lambda: self._move_to_parent(iid))
            menu.add_command(label="修改名称", command=lambda: self._rename_folder(iid))
        else:
            menu.add_command(label="删除", command=self._delete_selected)
            menu.add_command(label="修改", command=lambda: self._open_note(iid))
            menu.add_command(label="插入位置", command=lambda: self._insert_note(iid))
            menu.add_command(label="粘贴到锚点", command=lambda: self._paste_note_to_anchor(iid))  # 新增
        menu.add_separator()
        menu.add_command(label="新建文件夹", command=self._add_folder)
        menu.add_command(label="新建便签", command=self._new_note)
        menu.post(event.x_root, event.y_root)

    def _insert_note(self, iid):
        nid = self._get_val(iid)
        if self.note_mgr.notes.get(nid):
            self.note_mgr._start_slot_insert(nid, None)

    def _paste_note_to_anchor(self, iid):
        nid = self._get_val(iid)
        self.note_mgr._paste_note_to_anchor(nid)

    def _open_note(self, iid):
        win = self.note_mgr.notes.get(self._get_val(iid))
        if win:
            win.toplevel.deiconify()
            win.toplevel.lift()

    def _sync_notes(self):
        existing = set(self._iter_note_ids(self.tree_data))
        for nid in list(self.note_mgr.notes):
            if nid not in existing:
                self.tree_data[nid] = nid
        self._prune(self.tree_data)

    def _prune(self, node_dict):
        for k in list(node_dict):
            v = node_dict[k]
            if _is_folder(v):
                self._prune(v["children"])
            elif not isinstance(v, str) or v not in self.note_mgr.notes:
                del node_dict[k]

    def _iter_note_ids(self, node_dict):
        for v in node_dict.values():
            if _is_folder(v):
                yield from self._iter_note_ids(v["children"])
            elif isinstance(v, str):
                yield v

    def refresh(self):
        self._sync_notes()
        open_state = tree_collect_open_state(self.tree)
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._insert_nodes("", self.tree_data, open_state)
        tree_refresh_padding(self.tree, 2)

    def _do_drag_move(self, src_iid, dst_iid, mode="into"):
        src_parent, src_key = self._resolve(src_iid)
        src_val = src_parent.pop(src_key)
        if mode == "into" and self._is_folder_iid(dst_iid):
            dst_dict = self._get_val(dst_iid)["children"]
            before = None
        else:
            dst_parent, dst_key = self._resolve(dst_iid)
            dst_dict = dst_parent
            before = dst_key if mode == "before" else None
        tree_ordered_insert(dst_dict, src_key, src_val, before)
        self.refresh()

    def _popup_add_menu(self):
        b = self._add_btn
        self._add_menu.post(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def _get_selected_folder_dict(self):
        sel = self.tree.selection()
        if sel:
            iid = sel[0]
            if self._is_folder_iid(iid):
                return self._get_val(iid)["children"]
        return None

    def _new_note(self):
        self.note_mgr.new_note(target_dict=self._get_selected_folder_dict())
        self.refresh()

    def _toggle_ws(self):
        self.note_mgr.new_note(target_dict=self._get_selected_folder_dict())
        self.refresh()
        last_id = list(self.note_mgr.notes.keys())[-1]
        win = self.note_mgr.notes[last_id]
        win.toplevel.deiconify()
        win._fetch_ws()

    def _delete_selected(self):
        item = self.tree.selection()
        if not item:
            return
        iid = item[0]
        if self._is_folder_iid(iid):
            parent_dict, key = self._resolve(iid)
            children = parent_dict[key]["children"]

            dlg = tk.Toplevel(self)
            dlg.title("删除文件夹")
            dlg.attributes("-topmost", True)
            dlg.grab_set()
            dlg.resizable(False, False)
            ttk.Label(dlg, text=f"如何删除文件夹「{key}」？").pack(padx=16, pady=(12, 8))

            def _delete_all():
                dlg.destroy()

                def _del_recursive(nd):
                    for v in list(nd.values()):
                        if _is_folder(v):
                            _del_recursive(v["children"])
                        elif isinstance(v, str) and v in self.note_mgr.notes:
                            self.note_mgr.notes[v].delete()

                _del_recursive(children)
                del parent_dict[key]
                self.refresh()

            def _delete_folder_only():
                dlg.destroy()
                del parent_dict[key]
                parent_dict.update(children)
                self.refresh()

            btn_frame = ttk.Frame(dlg)
            btn_frame.pack(pady=(0, 12))
            ttk.Button(btn_frame, text="删除全部", command=_delete_all).pack(side="left", padx=8)
            ttk.Button(btn_frame, text="只删除文件夹", command=_delete_folder_only).pack(side="left", padx=8)
            ttk.Button(btn_frame, text="取消", command=dlg.destroy).pack(side="left", padx=8)
        else:
            nid = self._get_val(iid)
            if nid in self.note_mgr.notes:
                self.note_mgr.notes[nid].delete()
            else:
                parent_dict, key = self._resolve(iid)
                del parent_dict[key]
                self.refresh()

    def _on_double_click(self, event):
        item = self.tree.focus()
        if not item or self._is_folder_iid(item):
            return
        win = self.note_mgr.notes.get(self._get_val(item))
        if win:
            win.toplevel.deiconify()
            win.toplevel.lift()
    def _on_tree_motion(self, event):
        iid = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        # 只在 preview 列（#2）且是便签行时触发
        if col != "#2" or not iid or self._is_folder_iid(iid):
            self._hide_preview()
            return
        if iid == self._preview_iid:
            return
        self._hide_preview()
        self._preview_iid = iid
        # 延迟 300ms 显示，避免快速划过时闪烁
        self._preview_after_id = self.tree.after(300, lambda: self._show_preview(iid, event))

    def _on_tree_leave(self, event):
        # 鼠标移入 popup 时不关闭
        if self._preview_popup:
            try:
                px, py = self._preview_popup.winfo_rootx(), self._preview_popup.winfo_rooty()
                pw, ph = self._preview_popup.winfo_width(), self._preview_popup.winfo_height()
                if px <= event.x_root < px + pw and py <= event.y_root < py + ph:
                    return
            except Exception:
                pass
        self._hide_preview()

    def _show_preview(self, iid, event):
        nid = self._get_val(iid)
        win = self.note_mgr.notes.get(nid)
        if not win:
            return
        content = win.get_content()
        if not content:
            return

        popup = tk.Toplevel(self)
        popup.wm_overrideredirect(True)
        popup.attributes("-topmost", True)
        self._preview_popup = popup

        txt = tk.Text(popup, width=40, height=6, wrap="word",
                      font=("", 9), relief="solid", bd=1,
                      bg="#fffde7", state="normal")
        txt.insert("1.0", content)
        txt.config(state="disabled")
        txt.pack()

        def _scroll(e):
            txt.config(state="normal")
            txt.yview_scroll(int(-1 * (e.delta / 120)) if e.delta else (-1 if e.num == 4 else 1), "units")
            txt.config(state="disabled")

        txt.bind("<MouseWheel>", _scroll)
        txt.bind("<Button-4>", _scroll)
        txt.bind("<Button-5>", _scroll)

        # 离开 popup 时才关闭，同时重置 _preview_iid 使下次悬停可重新触发
        def _on_popup_leave(e):
            px, py = popup.winfo_rootx(), popup.winfo_rooty()
            pw, ph = popup.winfo_width(), popup.winfo_height()
            if not (px <= e.x_root < px + pw and py <= e.y_root < py + ph):
                self._hide_preview()

        txt.bind("<Leave>", _on_popup_leave)

        popup.update_idletasks()
        pw = popup.winfo_reqwidth()
        ph = popup.winfo_reqheight()
        x = event.x_root - pw + 10
        y = event.y_root - ph // 2
        popup.geometry(f"+{x}+{y}")

    def _hide_preview(self):
        if self._preview_after_id:
            self.tree.after_cancel(self._preview_after_id)
            self._preview_after_id = None
        self._preview_iid = None  # 重置，允许同一行再次触发
        if self._preview_popup:
            try:
                self._preview_popup.destroy()
            except Exception:
                pass
            self._preview_popup = None
