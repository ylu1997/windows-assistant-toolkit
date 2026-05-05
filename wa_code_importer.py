# wa_code_importer.py
import os
import ast
import tkinter as tk
from tkinter import ttk, filedialog, simpledialog

from wa_config import DEFAULT_FONT_SIZE, EXT_LANG
from wa_utils import build_bar  # build_bar: 前 max_visible 个渲染为按钮，其余收入 … 下拉菜单
from wa_code_parser import PARSER_REGISTRY

import subprocess
import sys

# ── SnippetLibrary（不变）────────────────────────────────────

class SnippetLibrary(ttk.Frame):
    def __init__(self, parent, save_dir=None, on_save_to_file=None, root_dir_getter=None):
        super().__init__(parent)
        self.data = {}
        self.check_vars = {}
        self.save_dir = save_dir
        self.on_save_to_file = on_save_to_file
        self.root_dir_getter = root_dir_getter
        self._open_dlgs = {}  # label -> Toplevel
        self._build_ui()

    def _build_ui(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 2))
        ttk.Label(bar, text="【临时代码】", font=("", 10, "bold")).pack(side="left")
        build_bar(bar, [
            ("+ 新增", self._add_item),
            ("删除", self._del_selected),
            ("保存到文件", self._save_selected_to_file),
        ])

        cols = ("check", "fname", "range")
        self.tree = ttk.Treeview(self, columns=cols, show="tree headings",
                                 selectmode="browse", height=4)
        self.tree.heading("#0", text="", anchor="w")
        self.tree.heading("check", text="✓", anchor="center")
        self.tree.heading("fname", text="文件", anchor="w")
        self.tree.heading("range", text="行范围", anchor="w")
        self.tree.column("#0", width=0, stretch=False)   # 隐藏原生树列，缩进由父子关系体现
        self.tree.column("check", width=30, stretch=False, anchor="center")
        self.tree.column("fname", width=160, stretch=True)
        self.tree.column("range", width=80, stretch=False)


        scroll = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Button-3>", self._on_right_click)

    def _on_right_click(self, event):
        row = self.tree.identify_row(event.y)
        if not row or row not in self.data:
            return
        self.tree.selection_set(row)
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="编辑", command=lambda: self._edit_content(row))
        menu.add_command(label="删除", command=lambda: self._del_item(row))
        menu.add_command(label="保存到文件", command=self._save_selected_to_file)
        menu.post(event.x_root, event.y_root)

    def _del_item(self, label):
        self.data.pop(label, None)
        self.check_vars.pop(label, None)
        self._refresh_list()

    def _save_selected_to_file(self):
        sel = self.tree.selection()
        if not sel:
            return
        label = sel[0]
        if label not in self.data:
            return

        save_dir = self.save_dir
        if not save_dir or not os.path.isdir(save_dir):
            initial = (self.root_dir_getter() if self.root_dir_getter else None) or "/"
            save_dir = filedialog.askdirectory(title="选择保存文件夹", initialdir=initial)
            if not save_dir:
                return
            self.save_dir = save_dir

        safe_name = "".join(c if c.isalnum() or c in "-_." else "_" for c in label)
        save_path = os.path.join(save_dir, safe_name)

        try:
            with open(save_path, "w", encoding="utf-8") as f:
                f.write(self.data[label])
        except Exception as ex:
            tk.messagebox.showerror("保存失败", str(ex))
            return

        if self.on_save_to_file:
            self.on_save_to_file(save_path)

    def _refresh_list(self):
        for row in self.tree.get_children():
            self.tree.delete(row)
        for label in self.data:
            var = self.check_vars.setdefault(label, tk.BooleanVar())
            check_mark = "☑" if var.get() else "☐"
            self.tree.insert("", "end", iid=label, values=(check_mark, label))

    def _on_click(self, event):
        region = self.tree.identify_region(event.x, event.y)
        col = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if region == "cell" and col == "#1" and row:
            var = self.check_vars.setdefault(row, tk.BooleanVar())
            var.set(not var.get())
            self._refresh_list()

    def _on_double_click(self, event):
        col = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if not row or col == "#1":
            return
        self._edit_content(row)

    def _edit_content(self, label):
        # 已有弹窗则置顶
        if label in self._open_dlgs and self._open_dlgs[label].winfo_exists():
            self._open_dlgs[label].lift()
            self._open_dlgs[label].focus_force()
            return

        dlg = tk.Toplevel(self)
        dlg.title(label)
        dlg.attributes("-topmost", True)
        dlg.focus_force()
        self._open_dlgs[label] = dlg

        top = ttk.Frame(dlg)
        top.pack(fill="x", padx=8, pady=(8, 0))

        name_var = tk.StringVar(value=label)
        name_entry = ttk.Entry(top, textvariable=name_var, state="readonly", width=40)
        name_entry.pack(side="left", fill="x", expand=True)

        def rename():
            name_entry.config(state="normal")
            name_entry.focus_set()
            name_entry.select_range(0, "end")

        ttk.Button(top, text="重命名", command=rename).pack(side="left", padx=(4, 0))

        txt = tk.Text(dlg, width=60, height=20, font=("", DEFAULT_FONT_SIZE))
        txt.pack(padx=8, pady=8, fill="both", expand=True)
        txt.insert("1.0", self.data.get(label, ""))

        def on_close():
            new_label = name_var.get().strip() or label
            content = txt.get("1.0", "end-1c")
            if new_label != label:
                self.data = {(new_label if k == label else k): v for k, v in self.data.items()}
                old_var = self.check_vars.pop(label, tk.BooleanVar())
                self.check_vars[new_label] = old_var
                self.data[new_label] = content
                self._open_dlgs.pop(label, None)
            else:
                self.data[label] = content
                self._open_dlgs.pop(label, None)
            self._refresh_list()
            dlg.destroy()

        dlg.protocol("WM_DELETE_WINDOW", on_close)
        dlg.wait_window()

    def _add_item(self):
        label = simpledialog.askstring("新增", "文件名（含扩展名，如 foo.py）：", parent=self)
        if not label or label in self.data:
            return
        self.data[label] = ""
        self.check_vars[label] = tk.BooleanVar()
        self._refresh_list()
        self.after(50, lambda: self._edit_content(label))

    def _del_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        label = sel[0]
        self.data.pop(label, None)
        self.check_vars.pop(label, None)
        self._refresh_list()

    def get_selected_blocks(self):
        blocks = []
        for label, var in self.check_vars.items():
            if var.get() and label in self.data:
                content = self.data[label]
                blocks.append(f"======== {label} ========\n```\n{content}\n```")
        return "\n".join(blocks)


