# wa_workflow.py
# 工作流编辑器主窗口；通过 wa_notes.NoteListPanel 的"工作流"按钮启动
# 数据存储于 desktop_assistant_data/workflows/

import os
import json
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from wa_config import WORKFLOW_DIR

_LABEL_MAX = 5   # 节点标题最大显示字符数
_DESC_MAX  = 8   # 节点描述最大显示字符数


# ----- 数据 -----

def _empty_graph():
    return {"nodes": [], "edges": []}


def _trunc(s, n):
    """截断字符串，超出加省略号"""
    return s if len(s) <= n else s[:n] + "…"


def graph_to_text(graph):
    """将图结构转为文字叙述，供导出为便签"""
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    edges = graph.get("edges", [])
    if not nodes:
        return "（空工作流）"

    SEP = "─" * 30

    lines = ["【工作流描述】", ""]
    lines.append("【节点】：")
    for n in graph["nodes"]:
        lines.append(SEP)
        lines.append(f"ID：      {n['id']}")
        lines.append(f"名称：    {n.get('label', '')}")
        lines.append(f"描述：    {n.get('desc', '')}")
    lines.append(SEP)

    if edges:
        lines.append("")
        lines.append("【流程关系】：")
        for e in edges:
            lines.append(SEP)
            src_label = nodes.get(e["src"], {}).get("label", e["src"])
            dst_label = nodes.get(e["dst"], {}).get("label", e["dst"])
            lines.append(f"ID：      {e['id']}")
            lines.append(f"起点：    {src_label}（{e['src']}）")
            lines.append(f"终点：    {dst_label}（{e['dst']}）")
            lines.append(f"标签：    {e.get('label', '')}")
            lines.append(f"描述：    {e.get('desc', '')}")
        lines.append(SEP)

    return "\n".join(lines)

def _draw_arrow_at(draw, pts, t=0.5):
    """在折线 pts 的 t 比例处画实心箭头三角形"""
    import math
    n   = len(pts)
    idx = max(1, min(int(t * n), n - 1))
    x1, y1 = pts[idx - 1]
    x2, y2 = pts[idx]
    angle  = math.atan2(y2 - y1, x2 - x1)
    size   = 8
    tip    = (x2, y2)
    left   = (x2 - size * math.cos(angle - 0.4),
              y2 - size * math.sin(angle - 0.4))
    right  = (x2 - size * math.cos(angle + 0.4),
              y2 - size * math.sin(angle + 0.4))
    draw.polygon([tip, left, right], fill=_EDGE_CLR)


