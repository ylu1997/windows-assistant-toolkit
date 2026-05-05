# windows-assistant-toolkit

A desktop prompt-assembly tool built with Python/Tkinter. It helps you compose structured prompts from reusable instructions, notes, and code files, then paste them directly into any target application.

---

## Quick Start

```bash
pip install pyautogui websockets pillow
python wa_app.py
```

---

## Core Concepts

The tool assembles a final prompt from three independent blocks:

```
── Instruction Block ──   (from Prompt Library)
── User Request Block ──  (from Main Editor + Notes)
── Code/File Block ──     (from Code Importer)
```

Only enabled, checked items contribute to the merged output.

---

## Features

### 1. Prompt Library (`wa_prompt_lib.py`)
- Stores reusable instruction snippets in a JSON file, organized in a **folder tree**.
- Check individual items or entire folders to include them in the merge.
- **Global enable toggle**: the `启用` checkbox at the top disables the entire block (useful for token control). State is saved per session.
- Supports drag-and-drop reordering, duplicate, rename, and multi-level folders.

### 2. Notes / Sticky Notes (`wa_notes.py`)
- Each note is a floating `Toplevel` window you can position anywhere on screen.
- Notes are inserted into the editor as **chips** (colored inline tags). A chip can be individually disabled to skip its content during merge.
- Notes can receive content via **WebSocket** (`wss://` supported) — useful for piping live data from another process.
- Right-click a chip → disable/enable; right-click editor → disable/enable all chips at once.
- To receive text from a phone or external device, start the server in `websocket_part/` — see [`websocket_part/README.md`](websocket_part/README.md) for setup.

### 3. Code Importer (`wa_code_importer.py`)
- Import source files with optional **line range** selection.
- **Function folding**: for `.py` and `.md` files, collapse specific functions/headings to `...`, reducing token usage.
- Temporary snippets can be written inline and saved to file later.
- Files are displayed in a folder tree relative to a configurable **root directory**.

### 4. Anchor & Auto-paste (`wa_anchor.py`)
- A small crosshair overlay you drag to the target input field.
- **"Paste to Anchor"**: merges content, copies to clipboard, clicks the anchor position, and pastes — all in one button.
- Optional: auto-press `Enter` after paste (right-click the button to toggle).

### 5. Session Management (`wa_session.py`)
- Full UI state (notes, editor content, checked items, anchor position, etc.) is saved to a `.json` file.
- Supports **multiple tabs** — switch between sessions without losing state.
- Last opened sessions are cached and offered for restore on next launch.

### 6. Workflow Editor (`wa_workflow.py`)
- A node-graph editor for visualizing multi-step workflows.
- Nodes and edges are editable via double-click or right-click.
- Supports pan/zoom, animated flow dots, and export to **note** or **PNG image**.

---

## File Structure

| File | Role |
|---|---|
| `wa_app.py` | Main window, UI assembly, merge logic |
| `wa_prompt_lib.py` | Instruction library panel |
| `wa_notes.py` | Note windows, chips, note list panel |
| `wa_code_importer.py` | File/snippet import panel |
| `wa_session.py` | Session save/restore/tab management |
| `wa_anchor.py` | Crosshair overlay for auto-paste |
| `wa_workflow.py` | Node-graph workflow editor |
| `wa_code_parser/` | AST parsers for `.py` and `.md` folding |
| `wa_config.py` | Paths and global constants |
| `wa_utils.py` | Shared tree/UI utilities |
| `wa_tree_mixin.py` | Drag-and-drop and node resolution mixins |
| `websocket_part/` | WebSocket server for receiving text from phone/external device |

---

## Merge Output Format

```
── Instruction Block ──────────────────
 - [prompt item content]

── User Request Block ──────────────────
[editor text with note content substituted]

── Code/File Block ──────────────────────
======== path/to/file.py ========
```python
[file content, optionally folded]
```
```

---

## Session Data

Sessions are stored in `desktop_assistant_data/sessions/` as JSON. The last opened paths are cached in `.session_cache.json` for auto-restore.
