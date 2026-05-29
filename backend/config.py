from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "backend" / "data"
CHROMA_DIR = DATA_DIR / "chroma_db"
CHAT_DB_PATH = DATA_DIR / "chat_history.db"
SETTINGS_PATH = DATA_DIR / "settings.json"

OLLAMA_BASE_URL = "http://localhost:11434"
LLM_MODEL = "qwen3:8b"
EMBED_MODEL = "nomic-embed-text"

CHUNK_SIZE = 512     # approximate tokens
CHUNK_OVERLAP = 50   # approximate tokens
CHARS_PER_TOKEN = 4  # used for character-based splitting

TOP_K_RESULTS = 5

SUPPORTED_EXTENSIONS = {".pdf", ".md", ".txt", ".docx", ".mp3", ".mp4", ".m4a", ".wav"}
AUDIO_EXTENSIONS = {".mp3", ".mp4", ".m4a", ".wav"}

MIN_FILE_SIZE_BYTES = 1024  # skip files under 1 KB

CHROMA_COLLECTION = "second_brain"

DEFAULT_WATCHED_FOLDERS: list[Path] = [
    Path.home() / "Documents",
    Path.home() / "Downloads",
    Path.home() / "Desktop",
]
