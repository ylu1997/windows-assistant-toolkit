# wa_utils.py
import tkinter as tk
from tkinter import ttk


# build_bar(parent, items, max_visible=3)
# items: list of (text, cmd)，("---", None) 为分隔符，(text, list) 为子菜单
# 前 max_visible 个直接渲染为按钮，其余收入 … 下拉菜单
def build_bar(parent, items, max_visible=3):
    visible = items[:max_visible]
    overflow = items[max_visible:]
    for text, cmd in visible:
        ttk.Button(parent, text=text, command=cmd).pack(side="left", padx=2)
    if overflow:
        menu = tk.Menu(parent, tearoff=0)
        for text, cmd in overflow:
            if text == "---":
                menu.add_separator()
            elif isinstance(cmd, list):
                sub = tk.Menu(menu, tearoff=0)
                for sub_text, sub_cmd in cmd:
                    sub.add_command(label=sub_text, command=sub_cmd)
                menu.add_cascade(label=text, menu=sub)
            else:
                menu.add_command(label=text, command=cmd)
        btn = ttk.Button(parent, text="…", width=2)
        btn.configure(command=lambda b=btn, m=menu: m.post(
            b.winfo_rootx(), b.winfo_rooty() + b.winfo_height()))
        btn.pack(side="left", padx=2)



def tree_collect_open_state(tree_widget):
    open_state = {}
    def _collect(iid):
        for child in tree_widget.get_children(iid):
            open_state[child] = tree_widget.item(child, "open")
            _collect(child)
    for iid in tree_widget.get_children(""):
        open_state[iid] = tree_widget.item(iid, "open")
        _collect(iid)
    return open_state


def tree_ordered_insert(dst_dict, key, val, before=None):
    final_key = key if key not in dst_dict else key + "_1"
    if before is None or before not in dst_dict:
        dst_dict[final_key] = val
    else:
        new_dict = {}
        for k, v in dst_dict.items():
            if k == before:
                new_dict[final_key] = val
            new_dict[k] = v
        dst_dict.clear()
        dst_dict.update(new_dict)
    return final_key


def tree_refresh_padding(tree_widget, n_cols):
    style = ttk.Style()
    bg = style.lookup("Treeview", "background")
    empty_vals = tuple("" for _ in range(n_cols))
    for _ in range(5):
        tree_widget.insert("", "end", values=empty_vals, tags=("padding",))
    tree_widget.tag_configure("padding", foreground=bg, background=bg)


def _is_folder(val):
    return isinstance(val, dict) and "children" in val
