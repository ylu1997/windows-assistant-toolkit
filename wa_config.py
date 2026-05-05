# wa_config.py
import os

DATA_DIR = "desktop_assistant_data"
os.makedirs(DATA_DIR, exist_ok=True)
PROMPT_LIB_FILE   = os.path.join(DATA_DIR, "prompt_library.json")
NOTES_DEFAULT_FILE = os.path.join(DATA_DIR, "notes.json")
SESSION_DIR       = os.path.join(DATA_DIR, "sessions")
WORKFLOW_DIR = os.path.join(os.path.abspath(DATA_DIR), "workflows")  # 工作流存储目录
os.makedirs(SESSION_DIR, exist_ok=True)
os.makedirs(WORKFLOW_DIR, exist_ok=True)

DEFAULT_FONT_SIZE = 11
PREVIEW_LEN = 24

CROSSHAIR_SIZE  = 50
TRANSPARENT_KEY = "#010203"
OVERLAY_BG      = "#010204"

EXT_LANG = {
    ".py": "python", ".js": "javascript", ".ts": "typescript",
    ".java": "java", ".cpp": "cpp", ".c": "c", ".cs": "csharp",
    ".go": "go", ".rs": "rust", ".rb": "ruby", ".php": "php",
    ".html": "html", ".css": "css", ".sh": "bash", ".md": "markdown",
}
