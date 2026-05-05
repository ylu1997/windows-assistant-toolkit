# wa_session.py
import json
import os
import re
import tkinter as tk
from tkinter import filedialog, messagebox
import threading

from wa_config import SESSION_DIR
from wa_notes import NoteChip
from wa_utils import _is_folder

# 缓存文件路径
_CACHE_FILE = os.path.join(SESSION_DIR, ".session_cache.json")

class SessionManager:
    def __init__(self, app):
        self.app = app
        self._tab_counter = 0
        self.tabs = {}
        self.current_tab = None
        self._auto_restore()

    # ── Tab 管理 ──────────────────────────────────────────────

    def _new_tab(self, path=None, data=None):
        self._tab_counter += 1
        tab_id = f"tab_{self._tab_counter}"
        self.tabs[tab_id] = {"path": path or "", "data": data}
        return tab_id

    def switch_tab(self, tab_id):
        if tab_id == self.current_tab:
            return
        if self.current_tab and self.current_tab in self.tabs:
            self.tabs[self.current_tab]["data"] = self._collect()
        self.current_tab = tab_id
        data = self.tabs[tab_id]["data"]
        if data:
            self._restore(data)
        else:
            self._clear_ui()
        self.app._rebuild_tab_bar()
        self.app._set_ui_enabled(True)

    def close_tab(self, tab_id):
        was_current = (tab_id == self.current_tab)
        del self.tabs[tab_id]
        self._save_cache()
        if not self.tabs:
            self.current_tab = None
            self._clear_ui()
            self.app._rebuild_tab_bar()
            # 删除这行 - 不再禁用编辑器
            # self.app._set_ui_enabled(False)
            return
        if was_current:
            next_id = next(iter(self.tabs))
            self.current_tab = None
            self.switch_tab(next_id)
        else:
            self.app._rebuild_tab_bar()

    def _clear_ui(self):
        app = self.app
        for win in list(app.note_mgr.notes.values()):
            win._stop_ws()
            win.toplevel.destroy()
        app.note_mgr.notes.clear()
        app.note_list.tree_data.clear()
        app.note_list.refresh()
        for var in app.prompt_lib.check_vars.values():
            var.set(False)
        app.prompt_lib._enabled.set(True)  # 重置为默认启用
        app.prompt_lib._refresh_list()
        app.code_importer.snippet_lib.data.clear()
        app.code_importer.snippet_lib.check_vars.clear()
        app.code_importer.snippet_lib._refresh_list()
        app.code_importer.entries.clear()
        app.code_importer.set_root_dir("")
        app.editor.delete("1.0", "end")
        app._paste_enter.set(False)
        app.set_editor_enabled(True)
        app.anchor.set_state(False, 100, 100)

    # ── 原有接口（兼容菜单调用）────────────────────────────────

    def new_session(self):
        tab_id = self._new_tab()
        self.switch_tab(tab_id)
        self.app._set_ui_enabled(True)

    def _save_cache(self):
        """将当前所有 tab 的路径写入缓存。"""
        paths = [
            tab["path"] for tab in self.tabs.values() if tab.get("path")
        ]
        os.makedirs(SESSION_DIR, exist_ok=True)
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({"paths": paths}, f, ensure_ascii=False)

    def _load_cache(self):
        """读取缓存中的路径列表。"""
        if not os.path.exists(_CACHE_FILE):
            return []
        try:
            with open(_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f).get("paths", [])
        except Exception:
            return []

    def _auto_restore(self):
        paths = [p for p in self._load_cache() if os.path.exists(p)]
        if not paths:
            return
        names = "\n".join(os.path.basename(p) for p in paths)
        if not messagebox.askyesno("恢复会话", f"是否载入上次的会话？\n\n{names}"):
            # 用户选择不恢复，确保编辑器可用
            self.app.after(100, lambda: self.app.editor.focus_set())
            return
        for path in paths:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                tab_id = self._new_tab(path=path, data=data)
                self.switch_tab(tab_id)
            except Exception as e:
                messagebox.showerror("载入失败", f"{path}\n{e}")

    # 替换 load_session（支持多选）
    def load_session(self):
        paths = filedialog.askopenfilenames(
            title="载入会话", initialdir=SESSION_DIR,
            filetypes=[("JSON 文件", "*.json")],
        )
        if not paths:
            return
        for path in paths:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception as e:
                messagebox.showerror("载入失败", str(e))
                continue
            tab_id = self._new_tab(path=path, data=data)
            self.switch_tab(tab_id)
        self._save_cache()

    def save_session(self):
        if not self.current_tab:
            return
        path = self.tabs[self.current_tab]["path"]
        if path:
            data = self._collect()
            self.tabs[self.current_tab]["data"] = data
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        else:
            self.save_session_as()

    def save_session_as(self):
        path = filedialog.asksaveasfilename(
            title="保存会话", initialdir=SESSION_DIR,
            defaultextension=".json",
            filetypes=[("JSON 文件", "*.json")],
        )
        if not path:
            return
        self.tabs[self.current_tab]["path"] = path
        data = self._collect()
        self.tabs[self.current_tab]["data"] = data
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        self._save_cache()  # ← 新增
        self.app._rebuild_tab_bar()

    # 替换 save_all_sessions
    def save_all_sessions(self):
        if self.current_tab and self.current_tab in self.tabs:
            self.tabs[self.current_tab]["data"] = self._collect()

        for tab_id, tab in self.tabs.items():
            path = tab.get("path", "")
            data = tab["data"] or {}
            if not path:
                path = filedialog.asksaveasfilename(
                    title=f"保存未命名会话（{tab_id}）",
                    initialdir=SESSION_DIR,
                    defaultextension=".json",
                    filetypes=[("JSON 文件", "*.json")],
                )
                if not path:
                    continue
                tab["path"] = path
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except Exception as e:
                messagebox.showerror("保存失败", f"{path}\n{e}")

        self._save_cache()  # ← 新增
        self.app._rebuild_tab_bar()

    # ── collect / restore（原逻辑不变）────────────────────────

    def _collect(self):
        app = self.app

        prompt_checked = {
            iid: var.get()
            for iid, var in app.prompt_lib.check_vars.items()
        }

        notes_data = {
            nid: {"title": win.title_var.get(), "content": win.get_content()}
            for nid, win in app.note_mgr.notes.items()
        }

        # 深拷贝 note_tree，叶节点 key/value 均使用内存 note_id（与 notes_data 对应）
        import copy
        note_tree = copy.deepcopy(app.note_list.tree_data)

        importer = app.code_importer
        snippets = {
            label: {
                "content": importer.snippet_lib.data.get(label, ""),
                "checked": importer.snippet_lib.check_vars.get(label, tk.BooleanVar()).get(),
            }
            for label in importer.snippet_lib.data
        }
        file_entries = {
            iid: {
                "path": e["path"],
                "start": e["start"],
                "end": e["end"],
                "checked": e["check_var"].get(),
            }
            for iid, e in importer.entries.items()
        }

        editor = app.editor
        parts = []
        chip_disabled = []
        for key, value, index in editor.dump("1.0", "end-1c", text=True, window=True):
            if key == "text":
                parts.append(value)
            elif key == "window":
                widget = editor.nametowidget(value)
                note_id = getattr(widget, "_note_chip_id", None)
                if note_id:
                    parts.append(f"{{{{{note_id}}}}}")
                    if not getattr(widget, "_enabled", True):
                        chip_disabled.append(note_id)
        editor_text = "".join(parts)

        ws_states = {
            win.title_var.get(): win._ws_url
            for win in app.note_mgr.notes.values()
            if win._ws_connected and win._ws_url
        }

        return {
            "prompt_checked": prompt_checked,
            "prompt_lib_enabled": app.prompt_lib._enabled.get(),  # 指令库整体开关
            "notes": notes_data,
            "note_tree": note_tree,
            "snippets": snippets,
            "file_entries": file_entries,
            "root_dir": importer._root_dir,
            "editor_text": editor_text,
            "ws_states": ws_states,
            "editor_enabled": app.get_editor_enabled(),
            "chip_disabled": chip_disabled,
            "paste_enter": app._paste_enter.get(),
            "anchor": {
                "visible": app.anchor.visible,
                "x": app.anchor.win.winfo_x(),
                "y": app.anchor.win.winfo_y(),
            },
        }

    def _restore(self, data):
        id_map = self._restore_notes(data)
        self._restore_prompt(data)
        self._restore_importer(data)
        self._restore_editor(data, id_map)
        self._restore_ws(data, id_map)
        self._restore_anchor(data)
        self.app._paste_enter.set(data.get("paste_enter", False))
        self.app.set_editor_enabled(data.get("editor_enabled", True))

    def _restore_prompt(self, data):
        app = self.app
        app.prompt_lib.check_vars.clear()
        for iid, checked in data.get("prompt_checked", {}).items():
            var = app.prompt_lib.check_vars.setdefault(iid, tk.BooleanVar())
            var.set(checked)
        app.prompt_lib._enabled.set(data.get("prompt_lib_enabled", True))  # 默认启用
        app.prompt_lib._refresh_list()

    def _restore_notes(self, data):
        app = self.app
        for win in list(app.note_mgr.notes.values()):
            win._stop_ws()
            win.toplevel.destroy()
        app.note_mgr.notes.clear()
        app.note_list.tree_data.clear()

        # 暂时断开 list_panel，防止 _make_note_window 触发 refresh() → _sync_notes 污染树结构
        saved_panel = app.note_mgr.list_panel
        app.note_mgr.list_panel = None

        id_map = {}
        for file_nid, item in data.get("notes", {}).items():
            app.note_mgr._counter += 1
            mem_nid = f"note_{app.note_mgr._counter}"
            win = app.note_mgr._make_note_window(mem_nid)
            win.title_var.set(item.get("title", mem_nid))
            win.text.insert("1.0", item.get("content", ""))
            app.note_mgr.notes[mem_nid] = win
            id_map[file_nid] = mem_nid

        app.note_mgr.list_panel = saved_panel

        note_tree = data.get("note_tree", {})
        if note_tree:
            def remap_tree(node_dict):
                result = {}
                for k, v in node_dict.items():
                    if _is_folder(v):
                        result[k] = {"children": remap_tree(v["children"])}
                    else:
                        new_id = id_map.get(v, v)
                        result[new_id] = new_id
                return result

            app.note_list.tree_data.update(remap_tree(note_tree))
            app.note_list._root_dict = app.note_list.tree_data
        app.note_list.refresh()
        return id_map

    def _restore_importer(self, data):
        importer = self.app.code_importer
        importer.snippet_lib.data.clear()
        importer.snippet_lib.check_vars.clear()
        for label, info in data.get("snippets", {}).items():
            importer.snippet_lib.data[label] = info.get("content", "")
            importer.snippet_lib.check_vars[label] = tk.BooleanVar(value=info.get("checked", False))
        importer.snippet_lib._refresh_list()

        importer.entries.clear()
        for iid, info in data.get("file_entries", {}).items():
            path = info.get("path", "")
            if path and not os.path.exists(path):
                continue
            importer.entries[iid] = {
                "path": path,
                "start": info.get("start", ""),
                "end": info.get("end", ""),
                "check_var": tk.BooleanVar(value=info.get("checked", False)),
            }
        importer.set_root_dir(data.get("root_dir", ""))

    def _restore_editor(self, data, id_map):
        app = self.app
        app.editor.delete("1.0", "end")
        raw = data.get("editor_text", "")
        chip_disabled = set(data.get("chip_disabled", []))
        pattern = re.compile(r"\{\{([^}]+)\}\}")
        last = 0
        for m in pattern.finditer(raw):
            if m.start() > last:
                app.editor.insert("end", raw[last:m.start()])
            file_note_id = m.group(1)
            note_id = id_map.get(file_note_id, file_note_id)
            win = app.note_mgr.notes.get(note_id)
            if win:
                chip = NoteChip(app.editor, note_id, win.title_var.get(), app.font_size.get())
                chip.insert_at("end")
                if file_note_id in chip_disabled:
                    chip._enabled = False
                    chip.label._enabled = False
                    chip.label.config(bg="#4caf50")
                    chip._menu.entryconfig(1, label="启用（合并时替换内容）")
            else:
                app.editor.insert("end", raw[m.start():m.end()])
            last = m.end()
        if last < len(raw):
            app.editor.insert("end", raw[last:])

    def _restore_ws(self, data, id_map):
        ws_states = data.get("ws_states", {})
        if not ws_states:
            return
        title_to_win = {win.title_var.get(): win for win in self.app.note_mgr.notes.values()}
        for title, ws_url in ws_states.items():
            win = title_to_win.get(title)
            if win and not win._ws_connected and ws_url:
                win._ws_connected = True
                win._ws_url = ws_url
                win._ws_btn.config(text="监听中")
                win._ws_thread = threading.Thread(
                    target=win._run_ws, args=(ws_url,), daemon=True
                )
                win._ws_thread.start()

    def _restore_anchor(self, data):
        DEFAULT_X, DEFAULT_Y = 100, 100
        app = self.app
        app.anchor.set_state(False, DEFAULT_X, DEFAULT_Y)
        anchor_state = data.get("anchor")
        if not anchor_state:
            return
        ax = anchor_state.get("x", DEFAULT_X)
        ay = anchor_state.get("y", DEFAULT_Y)
        vx = app.anchor.win.winfo_vrootx()
        vy = app.anchor.win.winfo_vrooty()
        vw = app.anchor.win.winfo_vrootwidth()
        vh = app.anchor.win.winfo_vrootheight()
        if not (vx <= ax < vx + vw and vy <= ay < vy + vh):
            ax, ay = DEFAULT_X, DEFAULT_Y
        app.anchor.set_state(anchor_state.get("visible", False), ax, ay)

