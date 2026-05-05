# wa_code_parser/wa_md_parser.py
import re


def parse_md_structure(source):
    lines = source.splitlines(keepends=True)
    headings = []
    for i, line in enumerate(lines):
        m = re.match(r'^(#{1,6})\s+(.*)', line)
        if m:
            level = len(m.group(1))
            title = m.group(2).rstrip()
            headings.append({"lineno": i, "level": level, "title": title})

    result = []
    for idx, h in enumerate(headings):
        body_start = h["lineno"] + 1
        body_end = headings[idx + 1]["lineno"] if idx + 1 < len(headings) else len(lines)

        parent_key = None
        for prev in reversed(headings[:idx]):
            if prev["level"] < h["level"]:
                parent_key = f"h{prev['level']}:{prev['lineno']}:{prev['title']}"
                break

        key = f"h{h['level']}:{h['lineno']}:{h['title']}"
        result.append({
            "key": key,
            "label": "#" * h["level"] + " " + h["title"],
            "parent": parent_key,
            "body_start": body_start,
            "body_end": body_end,
            "indent": (h["level"] - 1) * 4,
            "kind": "heading",
        })

    return result


def collapse_md_content(lines, structure, collapsed_set):
    if not collapsed_set:
        return "".join(lines)

    skip_ranges = []
    for item in structure:
        if item["key"] in collapsed_set:
            skip_ranges.append((item["body_start"], item["body_end"]))

    skip_ranges.sort()
    merged = []
    for s, e in skip_ranges:
        if merged and s < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append([s, e])

    result = []
    i = 0
    for s, e in merged:
        result.extend(lines[i:s])
        i = e
    result.extend(lines[i:])
    return "".join(result)


# ── 注册信息 ──────────────────────────────────────────────────
PARSER_INFO = {
    "exts": [".md"],
    "parse": parse_md_structure,
    "collapse": collapse_md_content,
    "fold_kind": "heading",
    "fold_label": "全部标题折叠",
    "unfold_label": "全部标题展开",
}