# ── CodeImporter ─────────────────────────────────────────────

class CodeImporter(ttk.Frame):
    def __init__(self, parent, font_var):
        super().__init__(parent)
        self.font_var = font_var
        self.entries = {}
        self._counter = 0
        self._root_dir = ""
        self._build_ui()

    def _build_ui(self):
        self.snippet_lib = SnippetLibrary(
            self,
            on_save_to_file=self._add_entry,
            root_dir_getter=lambda: self._root_dir  # 传入根目录获取回调
        )

        self.snippet_lib.pack(fill="both", expand=False)

        ttk.Separator(self, orient="horizontal").pack(fill="x", pady=4)

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 4))
        ttk.Label(bar, text="【文件导入】", font=("", 9, "bold")).pack(side="left")
        build_bar(bar, [
            ("根目录", self._set_root_dir),
            ("+ 文件", self._add_file_dialog),
            ("删除", self._del_selected),
            ("清空", self._clear),
            ("全选", self._check_all),
            ("取消全选", self._uncheck_all),
            ("排序", [
                ("按名称升序", lambda: self._sort_entries(reverse=False)),
                ("按名称降序", lambda: self._sort_entries(reverse=True)),
                ("勾选置顶", self._sort_checked_top),
            ]),
            ("---", None),
            ("所有文件函数折叠", self._fold_all_files_funcs),
            ("所有文件函数展开", self._unfold_all_files_funcs),
        ])
        # 文件夹折叠/展开按钮
        ttk.Button(bar, text="－", width=2,
                   command=self._collapse_all_folders).pack(side="right", padx=(2, 0))
        ttk.Button(bar, text="＋", width=2,
                   command=self._expand_all_folders).pack(side="right", padx=(2, 0))


        root_bar = ttk.Frame(self)
        root_bar.pack(fill="x", pady=(0, 2))
        ttk.Label(root_bar, text="根目录：").pack(side="left")
        self._root_dir_label = ttk.Label(root_bar, text="无", foreground="gray")
        self._root_dir_label.pack(side="left")

        # 替换：cols 定义 + heading + column 设置
        cols = ("fname", "check")
        self.tree = ttk.Treeview(self, columns=cols, show="tree headings",
                                 selectmode="browse", height=4)
        self.tree.heading("#0", text="", anchor="w")
        self.tree.heading("fname", text="文件", anchor="w")
        self.tree.heading("check", text="✓", anchor="center", command=self._toggle_all)
        self.tree.column("#0", width=60, stretch=False, minwidth=40)
        self.tree.column("fname", width=200, stretch=True)
        self.tree.column("check", width=30, stretch=False, anchor="center")

        file_scroll = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=file_scroll.set)
        file_scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)

        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<ButtonPress-1>", self._drag_start)
        self.tree.bind("<B1-Motion>", self._drag_motion)
        self.tree.bind("<ButtonRelease-1>", self._drag_release)
        self._drag_src = None

    def _collapse_all_folders(self):
        for iid in self.tree.get_children():
            if iid.startswith("__folder__"):
                self.tree.item(iid, open=False)
                for child in self.tree.get_children(iid):
                    if child.startswith("__folder__"):
                        self.tree.item(child, open=False)

    def _expand_all_folders(self):
        for iid in self.tree.get_children():
            if iid.startswith("__folder__"):
                self.tree.item(iid, open=True)
                for child in self.tree.get_children(iid):
                    if child.startswith("__folder__"):
                        self.tree.item(child, open=True)

    def _drag_start(self, event):
        row = self.tree.identify_row(event.y)
        col = self.tree.identify_column(event.x)
        self._drag_src = row if (row and row in self.entries and col != "#2") else None
        self._drag_moved = False
        self._click_col = col
        self._click_row = row

    def _drag_motion(self, event):
        if not self._drag_src:
            return
        target = self.tree.identify_row(event.y)
        if target and target != self._drag_src and target in self.entries:
            self._drag_moved = True
            self.tree.selection_set(target)

    def _drag_release(self, event):
        if self._click_col == "#2" and not self._drag_moved:
            if self._click_row in self.entries:
                e = self.entries[self._click_row]
                e["check_var"].set(not e["check_var"].get())
                self._refresh_list()
            elif self._click_row and self._click_row.startswith("__folder__"):
                self._toggle_folder(self._click_row)
        elif self._drag_src and self._drag_moved:
            target = self.tree.identify_row(event.y)
            if target and target != self._drag_src and target in self.entries:
                keys = list(self.entries.keys())
                si, ti = keys.index(self._drag_src), keys.index(target)
                keys[si], keys[ti] = keys[ti], keys[si]
                self.entries = {k: self.entries[k] for k in keys}
                self._refresh_list()
        self._drag_src = None
        self._drag_moved = False

    def _refresh_list(self):
        # 保存当前展开状态
        open_state = {}
        for iid in self.tree.get_children(""):
            if iid.startswith("__folder__"):
                open_state[iid] = self.tree.item(iid, "open")
                for child in self.tree.get_children(iid):
                    if child.startswith("__folder__"):
                        open_state[child] = self.tree.item(child, "open")

        for row in self.tree.get_children():
            self.tree.delete(row)

        folder_iid_map = {}
        folder_children = {}
        for iid, e in self.entries.items():
            path = e["path"]
            if path and self._root_dir:
                try:
                    rel = os.path.relpath(path, self._root_dir)
                except ValueError:
                    rel = os.path.abspath(path)
            elif path:
                rel = os.path.abspath(path)
            else:
                rel = ""
            rel_folder = os.path.dirname(rel).replace("\\", "/").strip("/")
            if rel_folder:
                parts = rel_folder.split("/")
                for i in range(len(parts)):
                    ancestor = "/".join(parts[:i + 1])
                    folder_children.setdefault(ancestor, []).append(e["check_var"])

        def folder_check_mark(folder_path):
            cvars = folder_children.get(folder_path, [])
            if not cvars:
                return "☐"
            checked = sum(1 for v in cvars if v.get())
            if checked == len(cvars):
                return "☑"
            elif checked == 0:
                return "☐"
            else:
                return "•"

        def get_or_create_folder(rel_folder):
            if rel_folder in folder_iid_map:
                return folder_iid_map[rel_folder]
            parts = rel_folder.replace("\\", "/").split("/")
            current_path = ""
            parent_iid = ""
            for part in parts:
                current_path = (current_path + "/" + part).lstrip("/")
                if current_path not in folder_iid_map:
                    folder_iid = f"__folder__{current_path}"
                    # 恢复展开状态，默认 True
                    is_open = open_state.get(folder_iid, True)
                    folder_iid_map[current_path] = self.tree.insert(
                        parent_iid, "end",
                        iid=folder_iid,
                        text="📁",
                        values=(part, folder_check_mark(current_path)),
                        open=is_open,
                    )
                parent_iid = folder_iid_map[current_path]
            return folder_iid_map[rel_folder]

        for iid, e in self.entries.items():
            check_mark = "☑" if e["check_var"].get() else "☐"
            path = e["path"]
            if path and self._root_dir:
                try:
                    rel = os.path.relpath(path, self._root_dir)
                except ValueError:
                    rel = os.path.abspath(path)
            elif path:
                rel = os.path.abspath(path)
            else:
                rel = ""
            rel_folder = os.path.dirname(rel).replace("\\", "/").strip("/")
            fname = os.path.basename(rel) if rel else ""
            parent_iid = get_or_create_folder(rel_folder) if rel_folder else ""
            self.tree.insert(parent_iid, "end", iid=iid,
                             text="📄", values=(fname, check_mark))

    def _set_root_dir(self):
        initial = self._root_dir if self._root_dir and os.path.isdir(self._root_dir) else "/"
        d = filedialog.askdirectory(title="选择根目录", initialdir=initial)
        if d:
            self._root_dir = d
            self._root_dir_label.config(text=d, foreground="black")
            self._refresh_list()

    def set_root_dir(self, path):
        self._root_dir = path
        if path:
            self._root_dir_label.config(text=path, foreground="black")
        else:
            self._root_dir_label.config(text="无", foreground="gray")
        self._refresh_list()

    def _on_click(self, event):
        region = self.tree.identify_region(event.x, event.y)
        col = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if region != "cell" or col != "#2":
            return
        if row in self.entries:
            e = self.entries[row]
            e["check_var"].set(not e["check_var"].get())
            self._refresh_list()
        elif row and row.startswith("__folder__"):
            # 阻止默认展开/折叠行为
            self.tree.item(row, open=self.tree.item(row, "open"))
            self._toggle_folder(row)
        return "break"  # 阻止事件继续传播（防止展开）

    def _toggle_all(self):
        all_checked = all(e["check_var"].get() for e in self.entries.values())
        for e in self.entries.values():
            e["check_var"].set(not all_checked)
        self._refresh_list()

    def _toggle_folder(self, folder_iid):
        # 收集该文件夹下所有递归的 entry iid
        def collect(iid):
            for child in self.tree.get_children(iid):
                if child in self.entries:
                    yield child
                elif child.startswith("__folder__"):
                    yield from collect(child)

        children = list(collect(folder_iid))
        all_checked = all(self.entries[c]["check_var"].get() for c in children)
        for c in children:
            self.entries[c]["check_var"].set(not all_checked)
        self._refresh_list()

    def _on_double_click(self, event):
        col = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if not row or row not in self.entries or col == "#2":
            return
        self._edit_entry(row)

    def _on_right_click(self, event):
        row = self.tree.identify_row(event.y)
        if not row or row not in self.entries:
            return
        self.tree.selection_set(row)
        menu = tk.Menu(self, tearoff=0)
        e = self.entries[row]
        path = e["path"]
        ext = os.path.splitext(path)[1].lower()
        if path and os.path.exists(path) and ext in PARSER_REGISTRY:
            menu.add_command(label="折叠设置…", command=lambda: self._show_fold_dialog(row))
        menu.add_command(label="编辑条目…", command=lambda: self._edit_entry(row))
        if path and os.path.exists(path):
            menu.add_separator()
            menu.add_command(label="打开文件", command=lambda: self._open_file(path))
            menu.add_command(label="打开所在文件夹", command=lambda: self._open_folder(path))
        menu.add_separator()
        menu.add_command(label="取消选中", command=lambda: self._uncheck_row(row))
        sort_menu = tk.Menu(menu, tearoff=0)
        sort_menu.add_command(label="按名称升序", command=lambda: self._sort_entries(reverse=False))
        sort_menu.add_command(label="按名称降序", command=lambda: self._sort_entries(reverse=True))
        sort_menu.add_command(label="勾选置顶", command=self._sort_checked_top)
        menu.add_cascade(label="排序", menu=sort_menu)
        menu.post(event.x_root, event.y_root)
    def _open_file(self, path):
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    def _open_folder(self, path):
        folder = os.path.dirname(path)
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])

    def _uncheck_row(self, row):
        if row in self.entries:
            self.entries[row]["check_var"].set(False)
            self._refresh_list()

    def _show_fold_dialog(self, iid):
        e = self.entries[iid]
        ext = os.path.splitext(e["path"])[1].lower()
        info = PARSER_REGISTRY.get(ext)
        if not info:
            return
        try:
            with open(e["path"], "r", encoding="utf-8", errors="replace") as f:
                source = f.read()
        except Exception:
            return

        structure = info["parse"](source)
        if not structure:
            return

        e["_structure"] = structure
        collapsed_set = e.setdefault("fold_set", set())

        dlg = tk.Toplevel(self)
        dlg.title("折叠设置")
        dlg.attributes("-topmost", True)
        dlg.grab_set()

        btn_bar = ttk.Frame(dlg)
        btn_bar.pack(fill="x", padx=8, pady=(8, 0))

        check_vars = {}
        iid_map = {}

        tree = ttk.Treeview(dlg, columns=("fold", "foldable"), show="tree headings", height=16)
        tree.heading("#0", text="结构", anchor="w")
        tree.heading("fold", text="折叠", anchor="center")
        tree.heading("foldable", text="可折叠行", anchor="center")
        tree.column("fold", width=50, stretch=False, anchor="center")
        tree.column("foldable", width=70, stretch=False, anchor="center")
        tree.pack(fill="both", expand=True, padx=8, pady=8)

        filter_kind = info["fold_kind"]

        def fold_all():
            for item in structure:
                if item["kind"] == filter_kind:
                    check_vars[item["key"]].set(True)
                    for ti, k in iid_map.items():
                        if k == item["key"]:
                            tree.set(ti, "fold", "☑")

        def unfold_all():
            for item in structure:
                if item["kind"] == filter_kind:
                    check_vars[item["key"]].set(False)
                    for ti, k in iid_map.items():
                        if k == item["key"]:
                            tree.set(ti, "fold", "☐")

        ttk.Button(btn_bar, text=info["fold_label"], command=fold_all).pack(side="left", padx=2)
        ttk.Button(btn_bar, text=info["unfold_label"], command=unfold_all).pack(side="left", padx=2)

        for item in structure:
            var = tk.BooleanVar(value=item["key"] in collapsed_set)
            check_vars[item["key"]] = var
            p_tree_iid = ""
            for ti, k in iid_map.items():
                if k == item["parent"]:
                    p_tree_iid = ti
                    break
            mark = "☑" if var.get() else "☐"
            bs, be = item.get("body_start"), item.get("body_end")
            foldable = (be - bs) if (bs is not None and be is not None) else ""
            ti = tree.insert(p_tree_iid, "end", text=item["label"],
                             values=(mark, foldable))
            iid_map[ti] = item["key"]

        def on_click(event):
            col = tree.identify_column(event.x)
            row = tree.identify_row(event.y)
            if not row or col != "#1":
                return
            key = iid_map.get(row)
            if key is None:
                return
            var = check_vars[key]
            var.set(not var.get())
            tree.set(row, "fold", "☑" if var.get() else "☐")

        tree.bind("<Button-1>", on_click)
        for ti in iid_map:
            tree.item(ti, open=True)

        def ok():
            e["fold_set"] = {k for k, v in check_vars.items() if v.get()}
            dlg.destroy()

        ttk.Button(dlg, text="确定", command=ok).pack(pady=(0, 8))
        dlg.wait_window()

    def _edit_entry(self, iid):
        e = self.entries[iid]
        dlg = tk.Toplevel(self)
        dlg.title("编辑条目")
        dlg.attributes("-topmost", True)
        dlg.grab_set()
        path_var = tk.StringVar(value=e["path"])
        start_var = tk.StringVar(value=e["start"])
        end_var = tk.StringVar(value=e["end"])

        def browse():
            cur = path_var.get()
            initial = os.path.dirname(cur) if cur and os.path.exists(os.path.dirname(cur)) else (
                self._root_dir if self._root_dir and os.path.isdir(self._root_dir) else "/"
            )
            p = filedialog.askopenfilename(initialdir=initial)
            if p:
                path_var.set(p)

        ttk.Label(dlg, text="路径：").grid(row=0, column=0, padx=6, pady=4, sticky="w")
        path_entry = ttk.Entry(dlg, textvariable=path_var, width=40)
        path_entry.grid(row=0, column=1, columnspan=2, padx=6, pady=4)
        ttk.Button(dlg, text="浏览", command=browse).grid(row=0, column=3, padx=4)

        ttk.Label(dlg, text="起始行：").grid(row=1, column=0, padx=6, pady=4, sticky="w")
        ttk.Entry(dlg, textvariable=start_var, width=8).grid(row=1, column=1, sticky="w", padx=6)
        ttk.Label(dlg, text="结束行：").grid(row=1, column=2, padx=6, pady=4, sticky="w")
        ttk.Entry(dlg, textvariable=end_var, width=8).grid(row=1, column=3, sticky="w", padx=6)

        def ok():
            e["path"] = path_var.get().strip()
            e["start"] = start_var.get().strip()
            e["end"] = end_var.get().strip()
            dlg.destroy()
            self._refresh_list()

        ttk.Button(dlg, text="确定", command=ok).grid(row=2, column=0, columnspan=4, pady=8)
        dlg.wait_window()

    def _add_file_dialog(self):
        initial = self._root_dir if self._root_dir and os.path.isdir(self._root_dir) else "/"
        paths = filedialog.askopenfilenames(title="选择代码文件", initialdir=initial)
        if not paths:
            return
        for p in paths:
            if p:
                self._add_entry(p)

    def _add_path_entry(self):
        self._add_entry("")

    def _add_entry(self, path):
        if path and any(e["path"] == path for e in self.entries.values()):
            return
        # 从现有 iid 中取最大编号，避免 _counter 被重置后冲突
        existing = [int(k.split("_")[1]) for k in self.entries if k.startswith("file_")]
        self._counter = max(existing, default=0) + 1
        iid = f"file_{self._counter}"
        self.entries[iid] = {
            "path": path, "start": "", "end": "",
            "check_var": tk.BooleanVar(value=True),
            "fold_set": set(),
        }
        self._refresh_list()

    def _del_selected(self):
        sel = self.tree.selection()
        if sel and sel[0] in self.entries:
            del self.entries[sel[0]]
            self._refresh_list()

    def _clear(self):
        self.entries.clear()
        self._refresh_list()

    def get_code_block(self):
        blocks = []

        snippet_block = self.snippet_lib.get_selected_blocks()
        if snippet_block:
            blocks.append(snippet_block)

        for e in self.entries.values():
            if not e["check_var"].get():
                continue
            path = e["path"]
            if not path or not os.path.exists(path):
                continue
            start, end = e["start"], e["end"]
            ext = os.path.splitext(path)[1].lower()
            lang = EXT_LANG.get(ext, "")
            fname = os.path.basename(path)

            # 计算层次路径标注
            if self._root_dir:
                try:
                    rel = os.path.relpath(path, self._root_dir)
                except ValueError:
                    rel = os.path.abspath(path)
            else:
                rel = os.path.abspath(path)
            rel_display = rel.replace("\\", "/")

            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    lines = f.readlines()
                s = int(start) - 1 if start.isdigit() else 0
                en = int(end) if end.isdigit() else len(lines)
                lines = lines[max(0, s):min(len(lines), en)]

                fold_set = e.get("fold_set", set())
                info = PARSER_REGISTRY.get(ext)
                if fold_set and info:
                    structure = e.get("_structure") or info["parse"]("".join(lines))
                    content = info["collapse"](lines, structure, fold_set)
                else:
                    content = "".join(lines)
            except Exception as ex:
                content = f"[读取失败: {ex}]"
            blocks.append(f"======== {rel_display} ========\n```{lang}\n{content}\n```")

        return "\n".join(blocks)

    def _check_all(self):
        for e in self.entries.values():
            e["check_var"].set(True)
        self._refresh_list()

    def _uncheck_all(self):
        for e in self.entries.values():
            e["check_var"].set(False)
        self._refresh_list()

    def _fold_all_files_funcs(self):
        for e in self.entries.values():
            path = e.get("path", "")
            if not path or not os.path.exists(path):
                continue
            ext = os.path.splitext(path)[1].lower()
            info = PARSER_REGISTRY.get(ext)
            if not info:
                continue
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    source = f.read()
            except Exception:
                continue
            structure = info["parse"](source)
            e["_structure"] = structure
            fold_keys = {item["key"] for item in structure if item["kind"] == info["fold_kind"]}
            e["fold_set"] = e.get("fold_set", set()) | fold_keys

    def _unfold_all_files_funcs(self):
        for e in self.entries.values():
            fold_set = e.get("fold_set")
            if not fold_set:
                continue
            path = e.get("path", "")
            ext = os.path.splitext(path)[1].lower()
            info = PARSER_REGISTRY.get(ext)
            if not info:
                continue
            structure = e.get("_structure")
            if not structure:
                continue
            fold_keys = {item["key"] for item in structure if item["kind"] == info["fold_kind"]}
            e["fold_set"] = fold_set - fold_keys

    def _sort_entries(self, reverse=False):
        sorted_items = sorted(
            self.entries.items(),
            key=lambda x: os.path.relpath(x[1]["path"]).lower() if x[1]["path"] else "",

            reverse=reverse,
        )
        self.entries = dict(sorted_items)
        self._refresh_list()

    def _sort_checked_top(self):
        sorted_items = sorted(
            self.entries.items(),
            key=lambda x: (0 if x[1]["check_var"].get() else 1),
        )
        self.entries = dict(sorted_items)
        self._refresh_list()