def render_graph_to_image(graph, width=1200, height=800,
                           scale=1.0, offset_x=0.0, offset_y=0.0):
    """用 PIL 将 graph 静态渲染为 Image；去掉动画，箭头画在边中点"""
    from PIL import Image, ImageDraw, ImageFont

    def _load_font(size):
        """尝试加载系统字体，失败则用默认"""
        for name in ["msyh.ttc", "simhei.ttf", "Arial.ttf", "DejaVuSans.ttf"]:
            try:
                return ImageFont.truetype(name, size)
            except Exception:
                pass
        return ImageFont.load_default()

    font_node  = _load_font(max(10, int(12 * scale)))  # 节点标题字体
    font_desc  = _load_font(max(8,  int(10 * scale)))  # 节点描述字体
    font_edge  = _load_font(max(8,  int(10 * scale)))  # 边标签字体

    img  = Image.new("RGB", (width, height), "#f8f8f8")
    draw = ImageDraw.Draw(img)

    def tc(wx, wy):
        return wx * scale + offset_x, wy * scale + offset_y

    def draw_text_centered(x, y, text, font, fill):
        """居中绘制文字；兼容新旧 PIL"""
        try:
            bbox = font.getbbox(text)          # PIL >= 9.2
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        except AttributeError:
            tw, th = font.getsize(text)        # 旧版 PIL
        draw.text((x - tw / 2, y - th / 2), text, font=font, fill=fill)

    s     = scale
    nodes = {n["id"]: n for n in graph.get("nodes", [])}
    edges = graph.get("edges", [])

    has_reverse = {
        (e["src"], e["dst"])
        for e in edges
        if (e["dst"], e["src"]) in {(f["src"], f["dst"]) for f in edges}
    }

    # ----- 画边 -----
    for e in edges:
        src = nodes.get(e["src"])
        dst = nodes.get(e["dst"])
        if not src or not dst:
            continue

        if e["src"] == e["dst"]:
            x0w  = src["x"] + _NODE_W
            y0w  = src["y"] + _NODE_H // 2
            x3w  = src["x"] + _NODE_W // 2
            y3w  = src["y"]
            pad  = _NODE_W + 80
            cp1xw, cp1yw = x0w + pad, y0w
            cp2xw, cp2yw = x0w + pad, y3w - pad
            pts = []
            for i in range(41):
                t   = i / 40
                bxw = ((1-t)**3*x0w + 3*(1-t)**2*t*cp1xw
                       + 3*(1-t)*t**2*cp2xw + t**3*x3w)
                byw = ((1-t)**3*y0w + 3*(1-t)**2*t*cp1yw
                       + 3*(1-t)*t**2*cp2yw + t**3*y3w)
                pts.append(tc(bxw, byw))
            draw.line(pts, fill=_EDGE_CLR, width=2)
            _draw_arrow_at(draw, pts, 0.5)
            if e.get("label"):
                mx, my = tc(x0w + pad // 2, y0w - pad // 2)
                draw_text_centered(mx, my, e["label"], font_edge, _EDGE_CLR)
        else:
            cx1w = src["x"] + _NODE_W // 2
            cy1w = src["y"] + _NODE_H // 2
            cx2w = dst["x"] + _NODE_W // 2
            cy2w = dst["y"] + _NODE_H // 2
            curv = 0.22 if (e["src"], e["dst"]) in has_reverse else 0.0
            cpxw, cpyw = _edge_ctrl(cx1w, cy1w, cx2w, cy2w, curv)
            pts_w = _bezier_points(cx1w, cy1w, cpxw, cpyw, cx2w, cy2w, steps=40)
            pts   = [tc(pts_w[i*2], pts_w[i*2+1]) for i in range(len(pts_w)//2)]
            draw.line(pts, fill=_EDGE_CLR, width=2)
            _draw_arrow_at(draw, pts, 0.5)
            if e.get("label"):
                mxw = (cx1w + cpxw + cx2w) / 3
                myw = (cy1w + cpyw + cy2w) / 3
                mx, my = tc(mxw, myw)
                draw_text_centered(mx, my - 10, e["label"], font_edge, _EDGE_CLR)

    # ----- 画节点 -----
    nw = _NODE_W * s  # 缩放后节点宽
    nh = _NODE_H * s  # 缩放后节点高
    for n in graph.get("nodes", []):
        cx, cy = tc(n["x"], n["y"])
        draw.rectangle([cx, cy, cx + nw, cy + nh],
                       fill=_NODE_BG, outline="#4a90d9", width=2)
        label = _trunc(n.get("label", n["id"]), _LABEL_MAX)
        draw_text_centered(cx + nw / 2, cy + nh / 2 - 6 * s,
                           label, font_node, "#000000")
        if n.get("desc"):
            draw_text_centered(cx + nw / 2, cy + nh / 2 + 10 * s,
                               _trunc(n["desc"], _DESC_MAX), font_desc, "#666666")

    return img

# ----- 对话框 -----

class _NodeDialog(tk.Toplevel):
    """节点属性输入对话框"""

    def __init__(self, parent, title="节点", init_label="", init_desc=""):
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.grab_set()
        self.result = None

        ttk.Label(self, text="名称：").grid(row=0, column=0, padx=8, pady=6, sticky="w")
        self._label_var = tk.StringVar(value=init_label)
        ttk.Entry(self, textvariable=self._label_var, width=28).grid(row=0, column=1, padx=8, pady=6)

        ttk.Label(self, text="描述：").grid(row=1, column=0, padx=8, pady=4, sticky="w")
        self._desc_var = tk.StringVar(value=init_desc)
        ttk.Entry(self, textvariable=self._desc_var, width=28).grid(row=1, column=1, padx=8, pady=4)

        bf = ttk.Frame(self)
        bf.grid(row=2, column=0, columnspan=2, pady=8)
        ttk.Button(bf, text="确定", command=self._ok).pack(side="left", padx=6)
        ttk.Button(bf, text="取消", command=self.destroy).pack(side="left", padx=6)
        self.bind("<Return>", lambda _: self._ok())

    def _ok(self):
        self.result = (self._label_var.get().strip(), self._desc_var.get().strip())
        self.destroy()


class _EdgeDialog(tk.Toplevel):
    """连线属性输入对话框"""

    def __init__(self, parent, node_ids, init_src="", init_dst="", init_label="", init_desc=""):
        super().__init__(parent)
        self.title("连线")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.grab_set()
        self.result = None

        for row, (text, var_init) in enumerate([("起点：", init_src), ("终点：", init_dst)]):
            ttk.Label(self, text=text).grid(row=row, column=0, padx=8, pady=5, sticky="w")
            var = tk.StringVar(value=var_init or (node_ids[0] if node_ids else ""))
            cb  = ttk.Combobox(self, textvariable=var, values=node_ids, state="readonly", width=26)
            cb.grid(row=row, column=1, padx=8, pady=5)
            setattr(self, f"_var_{row}", var)

        ttk.Label(self, text="标签：").grid(row=2, column=0, padx=8, pady=5, sticky="w")
        self._label_var = tk.StringVar(value=init_label)
        ttk.Entry(self, textvariable=self._label_var, width=28).grid(row=2, column=1, padx=8, pady=5)

        ttk.Label(self, text="描述：").grid(row=3, column=0, padx=8, pady=5, sticky="w")
        self._desc_var = tk.StringVar(value=init_desc)
        ttk.Entry(self, textvariable=self._desc_var, width=28).grid(row=3, column=1, padx=8, pady=5)

        bf = ttk.Frame(self)
        bf.grid(row=4, column=0, columnspan=2, pady=8)
        ttk.Button(bf, text="确定", command=self._ok).pack(side="left", padx=6)
        ttk.Button(bf, text="取消", command=self.destroy).pack(side="left", padx=6)
        self.bind("<Return>", lambda _: self._ok())

    def _ok(self):
        src, dst = self._var_0.get(), self._var_1.get()
        if not src or not dst:
            return
        self.result = (src, dst, self._label_var.get().strip(), self._desc_var.get().strip())
        self.destroy()


# ----- 画布渲染 -----

_NODE_W, _NODE_H = 120, 50
_NODE_BG  = "#d0e8ff"
_NODE_SEL = "#ff9900"
_EDGE_CLR = "#555555"

def _bezier_points(x1, y1, cx, cy, x2, y2, steps=20):
    """二次贝塞尔曲线采样点，用于绘制和命中检测"""
    pts = []
    for i in range(steps + 1):
        t  = i / steps
        bx = (1-t)**2 * x1 + 2*(1-t)*t * cx + t**2 * x2
        by = (1-t)**2 * y1 + 2*(1-t)*t * cy + t**2 * y2
        pts.extend([bx, by])
    return pts


def _edge_ctrl(x1, y1, x2, y2, curvature=0.25):
    """计算贝塞尔控制点；curvature>0 向左偏"""
    mx, my  = (x1 + x2) / 2, (y1 + y2) / 2
    dx, dy  = x2 - x1, y2 - y1
    length  = (dx*dx + dy*dy) ** 0.5 or 1
    # 法向量（左偏）
    nx, ny  = -dy / length, dx / length
    offset  = length * curvature
    return mx + nx * offset, my + ny * offset

def _edge_intersect_rect(pts, nx, ny, nw, nh, from_end=True):
    """
    从贝塞尔采样点序列中找到与节点矩形边界的交点索引。
    from_end=True 从终点向起点搜索（用于箭头落点）。
    返回交点坐标 (x, y)，找不到则返回序列端点。
    """
    rng = range(len(pts) // 2 - 1, 0, -1) if from_end else range(len(pts) // 2 - 1)
    for i in rng:
        px, py = pts[i * 2], pts[i * 2 + 1]
        inside = nx <= px <= nx + nw and ny <= py <= ny + nh
        if from_end and not inside:
            return px, py
        if not from_end and not inside:
            return px, py
    return pts[-2], pts[-1]

class _GraphCanvas(tk.Canvas):
    """图形画布；负责节点/边的渲染、拖拽、连线与悬停 tooltip"""

    def __init__(self, parent, graph, on_status=None, toplevel=None, **kw):
        super().__init__(parent, bg="#f8f8f8", **kw)
        self._graph = graph
        self._on_status = on_status  # 状态栏回调
        self._toplevel = toplevel  # tooltip 父窗口
        self._selected = None  # 选中 id
        self._drag_data = {}
        self._edge_src = None  # 连线模式起点

        self._tip_after = None  # 延迟 id
        self._tip_win = None  # tooltip 窗口
        self._tip_nid = None  # 悬停节点 id

        self._anim_phase = 0.0  # 动画相位
        self._anim_after = None  # 动画 after id
        self._edge_pts = {}  # edge_id -> pts 缓存

        # 视图变换
        self._scale = 1.0  # 缩放比例
        self._offset_x = 0.0  # 画布偏移 x
        self._offset_y = 0.0  # 画布偏移 y
        self._pan_data = {}  # 平移起点
        self._active = False  # 是否有激活工作流

        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Double-Button-1>", self._on_double)
        self.bind("<Button-3>", self._on_right)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Button-4>", self._on_wheel)  # Linux 滚轮上
        self.bind("<Button-5>", self._on_wheel)  # Linux 滚轮下
        self.bind("<ButtonPress-2>", self._on_pan_start)  # 中键平移
        self.bind("<B2-Motion>", self._on_pan_move)
        self.bind("<Destroy>", lambda _: self._stop_anim())

    # ----- 视图变换 -----

    def _to_canvas(self, wx, wy):
        """世界坐标 → 画布坐标"""
        return wx * self._scale + self._offset_x, wy * self._scale + self._offset_y

    def _to_world(self, cx, cy):
        """画布坐标 → 世界坐标"""
        return (cx - self._offset_x) / self._scale, (cy - self._offset_y) / self._scale

    def reset_view(self):
        """将所有节点 fit 到画布中心；无节点时重置为默认"""
        nodes = self._graph.get("nodes", [])
        if not nodes:
            self._scale = 1.0
            self._offset_x = 0.0
            self._offset_y = 0.0
            self.redraw()
            return

        # 节点包围盒（世界坐标）
        min_x = min(n["x"] for n in nodes)
        min_y = min(n["y"] for n in nodes)
        max_x = max(n["x"] + _NODE_W for n in nodes)
        max_y = max(n["y"] + _NODE_H for n in nodes)

        cw = self.winfo_width() or 800  # 画布像素宽
        ch = self.winfo_height() or 600  # 画布像素高
        pad = 60  # 边距

        content_w = max_x - min_x or 1
        content_h = max_y - min_y or 1
        scale = min((cw - pad * 2) / content_w,
                    (ch - pad * 2) / content_h,
                    3.0)  # 不超过 3x

        # 居中偏移
        self._scale = scale
        self._offset_x = (cw - content_w * scale) / 2 - min_x * scale
        self._offset_y = (ch - content_h * scale) / 2 - min_y * scale
        self.redraw()

    def _on_wheel(self, e):
        """滚轮缩放，以鼠标位置为中心"""
        if e.num == 4 or e.delta > 0:
            factor = 1.1
        else:
            factor = 1 / 1.1
        # 以鼠标为缩放中心
        wx, wy          = self._to_world(e.x, e.y)
        self._scale    *= factor
        self._scale     = max(0.1, min(self._scale, 5.0))
        # 保持鼠标指向的世界坐标不变
        self._offset_x  = e.x - wx * self._scale
        self._offset_y  = e.y - wy * self._scale
        self.redraw()

    def _on_pan_start(self, e):
        """中键按下，开始平移"""
        self._pan_data = {"ox": e.x, "oy": e.y}

    def _on_pan_move(self, e):
        """中键拖拽，平移画布"""
        if not self._pan_data:
            return
        self._offset_x += e.x - self._pan_data["ox"]
        self._offset_y += e.y - self._pan_data["oy"]
        self._pan_data  = {"ox": e.x, "oy": e.y}
        self.redraw()

    # ----- 连线模式 -----

    def start_edge_mode(self):
        self._edge_src = ""
        self.config(cursor="crosshair")

    def _cancel_edge_mode(self):
        self._edge_src = None
        self.config(cursor="")
        self.redraw()

    # ----- tooltip -----

    def _show_tip(self, nid, rx, ry):
        """显示节点完整信息 tooltip"""
        node = next((n for n in self._graph["nodes"] if n["id"] == nid), None)
        if not node:
            return
        parent = self._toplevel or self.winfo_toplevel()
        content = f"[{nid}] {node.get('label', nid)}"
        if node.get("desc"):
            content += f"\n{node['desc']}"

        self._tip_win = tk.Toplevel(parent)
        self._tip_win.wm_overrideredirect(True)
        self._tip_win.attributes("-topmost", True)

        txt = tk.Text(self._tip_win, width=28, height=3, wrap="word",
                      font=("", 9), relief="solid", bd=1, bg="#fffde7")
        txt.insert("1.0", content)
        txt.config(state="disabled")
        txt.pack()

        self._tip_win.update_idletasks()
        tw = self._tip_win.winfo_reqwidth()
        th = self._tip_win.winfo_reqheight()
        self._tip_win.geometry(f"+{rx + 12}+{ry - th // 2}")

        def _on_leave(e):
            try:
                px = self._tip_win.winfo_rootx()
                py = self._tip_win.winfo_rooty()
                pw = self._tip_win.winfo_width()
                ph = self._tip_win.winfo_height()
                if not (px <= e.x_root < px + pw and py <= e.y_root < py + ph):
                    self._hide_tip()
            except Exception:
                pass

        txt.bind("<Leave>", _on_leave)

    def _hide_tip(self):
        if self._tip_after:
            self.after_cancel(self._tip_after)
            self._tip_after = None
        self._tip_nid = None
        if self._tip_win:
            try:
                self._tip_win.destroy()
            except Exception:
                pass
            self._tip_win = None

    def _on_motion(self, e):
        nid = self._hit_node(e.x, e.y)
        if nid == self._tip_nid:
            return
        self._hide_tip()
        if not nid:
            return
        self._tip_nid   = nid
        rx, ry          = e.x_root, e.y_root
        self._tip_after = self.after(300, lambda: self._show_tip(nid, rx, ry))

    def _on_leave(self, e):
        self._hide_tip()

    # ----- 渲染 -----

    def redraw(self):
        self.delete("all")
        self._edge_pts = {}
        nodes = {n["id"]: n for n in self._graph["nodes"]}

        has_reverse = {
            (e["src"], e["dst"])
            for e in self._graph["edges"]
            if (e["dst"], e["src"]) in {(f["src"], f["dst"]) for f in self._graph["edges"]}
        }

        def tc(wx, wy):
            return self._to_canvas(wx, wy)

        s = self._scale

        for e in self._graph["edges"]:
            src = nodes.get(e["src"])
            dst = nodes.get(e["dst"])
            if not src or not dst:
                continue
            color = _NODE_SEL if self._selected == e["id"] else _EDGE_CLR

            if e["src"] == e["dst"]:
                x0w = src["x"] + _NODE_W
                y0w = src["y"] + _NODE_H // 2
                x3w = src["x"] + _NODE_W // 2
                y3w = src["y"]
                pad = _NODE_W + 80
                cp1xw, cp1yw = x0w + pad, y0w
                cp2xw, cp2yw = x0w + pad, y3w - pad
                pts = []
                for i in range(41):
                    t = i / 40
                    bxw = ((1 - t) ** 3 * x0w + 3 * (1 - t) ** 2 * t * cp1xw
                           + 3 * (1 - t) * t ** 2 * cp2xw + t ** 3 * x3w)
                    byw = ((1 - t) ** 3 * y0w + 3 * (1 - t) ** 2 * t * cp1yw
                           + 3 * (1 - t) * t ** 2 * cp2yw + t ** 3 * y3w)
                    cx, cy = tc(bxw, byw)
                    pts.extend([cx, cy])
                self.create_line(*pts, fill=color, width=2,
                                 smooth=True, tags=("edge", e["id"]))
                self.create_line(pts[-4], pts[-3], pts[-2], pts[-1],
                                 fill=color, width=2, arrow=tk.LAST,
                                 tags=("edge_arrow", e["id"]))
                if e.get("label"):
                    lx, ly = tc(x0w + pad // 2, y0w - pad // 2)
                    self.create_text(lx, ly,
                                     text=_trunc(e["label"], _LABEL_MAX),
                                     font=("", 8), fill=color,
                                     tags=("edge_label", e["id"]))
                self._edge_pts[e["id"]] = pts

            else:
                cx1w = src["x"] + _NODE_W // 2
                cy1w = src["y"] + _NODE_H // 2
                cx2w = dst["x"] + _NODE_W // 2
                cy2w = dst["y"] + _NODE_H // 2
                curv = 0.22 if (e["src"], e["dst"]) in has_reverse else 0.0
                cpxw, cpyw = _edge_ctrl(cx1w, cy1w, cx2w, cy2w, curv)
                pts_w = _bezier_points(cx1w, cy1w, cpxw, cpyw, cx2w, cy2w, steps=40)
                ax_w, ay_w = _edge_intersect_rect(
                    pts_w, dst["x"], dst["y"], _NODE_W, _NODE_H, from_end=True)
                sx_w, sy_w = _edge_intersect_rect(
                    pts_w, src["x"], src["y"], _NODE_W, _NODE_H, from_end=False)
                pts = []
                for i in range(len(pts_w) // 2):
                    cx, cy = tc(pts_w[i * 2], pts_w[i * 2 + 1])
                    pts.extend([cx, cy])
                ax, ay = tc(ax_w, ay_w)
                self.create_line(*pts, fill=color, width=2,
                                 smooth=True, tags=("edge", e["id"]))
                self.create_line(pts[-4], pts[-3], ax, ay,
                                 fill=color, width=2, arrow=tk.LAST,
                                 tags=("edge_arrow", e["id"]))
                if e.get("label"):
                    mxw = (cx1w + cpxw + cx2w) / 3
                    myw = (cy1w + cpyw + cy2w) / 3
                    mx, my = tc(mxw, myw)
                    self.create_text(mx, my - 8,
                                     text=_trunc(e["label"], _LABEL_MAX),
                                     font=("", 8), fill=color,
                                     tags=("edge_label", e["id"]))
                self._edge_pts[e["id"]] = pts

        nw = _NODE_W * s
        nh = _NODE_H * s
        for n in self._graph["nodes"]:
            cx, cy = tc(n["x"], n["y"])
            if self._edge_src == n["id"]:
                color = "#ffe066"
            elif self._selected == n["id"]:
                color = _NODE_SEL
            else:
                color = _NODE_BG
            self.create_rectangle(cx, cy, cx + nw, cy + nh,
                                  fill=color, outline="#4a90d9", width=2,
                                  tags=("node", n["id"]))
            self.create_text(cx + nw // 2, cy + nh // 2 - 6 * s,
                             text=_trunc(n.get("label", n["id"]), _LABEL_MAX),
                             font=("", max(7, int(10 * s)), "bold"),
                             tags=("node_label", n["id"]))
            if n.get("desc"):
                self.create_text(cx + nw // 2, cy + nh // 2 + 10 * s,
                                 text=_trunc(n["desc"], _DESC_MAX),
                                 font=("", max(6, int(8 * s))), fill="#666666",
                                 tags=("node_desc", n["id"]))

        # 动画未运行时才启动（保留相位，不重置）
        if self._edge_pts and self._anim_after is None:
            self._anim_tick()
        elif not self._edge_pts:
            self._stop_anim()
        # redraw 末尾：有边时补画当前帧，并确保定时器运行
        if self._graph["edges"]:
            self._anim_draw()                      # 立即补点，消除闪烁
            if self._anim_after is None:
                self._anim_phase = (self._anim_phase + 0.018) % 1.0
                self._anim_after = self.after(40, self._anim_tick)
        else:
            self._stop_anim()


    def _stop_anim(self):
        """停止动画循环"""
        if self._anim_after:
            self.after_cancel(self._anim_after)
            self._anim_after = None

    def _anim_draw(self):
        """只画一帧动画点，不调度下一帧"""
        self.delete("anim_dot")
        phase = self._anim_phase
        nodes = {n["id"]: n for n in self._graph["nodes"]}
        has_reverse = {
            (e["src"], e["dst"])
            for e in self._graph["edges"]
            if (e["dst"], e["src"]) in {(f["src"], f["dst"]) for f in self._graph["edges"]}
        }
        for e in self._graph["edges"]:
            src = nodes.get(e["src"])
            dst = nodes.get(e["dst"])
            if not src or not dst:
                continue
            if e["src"] == e["dst"]:
                x0w = src["x"] + _NODE_W
                y0w = src["y"] + _NODE_H // 2
                x3w = src["x"] + _NODE_W // 2
                y3w = src["y"]
                pad = _NODE_W + 80
                cp1xw, cp1yw = x0w + pad, y0w
                cp2xw, cp2yw = x0w + pad, y3w - pad
                pts_w = []
                for i in range(41):
                    t = i / 40
                    bxw = ((1 - t) ** 3 * x0w + 3 * (1 - t) ** 2 * t * cp1xw
                           + 3 * (1 - t) * t ** 2 * cp2xw + t ** 3 * x3w)
                    byw = ((1 - t) ** 3 * y0w + 3 * (1 - t) ** 2 * t * cp1yw
                           + 3 * (1 - t) * t ** 2 * cp2yw + t ** 3 * y3w)
                    pts_w.extend([bxw, byw])
            else:
                cx1w = src["x"] + _NODE_W // 2
                cy1w = src["y"] + _NODE_H // 2
                cx2w = dst["x"] + _NODE_W // 2
                cy2w = dst["y"] + _NODE_H // 2
                curv = 0.22 if (e["src"], e["dst"]) in has_reverse else 0.0
                cpxw, cpyw = _edge_ctrl(cx1w, cy1w, cx2w, cy2w, curv)
                pts_w = _bezier_points(cx1w, cy1w, cpxw, cpyw, cx2w, cy2w, steps=40)
            n_pts = len(pts_w) // 2
            if n_pts < 2:
                continue
            idx = int(phase * n_pts) % n_pts
            wx, wy = pts_w[idx * 2], pts_w[idx * 2 + 1]
            px, py = self._to_canvas(wx, wy)
            self.create_oval(px - 4, py - 4, px + 4, py + 4,
                             fill="#4a90d9", outline="", tags="anim_dot")
        for tag in ("node", "node_label", "node_desc"):
            self.tag_raise(tag)

    def _anim_tick(self):
        """推进相位，画点，调度下一帧"""
        try:
            self._anim_draw()
        except Exception:
            return
        self._anim_phase = (self._anim_phase + 0.018) % 1.0
        self._anim_after = self.after(40, self._anim_tick)

    # ----- 命中检测 -----

    def _hit_node(self, cx, cy):
        """画布坐标命中节点"""
        wx, wy = self._to_world(cx, cy)
        for n in reversed(self._graph["nodes"]):
            if n["x"] <= wx <= n["x"] + _NODE_W and n["y"] <= wy <= n["y"] + _NODE_H:
                return n["id"]
        return None

    # 替换 _GraphCanvas._hit_edge
    def _hit_edge(self, cx, cy, tol=7):
        """画布坐标命中边；返回距离最近的边 id"""
        wx, wy = self._to_world(cx, cy)
        tol_w = tol / self._scale
        nodes = {n["id"]: n for n in self._graph["nodes"]}
        has_reverse = {
            (e["src"], e["dst"])
            for e in self._graph["edges"]
            if (e["dst"], e["src"]) in {(f["src"], f["dst"]) for f in self._graph["edges"]}
        }

        best_eid = None  # 最近边 id
        best_dist = float("inf")  # 最近距离

        for e in self._graph["edges"]:
            src = nodes.get(e["src"])
            dst = nodes.get(e["dst"])
            if not src or not dst:
                continue

            if e["src"] == e["dst"]:
                x0w = src["x"] + _NODE_W
                y0w = src["y"] + _NODE_H // 2
                x3w = src["x"] + _NODE_W // 2
                y3w = src["y"]
                pad = _NODE_W + 80
                cp1xw, cp1yw = x0w + pad, y0w
                cp2xw, cp2yw = x0w + pad, y3w - pad
                for i in range(41):
                    t = i / 40
                    bxw = ((1 - t) ** 3 * x0w + 3 * (1 - t) ** 2 * t * cp1xw
                           + 3 * (1 - t) * t ** 2 * cp2xw + t ** 3 * x3w)
                    byw = ((1 - t) ** 3 * y0w + 3 * (1 - t) ** 2 * t * cp1yw
                           + 3 * (1 - t) * t ** 2 * cp2yw + t ** 3 * y3w)
                    d = ((wx - bxw) ** 2 + (wy - byw) ** 2) ** 0.5
                    if d < best_dist:
                        best_dist = d
                        best_eid = e["id"]
            else:
                cx1w = src["x"] + _NODE_W // 2
                cy1w = src["y"] + _NODE_H // 2
                cx2w = dst["x"] + _NODE_W // 2
                cy2w = dst["y"] + _NODE_H // 2
                curv = 0.22 if (e["src"], e["dst"]) in has_reverse else 0.0
                cpxw, cpyw = _edge_ctrl(cx1w, cy1w, cx2w, cy2w, curv)
                pts_w = _bezier_points(cx1w, cy1w, cpxw, cpyw, cx2w, cy2w, steps=30)
                for i in range(0, len(pts_w) - 2, 2):
                    d = ((wx - pts_w[i]) ** 2 + (wy - pts_w[i + 1]) ** 2) ** 0.5
                    if d < best_dist:
                        best_dist = d
                        best_eid = e["id"]

        return best_eid if best_dist <= tol_w else None

    # ----- 事件 -----
    def _add_edge_between(self, src_id, dst_id):
        """在两节点间新建边，id 取已有最大值+1"""
        existing_ids = {
            int(ed["id"][1:]) for ed in self._graph["edges"]
            if ed["id"].startswith("e") and ed["id"][1:].isdigit()
        }
        edge_num = (max(existing_ids) + 1) if existing_ids else 1
        edge_id = f"e{edge_num}"
        self._graph["edges"].append({
            "id": edge_id, "src": src_id, "dst": dst_id,
            "label": "", "desc": "",
        })
        if self._on_status:
            self._on_status(f"已添加连线：{src_id} → {dst_id}")

    # 替换 _GraphCanvas._on_press
    def _on_press(self, e):
        self._hide_tip()

        # 连线模式（工具栏触发）
        if self._edge_src is not None:
            nid = self._hit_node(e.x, e.y)
            if not nid:
                return
            if self._edge_src == "":
                self._edge_src = nid
                self.redraw()
                if self._on_status:
                    self._on_status("连线模式：点击终点节点…（右键取消）")
            else:
                self._add_edge_between(self._edge_src, nid)
                self._cancel_edge_mode()
            return

        nid = self._hit_node(e.x, e.y)
        if nid:
            # 已选中节点时点击另一个节点 → 快捷连线
            if (self._selected and
                    self._selected != nid and
                    any(n["id"] == self._selected for n in self._graph["nodes"])):
                self._add_edge_between(self._selected, nid)
                self._selected = None
                self.redraw()
                return
            self._selected = nid
            self._drag_data = {"id": nid, "ox": e.x, "oy": e.y}
            self.redraw()
            return

        eid = self._hit_edge(e.x, e.y)
        if eid:
            self._selected = eid
            self._drag_data = {}
            self.redraw()
            return

        # 点击空白：取消选中 + 开始平移
        self._selected = None
        self._drag_data = {"pan_ox": e.x, "pan_oy": e.y}
        self.redraw()

    def _on_drag(self, e):
        nid = self._drag_data.get("id")
        if not nid:
            # 背景平移（左键拖背景）
            if "pan_ox" in self._drag_data:
                self._offset_x += e.x - self._drag_data["pan_ox"]
                self._offset_y += e.y - self._drag_data["pan_oy"]
                self._drag_data["pan_ox"] = e.x
                self._drag_data["pan_oy"] = e.y
                self.redraw()
            return
        node = next((n for n in self._graph["nodes"] if n["id"] == nid), None)
        if not node:
            return
        # 画布坐标差转世界坐标差
        dwx = (e.x - self._drag_data["ox"]) / self._scale
        dwy = (e.y - self._drag_data["oy"]) / self._scale
        node["x"] += dwx
        node["y"] += dwy
        self._drag_data["ox"] = e.x
        self._drag_data["oy"] = e.y
        self.redraw()

    def _on_release(self, e):
        self._drag_data = {}

    def _on_double(self, e):
        """双击节点/边弹出编辑对话框"""
        if self._edge_src is not None:
            return
        self._hide_tip()
        nid = self._hit_node(e.x, e.y)
        if nid:
            node = next(n for n in self._graph["nodes"] if n["id"] == nid)
            dlg  = _NodeDialog(self, title="编辑节点",
                               init_label=node.get("label", ""),
                               init_desc=node.get("desc", ""))
            self.wait_window(dlg)
            if dlg.result:
                node["label"], node["desc"] = dlg.result
                self.redraw()
            return
        eid = self._hit_edge(e.x, e.y)
        if eid:
            edge     = next(ed for ed in self._graph["edges"] if ed["id"] == eid)
            node_ids = [n["id"] for n in self._graph["nodes"]]
            dlg      = _EdgeDialog(self, node_ids,
                                   init_src=edge["src"], init_dst=edge["dst"],
                                   init_label=edge.get("label", ""),
                                   init_desc=edge.get("desc", ""))
            self.wait_window(dlg)
            if dlg.result:
                edge["src"], edge["dst"], edge["label"], edge["desc"] = dlg.result
                self.redraw()

    # _GraphCanvas._on_right
    def _on_right(self, e):
        if not getattr(self, '_active', True):
            return  # 无激活工作流，不弹菜单
        if self._edge_src is not None:
            self._cancel_edge_mode()
            return
        menu = tk.Menu(self, tearoff=0)
        nid = self._hit_node(e.x, e.y)
        if nid:
            menu.add_command(label="编辑", command=lambda: self._edit_node_by_id(nid))
            menu.add_command(label="删除", command=lambda: self._delete_node(nid))
            menu.post(e.x_root, e.y_root)
            return
        eid = self._hit_edge(e.x, e.y)
        if eid:
            menu.add_command(label="编辑", command=lambda: self._edit_edge_by_id(eid))
            menu.add_command(label="删除", command=lambda: self._delete_edge(eid))
            menu.post(e.x_root, e.y_root)
            return
        menu.add_command(label="新建节点", command=lambda: self._new_node_at(e.x, e.y))
        menu.post(e.x_root, e.y_root)

    def _delete_node(self, nid):
        self._graph["nodes"] = [n for n in self._graph["nodes"] if n["id"] != nid]
        self._graph["edges"] = [ed for ed in self._graph["edges"]
                                if ed["src"] != nid and ed["dst"] != nid]
        if self._selected == nid:
            self._selected = None
        self.redraw()

    def _delete_edge(self, eid):
        self._graph["edges"] = [ed for ed in self._graph["edges"] if ed["id"] != eid]
        if self._selected == eid:
            self._selected = None
        self.redraw()

    def _edit_node_by_id(self, nid):
        node = next((n for n in self._graph["nodes"] if n["id"] == nid), None)
        if not node:
            return
        dlg = _NodeDialog(self, title="编辑节点",
                          init_label=node.get("label", ""),
                          init_desc=node.get("desc", ""))
        self.wait_window(dlg)
        if dlg.result:
            node["label"], node["desc"] = dlg.result
            self.redraw()

    def _edit_edge_by_id(self, eid):
        edge     = next((ed for ed in self._graph["edges"] if ed["id"] == eid), None)
        if not edge:
            return
        node_ids = [n["id"] for n in self._graph["nodes"]]
        dlg      = _EdgeDialog(self, node_ids,
                               init_src=edge["src"], init_dst=edge["dst"],
                               init_label=edge.get("label", ""),
                               init_desc=edge.get("desc", ""))
        self.wait_window(dlg)
        if dlg.result:
            edge["src"], edge["dst"], edge["label"], edge["desc"] = dlg.result
            self.redraw()

    def _new_node_at(self, cx, cy):
        """在画布坐标处新建节点，转换为世界坐标存储"""
        wx, wy = self._to_world(cx, cy)
        node_id = f"n{len(self._graph['nodes']) + 1}"
        self._graph["nodes"].append({
            "id": node_id, "label": "新建节点", "desc": "",
            "x": wx - _NODE_W // 2, "y": wy - _NODE_H // 2,
        })
        self.redraw()
        if self._on_status:
            self._on_status(f"已添加节点：{node_id}")


# ----- 项目栏 -----

class _ProjectPanel(ttk.Frame):
    """左侧项目栏；管理已打开/新建的工作流列表"""

    def __init__(self, parent, on_switch, on_close_item, on_rename, on_new):
        super().__init__(parent, width=160)
        self.pack_propagate(False)
        self._on_switch = on_switch  # 切换回调
        self._on_close_item = on_close_item  # 移除回调
        self._on_rename = on_rename  # 重命名回调
        self._on_new = on_new  # 新建回调
        self._items = []  # (name, key) 列表
        self._build_ui()

    def _build_ui(self):
        ttk.Label(self, text="工作流列表", font=("", 9, "bold")).pack(anchor="w", padx=4, pady=(4, 2))
        self._lb = tk.Listbox(self, selectmode="browse", font=("", 9),
                              activestyle="none", relief="flat")
        self._lb.pack(fill="both", expand=True, padx=2)
        self._lb.bind("<Double-Button-1>", self._on_double)
        self._lb.bind("<Button-3>", self._on_right)

    def refresh(self, items, active_key=None):
        """items: list of (display_name, key)"""
        self._items = items
        self._lb.delete(0, "end")
        for name, key in items:
            self._lb.insert("end", name)
        # 高亮当前激活项
        if active_key is not None:
            for i, (_, k) in enumerate(items):
                if k == active_key:
                    self._lb.selection_set(i)
                    self._lb.see(i)
                    break

    def _on_double(self, e):
        idx = self._lb.nearest(e.y)
        if 0 <= idx < len(self._items):
            self._on_switch(self._items[idx][1])

    # _ProjectPanel._on_right
    def _on_right(self, e):
        idx = self._lb.nearest(e.y)
        menu = tk.Menu(self, tearoff=0)
        # 点在空白处（nearest 可能返回最近行，需判断是否真的在行内）
        if not self._items or not (0 <= idx < len(self._items)):
            menu.add_command(label="新建工作流", command=self._on_new)
            menu.post(e.x_root, e.y_root)
            return
        # 判断鼠标是否真的在某一行上（listbox 行高约 20px）
        bbox = self._lb.bbox(idx)
        if not bbox or not (bbox[1] <= e.y <= bbox[1] + bbox[3]):
            menu.add_command(label="新建工作流", command=self._on_new)
            menu.post(e.x_root, e.y_root)
            return
        key = self._items[idx][1]
        menu.add_command(label="切换到此", command=lambda: self._on_switch(key))
        menu.add_command(label="重命名", command=lambda: self._on_rename(key))
        menu.add_command(label="从列表移除", command=lambda: self._on_close_item(key))
        menu.post(e.x_root, e.y_root)


# ----- 主窗口 -----

class WorkflowEditor:
    """工作流编辑器窗口；支持多工作流管理、图形编辑、导出为便签"""

    def __init__(self, root, note_mgr=None):
        self._root     = root
        self._note_mgr = note_mgr   # 导出目标 NoteManager
        self._win      = None
        self._canvas   = None

        # 多工作流管理
        self._wf_list    = []        # [(display_name, key, graph, path), ...]
        self._active_key = None      # 当前激活的 key
        self._key_counter = 0

    # ----- 内部：工作流项管理 -----

    def _new_key(self):
        self._key_counter += 1
        return f"wf_{self._key_counter}"

    def _active_item(self):
        return next((item for item in self._wf_list if item[0] == self._active_key), None)

    def _get_item(self, key):
        return next((item for item in self._wf_list if item[0] == key), None)

    def _add_wf(self, name, graph, path=None):
        """添加一个工作流到列表并切换"""
        key = self._new_key()
        self._wf_list.append({"key": key, "name": name, "graph": graph, "path": path})
        self._switch_to(key)

    def _switch_to(self, key):
        self._active_key = key
        item = next((w for w in self._wf_list if w["key"] == key), None)
        if not item:
            return
        if not self._canvas:
            return
        self._canvas._graph = item["graph"]
        self._canvas._active = True  # 有工作流，启用编辑
        self._canvas._selected = None
        if self._canvas._edge_src is not None:
            self._canvas._cancel_edge_mode()
        self._canvas.redraw()
        self._win.title(f"工作流编辑器 — {item['name'] or '未命名'}")
        self._refresh_panel()

    def _refresh_panel(self):
        items = [(w["name"] or "未命名", w["key"]) for w in self._wf_list]
        self._proj_panel.refresh(items, self._active_key)

    # ----- 窗口生命周期 -----

    def open(self):
        if self._win and self._win.winfo_exists():
            self._win.lift()
            return
        self._win = tk.Toplevel(self._root)
        self._win.title("工作流编辑器")
        self._win.geometry("1060x640")
        self._win.attributes("-topmost", True)
        self._win.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_ui()
        if self._wf_list and self._active_key:
            self._switch_to(self._active_key)

    def _on_close(self):
        """关闭窗口；停止动画、销毁残留浮窗"""
        if self._canvas:
            self._canvas._stop_anim()
            self._canvas._hide_tip()
        self._win.destroy()
        self._win = None
        self._canvas = None
        self._proj_panel = None

    def _build_ui(self):
        self._build_menubar()
        self._build_toolbar()
        self._build_body()
        self._build_statusbar()

    # ----- 菜单栏 -----

    def _build_menubar(self):
        menubar = tk.Menu(self._win)
        fm = tk.Menu(menubar, tearoff=0)
        fm.add_command(label="新建", command=self._new)
        fm.add_command(label="打开", command=self._open)
        fm.add_command(label="保存", command=self._save)
        fm.add_command(label="另存为", command=self._save_as)
        fm.add_separator()
        fm.add_command(label="导出为便签", command=self._export_to_note)
        fm.add_command(label="导出图像", command=self._export_to_image)
        menubar.add_cascade(label="文件", menu=fm)
        self._win.config(menu=menubar)

    # ----- 工具栏 -----

    def _build_toolbar(self):
        bar = ttk.Frame(self._win)
        bar.pack(fill="x", padx=4, pady=2)
        for text, cmd in [
            ("添加节点", self._add_node),
            ("添加连线", self._add_edge),
            ("导出为便签", self._export_to_note),
            ("Home", self._view_home),
            ("缩小", self._view_zoom_out),
            ("放大", self._view_zoom_in),
        ]:
            ttk.Button(bar, text=text, command=cmd).pack(side="left", padx=2)

    # ----- 主体（左侧项目栏 + 右侧画布） -----

    def _build_body(self):
        body = ttk.Frame(self._win)
        body.pack(fill="both", expand=True, padx=4, pady=4)

        self._proj_panel = _ProjectPanel(body,
                                         on_switch=self._switch_to,
                                         on_close_item=self._remove_wf,
                                         on_rename=self._rename_wf,
                                         on_new=self._new)
        self._proj_panel.pack(side="left", fill="y", padx=(0, 4))

        self._canvas = _GraphCanvas(body, _empty_graph(),
                                    on_status=self._set_status,
                                    toplevel=self._win)
        self._canvas.pack(side="left", fill="both", expand=True)
        self._canvas.redraw()

    # ----- 状态栏 -----

    def _build_statusbar(self):
        self._status_var = tk.StringVar(value="就绪  |  双击节点/边编辑，右键删除")
        ttk.Label(self._win, textvariable=self._status_var,
                  anchor="w", relief="sunken").pack(fill="x", side="bottom")

    def _set_status(self, msg):
        self._status_var.set(msg)

    # ----- 项目列表操作 -----

    def _remove_wf(self, key):
        self._wf_list = [w for w in self._wf_list if w["key"] != key]
        if self._active_key == key:
            self._active_key = self._wf_list[0]["key"] if self._wf_list else None
            if self._active_key:
                self._switch_to(self._active_key)
            else:
                self._clear_canvas()
        self._refresh_panel()

    def _rename_wf(self, key):
        """弹框修改工作流名称，同步标题栏和面板"""
        from tkinter import simpledialog
        item = next((w for w in self._wf_list if w["key"] == key), None)
        if not item:
            return
        new_name = simpledialog.askstring(
            "重命名", "新名称：", initialvalue=item["name"], parent=self._win)
        if not new_name or new_name == item["name"]:
            return
        item["name"] = new_name
        if self._active_key == key and self._win:
            self._win.title(f"工作流编辑器 — {new_name}")
        self._refresh_panel()

    def _clear_canvas(self):
        """列表为空时清空画布并重置标题"""
        self._canvas._graph = _empty_graph()
        self._canvas._selected = None
        self._canvas._active = False  # 无工作流，禁用编辑
        if self._canvas._edge_src is not None:
            self._canvas._cancel_edge_mode()
        self._canvas.redraw()
        self._win.title("工作流编辑器")
        self._set_status("就绪  |  双击节点/边编辑，右键删除")

    # ----- 文件操作 -----

    def _new(self):
        self._add_wf("未命名", _empty_graph())
        self._set_status("已新建")

    def _open(self):
        path = filedialog.askopenfilename(
            title="打开工作流",
            initialdir=WORKFLOW_DIR,
            filetypes=[("JSON 文件", "*.json")],
            parent=self._win,
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                graph = json.load(f)
            name = os.path.splitext(os.path.basename(path))[0]
            self._add_wf(name, graph, path=path)
            self._set_status(f"已打开：{name}")
        except Exception as ex:
            messagebox.showerror("打开失败", str(ex), parent=self._win)
        finally:
            self._win.lift()

    def _current_graph(self):
        item = next((w for w in self._wf_list if w["key"] == self._active_key), None)
        return item

    def _save(self):
        item = self._current_graph()
        if not item:
            return
        if item["path"]:
            self._write(item["path"], item["graph"])
        else:
            self._save_as()

    def _save_as(self):
        item = self._current_graph()
        if not item:
            return
        path = filedialog.asksaveasfilename(
            title="保存工作流",
            initialdir=WORKFLOW_DIR,
            defaultextension=".json",
            filetypes=[("JSON 文件", "*.json")],
            parent=self._win,  # 绑定父窗口，对话框关闭后焦点归还给 _win
        )
        if not path:
            return
        item["path"] = path
        item["name"] = os.path.splitext(os.path.basename(path))[0]
        self._write(path, item["graph"])
        self._win.title(f"工作流编辑器 — {item['name']}")
        self._win.lift()  # 对话框关闭后主动提升
        self._refresh_panel()

    def _write(self, path, graph):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(graph, f, ensure_ascii=False, indent=2)
            self._set_status(f"已保存：{os.path.basename(path)}")
        except Exception as ex:
            messagebox.showerror("保存失败", str(ex), parent=self._win)

    # ----- 编辑操作 -----

    def _add_node(self):
        item = self._current_graph()
        if not item:
            return
        graph   = item["graph"]
        node_id = f"n{len(graph['nodes']) + 1}"
        offset  = len(graph["nodes"]) * 20
        graph["nodes"].append({
            "id": node_id, "label": "新建节点", "desc": "",
            "x": 80 + offset, "y": 80 + offset,
        })
        self._canvas.redraw()
        self._set_status(f"已添加节点：{node_id}")

    def _add_edge(self):
        item = self._current_graph()
        if not item or not item["graph"]["nodes"]:
            messagebox.showinfo("提示", "至少需要一个节点才能添加连线", parent=self._win)
            return
        self._canvas.start_edge_mode()
        self._set_status("连线模式：点击起点节点…")

    # ----- 导出 -----

    def _export_to_note(self):
        """将当前图转为文字，创建新便签；标题和首行均显示工作流名"""
        if self._note_mgr is None:
            messagebox.showwarning("无法导出", "未绑定便签管理器", parent=self._win)
            return
        item = self._current_graph()
        if not item:
            return
        title = item["name"] or "工作流导出"
        text = f"【工作流：{title}】\n" + graph_to_text(item["graph"])
        self._note_mgr.new_note()
        last_id = list(self._note_mgr.notes.keys())[-1]
        win = self._note_mgr.notes[last_id]
        win.title_var.set(title)
        win.text.insert("1.0", text)
        win.toplevel.deiconify()
        win.toplevel.lift()
        self._set_status(f"已导出为便签：{title}")

    def _export_to_image(self):
        """弹出保存对话框，默认目录为 WORKFLOW_DIR，居中渲染后保存 PNG"""
        item = self._current_graph()
        if not item:
            return
        c = self._canvas
        c.reset_view()
        c.update_idletasks()

        name = (item["name"] or "workflow").replace("/", "_").replace("\\", "_")
        path = filedialog.asksaveasfilename(
            title="导出图像",
            initialdir=WORKFLOW_DIR,
            initialfile=f"{name}.png",
            defaultextension=".png",
            filetypes=[("PNG 图像", "*.png"), ("JPEG 图像", "*.jpg")],
            parent=self._win,
        )
        if not path:
            self._win.lift()
            return

        img = render_graph_to_image(
            item["graph"],
            width=c.winfo_width() or 1200,
            height=c.winfo_height() or 800,
            scale=c._scale,
            offset_x=c._offset_x,
            offset_y=c._offset_y,
        )
        try:
            img.save(path)
            self._set_status(f"已导出图像：{path}")
        except Exception as ex:
            messagebox.showerror("导出失败", str(ex), parent=self._win)
        self._win.lift()

    # ----- 视图控制 -----

    def _view_home(self):
        if self._canvas:
            self._canvas.reset_view()

    def _view_zoom_in(self):
        if not self._canvas:
            return
        c = self._canvas
        cx, cy  = c.winfo_width() / 2, c.winfo_height() / 2
        wx, wy  = c._to_world(cx, cy)
        c._scale = min(c._scale * 1.2, 5.0)
        c._offset_x = cx - wx * c._scale
        c._offset_y = cy - wy * c._scale
        c.redraw()

    def _view_zoom_out(self):
        if not self._canvas:
            return
        c = self._canvas
        cx, cy  = c.winfo_width() / 2, c.winfo_height() / 2
        wx, wy  = c._to_world(cx, cy)
        c._scale = max(c._scale / 1.2, 0.1)
        c._offset_x = cx - wx * c._scale
        c._offset_y = cy - wy * c._scale
        c.redraw()
