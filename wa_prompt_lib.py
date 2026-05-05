# wa_prompt_lib.py
import os
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from wa_config import PROMPT_LIB_FILE, DATA_DIR, DEFAULT_FONT_SIZE, PREVIEW_LEN
from wa_utils import (build_bar, tree_collect_open_state,
                      tree_refresh_padding, _is_folder)  # build_bar: 前 max_visible 个渲染为按钮，其余收入 … 下拉菜单
from wa_tree_mixin import TreeDragMixin, TreeNodeMixin


class PromptLibrary(ttk.Frame, TreeNodeMixin, TreeDragMixin):
    def __init__(self, parent, font_var):
        super().__init__(parent)
        self.font_var = font_var
        self.data = {}
        self.check_vars = {}
        self._current_path = None
        self._root_dict = self.data
        self._load()
        self._build_ui()

    def _do_refresh(self):
        self._refresh_list()

    def _load(self):
        if os.path.exists(PROMPT_LIB_FILE):
            with open(PROMPT_LIB_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if raw and isinstance(next(iter(raw.values())), list):
                flat = {}
                for items in raw.values():
                    for item in items:
                        flat[item["label"]] = item.get("content", "")
                self.data = flat
            else:
                self.data = raw
            self._root_dict = self.data
            self._current_path = PROMPT_LIB_FILE

    def _save(self):
        if self._current_path:
            with open(self._current_path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            self._status_var.set(f"已保存：{self._current_path}")
        else:
            self._save_as()

    def _save_as(self):
        path = filedialog.asksaveasfilename(
            title="另存为", initialdir=DATA_DIR,
            initialfile="prompt_library.json",
            defaultextension=".json",
            filetypes=[("JSON 文件", "*.json")],
        )
        if not path:
            return
        self._current_path = path
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        self._status_var.set(f"已保存：{path}")

    def _load_dialog(self):
        path = filedialog.askopenfilename(
            title="载入指令库", initialdir=DATA_DIR,
            filetypes=[("JSON 文件", "*.json")],
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if raw and isinstance(next(iter(raw.values())), list):
                flat = {}
                for items in raw.values():
                    for item in items:
                        flat[item["label"]] = item.get("content", "")
                self.data = flat
            else:
                self.data = raw
            self._root_dict = self.data
            self.check_vars.clear()
            self._current_path = path
            self._status_var.set(f"已载入：{path}")
            self._refresh_list()
        except Exception as e:
            messagebox.showerror("载入失败", str(e))

    def _build_ui(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 2))
        ttk.Label(bar, text="【指令库】", font=("", 10, "bold")).pack(side="left")

        # 整体启用开关
        self._enabled = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="启用", variable=self._enabled).pack(side="left", padx=4)

        self._add_menu = tk.Menu(self, tearoff=0)
        self._add_menu.add_command(label="新建文件夹", command=self._add_folder)
        self._add_menu.add_command(label="新建条目", command=self._add_item)

        add_btn = ttk.Button(bar, text="+ 新增", width=7, command=self._popup_add_menu)
        add_btn.pack(side="left", padx=1)
        self._add_btn = add_btn

        build_bar(bar, [
            ("删除", self._del_selected),
            ("保存", self._save),
            ("另存为", self._save_as),
            ("载入", self._load_dialog),
            ("复制条目", self._duplicate_item),
            ("全部折叠", self._collapse_all),
            ("全部展开", self._expand_all),
        ])

        self._status_var = tk.StringVar(value=f"存储路径：{os.path.abspath(DATA_DIR)}")
        ttk.Label(self, textvariable=self._status_var, foreground="gray",
                  font=("", 8)).pack(anchor="w", padx=2)

        tree_frame = ttk.Frame(self)
        tree_frame.pack(fill="both", expand=True)

        cols = ("check", "title", "preview")
        self.tree = ttk.Treeview(tree_frame, columns=cols,
                                 show="tree headings",
                                 selectmode="browse", height=8)
        self.tree.heading("#0", text="", anchor="w")
        self.tree.heading("check", text="✓", anchor="center")
        self.tree.heading("title", text="标题", anchor="w")
        self.tree.heading("preview", text="内容预览", anchor="w")
        self.tree.column("#0", width=80, stretch=False, minwidth=80)
        self.tree.column("check", width=30, stretch=False, anchor="center")
        self.tree.column("title", width=110, stretch=False)
        self.tree.column("preview", width=150, stretch=True)

        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)

        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Button-3>", self._on_right_click)

        self._ctx_menu = tk.Menu(self, tearoff=0)
        self._refresh_list()
        self._bind_drag()

    def _collapse_all(self):
        for iid in self.tree.get_children():
            self._set_open_recursive(iid, False)

    def _expand_all(self):
        for iid in self.tree.get_children():
            self._set_open_recursive(iid, True)

    def _set_open_recursive(self, iid, state: bool):
        if self.tree.get_children(iid):
            self.tree.item(iid, open=state)
            for child in self.tree.get_children(iid):
                self._set_open_recursive(child, state)

    def _on_right_click(self, event):
            iid = self.tree.identify_row(event.y)
            menu = self._ctx_menu
            menu.delete(0, "end")
            if not iid:
                menu.add_command(label="新建文件夹", command=self._add_folder)
                menu.add_command(label="新建条目", command=self._add_item)
                menu.add_separator()
                menu.add_command(label="全部折叠", command=self._collapse_all)
                menu.add_command(label="全部展开", command=self._expand_all)
                menu.post(event.x_root, event.y_root)
                return
            self.tree.selection_set(iid)
            if _is_folder(self._get_val(iid)):
                menu.add_command(label="删除", command=self._del_selected)
                menu.add_command(label="挪到上一级", command=lambda: self._move_to_parent(iid))
                menu.add_command(label="修改名称", command=lambda: self._rename_folder(iid))
            else:
                menu.add_command(label="删除", command=self._del_selected)
                menu.add_command(label="复制条目", command=self._duplicate_item)
                menu.add_command(label="修改标题", command=lambda: self._edit_label(iid))
                menu.add_command(label="修改内容", command=lambda: self._edit_content(iid))
            menu.add_separator()
            menu.add_command(label="新建文件夹", command=self._add_folder)
            menu.add_command(label="新建条目", command=self._add_item)
            menu.add_separator()
            menu.add_command(label="全部折叠", command=self._collapse_all)
            menu.add_command(label="全部展开", command=self._expand_all)
            menu.post(event.x_root, event.y_root)

    def _duplicate_item(self):
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        val = self._get_val(iid)
        if _is_folder(val):
            return
        parent_dict, old_key = self._resolve(iid)
        new_key = old_key + "_copy"
        i = 2
        while new_key in parent_dict:
            new_key = f"{old_key}_copy{i}"
            i += 1
        new_dict = {}
        for k, v in parent_dict.items():
            new_dict[k] = v
            if k == old_key:
                new_dict[new_key] = val
        parent_dict.clear()
        parent_dict.update(new_dict)
        self._refresh_list()

    def _popup_add_menu(self):
        b = self._add_btn
        self._add_menu.post(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def _refresh_list(self):
        open_state = tree_collect_open_state(self.tree)
        for row in self.tree.get_children():
            self.tree.delete(row)
        self._insert_nodes("", self.data, open_state)
        tree_refresh_padding(self.tree, 3)

    def _do_drag_move(self, src_iid, dst_iid, mode="into"):
        from wa_utils import tree_ordered_insert

        src_parent, src_key = self._resolve(src_iid)
        src_val = src_parent.pop(src_key)
        old_keys = [k for k in self.check_vars if k == src_iid or k.startswith(src_iid + "/")]
        saved = {k: self.check_vars.pop(k) for k in old_keys}

        if mode == "into" and _is_folder(self._get_val(dst_iid)):
            dst_dict = self._get_val(dst_iid)["children"]
            new_prefix = dst_iid
            before = None
        else:
            dst_parent, dst_key = self._resolve(dst_iid)
            dst_dict = dst_parent
            new_prefix = self.tree.parent(dst_iid)
            if mode == "before":
                before = dst_key
            else:
                keys = list(dst_dict.keys())
                idx = keys.index(dst_key)
                before = keys[idx + 1] if idx + 1 < len(keys) else None

        final_key = tree_ordered_insert(dst_dict, src_key, src_val, before)
        new_base = (new_prefix + "/" if new_prefix else "") + final_key
        for old_k, var in saved.items():
            self.check_vars[new_base + old_k[len(src_iid):]] = var
        self._refresh_list()

    def _insert_nodes(self, parent_iid, node_dict, open_state=None):
        items = sorted(node_dict.items(), key=lambda kv: (0 if _is_folder(kv[1]) else 1))
        for label, val in items:
            iid = (parent_iid + "/" if parent_iid else "") + label
            if _is_folder(val):
                children = val.get("children", {})
                leaves = list(self._iter_leaves(children, iid))
                checked_count = sum(
                    1 for liid, _ in leaves
                    if self.check_vars.get(liid, tk.BooleanVar()).get()
                )
                if not leaves or checked_count == 0:
                    check_mark = "☐"
                elif checked_count == len(leaves):
                    check_mark = "☑"
                else:
                    check_mark = "▪"
                is_open = open_state.get(iid, False) if open_state is not None else False
                self.tree.insert(parent_iid, "end", iid=iid,
                                 text="📁", values=(check_mark, label, ""), open=is_open)
                self._insert_nodes(iid, children, open_state)
            else:
                var = self.check_vars.setdefault(iid, tk.BooleanVar())
                check_mark = "☑" if var.get() else "☐"
                preview = str(val)[:PREVIEW_LEN].replace("\n", " ")
                if len(str(val)) > PREVIEW_LEN:
                    preview += "…"
                self.tree.insert(parent_iid, "end", iid=iid,
                                 text="📄", values=(check_mark, label, preview))

    def _iter_leaves(self, node_dict, prefix):
        for k, v in node_dict.items():
            child_iid = (prefix + "/" if prefix else "") + k
            if _is_folder(v):
                yield from self._iter_leaves(v.get("children", {}), child_iid)
            else:
                yield child_iid, v

    def _set_folder_checked(self, folder_iid, state: bool):
        val = self._get_val(folder_iid)
        if not _is_folder(val):
            return
        for leaf_iid, _ in self._iter_leaves(val.get("children", {}), folder_iid):
            self.check_vars.setdefault(leaf_iid, tk.BooleanVar()).set(state)

    def _on_click(self, event):
        region = self.tree.identify_region(event.x, event.y)
        col = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if not row:
            self.tree.selection_remove(self.tree.selection())
            return
        if region == "cell" and col == "#1":
            val = self._get_val(row)
            if _is_folder(val):
                leaves = list(self._iter_leaves(val.get("children", {}), row))
                all_checked = bool(leaves) and all(
                    self.check_vars.get(iid, tk.BooleanVar()).get()
                    for iid, _ in leaves
                )
                self._set_folder_checked(row, not all_checked)
            else:
                var = self.check_vars.setdefault(row, tk.BooleanVar())
                var.set(not var.get())
            self._refresh_list()

    def _add_item(self):
        target = self._get_target_dict()
        label = simpledialog.askstring("新增条目", "标题：", parent=self)
        if not label or label in target:
            return
        content = self._text_dialog("内容：")
        if content is None:
            return
        target[label] = content
        self._refresh_list()

    def _del_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        parent_dict, key = self._resolve(iid)
        del parent_dict[key]
        for k in [k for k in self.check_vars if k == iid or k.startswith(iid + "/")]:
            del self.check_vars[k]
        self._refresh_list()

    def _on_double_click(self, event):
        col = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if not row:
            return
        val = self._get_val(row)
        if _is_folder(val):
            return
        if col in ("#0", "#2"):
            self._edit_label(row)
        elif col == "#3":
            self._edit_content(row)

    def _edit_label(self, iid):
        parent_dict, old_key = self._resolve(iid)
        new_key = simpledialog.askstring("编辑标题", "标题：", initialvalue=old_key, parent=self)
        if not new_key or new_key == old_key or new_key in parent_dict:
            return
        parent_dict[new_key] = parent_dict.pop(old_key)
        parent_iid = self.tree.parent(iid)
        new_full = (parent_iid + "/" if parent_iid else "") + new_key
        if iid in self.check_vars:
            self.check_vars[new_full] = self.check_vars.pop(iid)
        self._refresh_list()

    def _edit_content(self, iid):
        parent_dict, key = self._resolve(iid)
        new_content = self._text_dialog("编辑内容：", parent_dict.get(key, ""))
        if new_content is None:
            return
        parent_dict[key] = new_content
        self._refresh_list()

    def _text_dialog(self, prompt, initial=""):
        dlg = tk.Toplevel(self)
        dlg.title(prompt)
        dlg.attributes("-topmost", True)
        dlg.grab_set()
        txt = tk.Text(dlg, width=60, height=8, font=("", DEFAULT_FONT_SIZE))
        txt.pack(padx=8, pady=8)
        txt.insert("1.0", initial)
        result = [None]

        def ok():
            result[0] = txt.get("1.0", "end-1c")
            dlg.destroy()

        ttk.Button(dlg, text="确定", command=ok).pack(pady=4)
        dlg.wait_window()
        return result[0]

    def get_selected_contents(self):
        if not self._enabled.get():
            return []
        results = []
        self._collect_selected(self.data, "", results)
        return results

    def _collect_selected(self, node_dict, prefix, results):
        for label, val in node_dict.items():
            iid = (prefix + "/" if prefix else "") + label
            if _is_folder(val):
                self._collect_selected(val.get("children", {}), iid, results)
            else:
                var = self.check_vars.get(iid)
                if var and var.get():
                    results.append(" - " + str(val))

    def refresh_fonts(self):
        pass
