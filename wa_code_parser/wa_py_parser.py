# wa_code_parser/wa_py_parser.py
import ast


def parse_py_structure(source):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []

    result = []

    def get_body_range(node):
        body = node.body
        start_node = body[0] if body else None
        if (start_node and isinstance(start_node, ast.Expr)
                and isinstance(start_node.value, ast.Constant)
                and isinstance(start_node.value.value, str)):
            if len(body) > 1:
                start_node = body[1]
            else:
                return None, None
        if start_node is None:
            return None, None
        return start_node.lineno - 1, node.end_lineno

    def visit(node, parent_key=None):
        if isinstance(node, ast.ClassDef):
            key = f"{parent_key}.{node.name}" if parent_key else node.name
            bs, be = get_body_range(node)
            result.append({
                "key": key, "label": f"class {node.name}",
                "parent": parent_key,
                "body_start": bs, "body_end": be,
                "indent": node.col_offset,
                "kind": "class",
            })
            for child in ast.iter_child_nodes(node):
                visit(child, key)

        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            key = f"{parent_key}.{node.name}" if parent_key else node.name
            bs, be = get_body_range(node)
            result.append({
                "key": key, "label": f"def {node.name}",
                "parent": parent_key,
                "body_start": bs, "body_end": be,
                "indent": node.col_offset,
                "kind": "func",
            })

        elif parent_key is None:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                lineno = node.lineno - 1
                key = f"__import__:{lineno}"
                src_line = source.splitlines()[lineno].rstrip()
                result.append({
                    "key": key, "label": src_line,
                    "parent": None,
                    "body_start": lineno, "body_end": lineno + 1,
                    "indent": 0, "kind": "line",
                })
            elif isinstance(node, ast.Assign):
                lineno = node.lineno - 1
                key = f"__var__:{lineno}"
                src_line = source.splitlines()[lineno].rstrip()
                result.append({
                    "key": key, "label": src_line,
                    "parent": None,
                    "body_start": lineno, "body_end": node.end_lineno,
                    "indent": 0, "kind": "line",
                })

    for node in ast.iter_child_nodes(tree):
        visit(node)

    return result


def collapse_content(lines, structure, collapsed_set):
    if not collapsed_set:
        return "".join(lines)

    skip_ranges = []
    for item in structure:
        if item["key"] in collapsed_set and item["body_start"] is not None:
            skip_ranges.append((item["body_start"], item["body_end"],
                                item["indent"], item.get("kind", "func")))

    skip_ranges.sort()
    merged = []
    for s, e, ind, kind in skip_ranges:
        if merged and s < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e), merged[-1][2], merged[-1][3])
        else:
            merged.append([s, e, ind, kind])

    result = []
    i = 0
    for s, e, ind, kind in merged:
        result.extend(lines[i:s])
        if kind != "line":
            result.append(" " * ind + "    ...\n")
        i = e
    result.extend(lines[i:])
    return "".join(result)


# ── 注册信息 ──────────────────────────────────────────────────
PARSER_INFO = {
    "exts": [".py"],
    "parse": parse_py_structure,
    "collapse": collapse_content,
    "fold_kind": "func",           # 快捷折叠/展开针对的 kind
    "fold_label": "全部函数折叠",
    "unfold_label": "全部函数展开",
}
