# wa_tree_mixin.py
import tkinter as tk
from tkinter import simpledialog
from wa_utils import _is_folder


class TreeDragMixin:
    FOLDER_THRESHOLD = 0.3  # 行内上下各30%为缝隙区，中间40%为插入文件夹区

    def _bind_drag(self):
        self.tree.bind("<ButtonPress-1>",   self._drag_press,   add="+")
        self.tree.bind("<B1-Motion>",       self._drag_motion,  add="+")
        self.tree.bind("<ButtonRelease-1>", self._drag_release, add="+")
        self.tree.bind("<Button-1>",        self._deselect_on_empty, add="+")
        self._drag_src      = None
        self._drag_mode     = None   # "into" | "before" | "after"
        self._drag_dst_iid  = None
        self._drag_hi_rows  = []     # 当前高亮的行列表

        import tkinter.ttk as ttk
        ttk.Style().configure("Treeview", rowheight=22)

    def _deselect_on_empty(self, e):
        if not self.tree.identify_row(e.y):
            self.tree.selection_remove(self.tree.selection())

    def _drag_press(self, e):
        iid = self.tree.identify_row(e.y)
        self._drag_src = iid if iid else None

    def _clear_drag_highlight(self):
        for row in self._drag_hi_rows:
            try:
                self.tree.item(row, tags=())
            except Exception:
                pass
        self._drag_hi_rows = []

    def _drag_motion(self, e):
        if not self._drag_src:
            return

        over = self.tree.identify_row(e.y)
        self._clear_drag_highlight()

        if not over or over == self._drag_src:
            self._drag_mode = None
            self._drag_dst_iid = None
            return

        row_bbox = self.tree.bbox(over)
        if not row_bbox:
            return
        _, ry, _, rh = row_bbox
        rel = (e.y - ry) / rh  # 0~1

        is_folder = _is_folder(self._get_val(over))

        if is_folder and (self.FOLDER_THRESHOLD < rel < 1 - self.FOLDER_THRESHOLD):
            mode = "into"
            self.tree.item(over, tags=("drag_into",))
            self._drag_hi_rows = [over]
        else:
            mode = "before" if rel <= 0.5 else "after"
            if mode == "before":
                prev = self.tree.prev(over)
                parent = self.tree.parent(over)
                # 若 over 是展开文件夹的第一个子节点，prev 为空且 parent 存在
                # 此时上方紧贴的是父文件夹，语义是插入父文件夹内第一位，高亮父文件夹
                if not prev and parent:
                    rows = [parent, over]
                elif prev:
                    rows = [prev, over]
                else:
                    rows = [over]
            else:
                nxt = self.tree.next(over)
                rows = [over] + ([nxt] if nxt else [])
            for row in rows:
                self.tree.item(row, tags=("drag_gap",))
            self._drag_hi_rows = rows

        self.tree.tag_configure("drag_into", background="#cce5ff")
        self.tree.tag_configure("drag_gap", background="#d4edda")
        self._drag_mode = mode
        self._drag_dst_iid = over

    def _drag_release(self, e):
        src  = self._drag_src
        mode = self._drag_mode
        dst  = self._drag_dst_iid

        self._drag_src     = None
        self._drag_mode    = None
        self._drag_dst_iid = None
        self._clear_drag_highlight()

        if not src or not dst or dst == src:
            return
        p = dst
        while p:
            if p == src:
                return
            p = self.tree.parent(p)
        self._do_drag_move(src, dst, mode or "into")

    def _do_drag_move(self, src_iid, dst_iid, mode="into"):
        raise NotImplementedError



class TreeNodeMixin:
    def _resolve(self, iid):
        parts = iid.split("/")
        node = self._root_dict
        for part in parts[:-1]:
            node = node[part]["children"]
        return node, parts[-1]

    def _get_val(self, iid):
        parts = iid.split("/")
        node = self._root_dict
        for part in parts[:-1]:
            node = node[part]["children"]
        return node.get(parts[-1])

    def _is_folder_iid(self, iid):
        return _is_folder(self._get_val(iid))

    def _get_target_dict(self):
        sel = self.tree.selection()
        if not sel:
            return self._root_dict
        iid = sel[0]
        if self._is_folder_iid(iid):
            parts = iid.split("/")
            node = self._root_dict
            for part in parts:
                node = node[part]["children"]
            return node
        else:
            parent_dict, _ = self._resolve(iid)
            return parent_dict

    def _move_to_parent(self, iid):
        parent_iid = self.tree.parent(iid)
        if not parent_iid:
            return
        grandparent_iid = self.tree.parent(parent_iid)
        src_parent, src_key = self._resolve(iid)
        src_val = src_parent.pop(src_key)
        dst_dict = self._get_val(grandparent_iid)["children"] if grandparent_iid else self._root_dict
        final_key = src_key if src_key not in dst_dict else src_key + "_1"
        dst_dict[final_key] = src_val
        self._do_refresh()

    def _rename_folder(self, iid):
        parent_dict, old_key = self._resolve(iid)
        new_key = simpledialog.askstring("修改名称", "新名称：", initialvalue=old_key, parent=self)
        if not new_key or new_key == old_key or new_key in parent_dict:
            return
        parent_dict[new_key] = parent_dict.pop(old_key)
        self._do_refresh()

    def _add_folder(self):
        target = self._get_target_dict()
        name = simpledialog.askstring("新建文件夹", "文件夹名：", parent=self)
        if not name or name in target:
            return
        target[name] = {"__type__": "folder", "children": {}}
        self._do_refresh()
