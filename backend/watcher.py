import asyncio
import logging
import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from config import MIN_FILE_SIZE_BYTES, PROJECT_ROOT, SUPPORTED_EXTENSIONS

logger = logging.getLogger(__name__)


class _Handler(FileSystemEventHandler):
    def __init__(self, collection, loop: asyncio.AbstractEventLoop) -> None:
        self._collection = collection
        self._loop = loop
        self._debounce: dict[str, float] = {}
        self._debounce_seconds = 2.0

    def _should_process(self, path: Path) -> bool:
        if path.name.startswith("."):
            return False
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            return False
        try:
            if path.stat().st_size < MIN_FILE_SIZE_BYTES:
                return False
        except OSError:
            return False
        # exclude the project directory itself
        try:
            path.relative_to(PROJECT_ROOT)
            return False
        except ValueError:
            pass
        return True

    def _schedule_ingest(self, path: Path) -> None:
        now = time.monotonic()
        key = str(path)
        last = self._debounce.get(key, 0)
        if now - last < self._debounce_seconds:
            return
        self._debounce[key] = now
        asyncio.run_coroutine_threadsafe(self._ingest(path), self._loop)

    async def _ingest(self, path: Path) -> None:
        from ingest import ingest_file

        try:
            result = await ingest_file(path, self._collection)
            if result.skipped:
                logger.debug("Skipped %s: %s", path.name, result.error)
            else:
                logger.info("Ingested %s (%d chunks, %.1fs)", path.name, result.chunk_count, result.elapsed_seconds)
        except Exception:
            logger.exception("Watcher ingest failed for %s", path)

    def on_created(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        path = Path(str(event.src_path))
        if self._should_process(path):
            self._schedule_ingest(path)

    def on_modified(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        path = Path(str(event.src_path))
        if self._should_process(path):
            self._schedule_ingest(path)


class SecondBrainWatcher:
    def __init__(self) -> None:
        self._observer: Observer | None = None
        self._collection = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._watched_folders: list[Path] = []

    def start(self, watched_folders: list[Path], collection, loop: asyncio.AbstractEventLoop) -> None:
        self._collection = collection
        self._loop = loop
        self._watched_folders = watched_folders
        self._restart_observer()

    def update_folders(self, watched_folders: list[Path]) -> None:
        self._watched_folders = watched_folders
        self._restart_observer()

    def stop(self) -> None:
        if self._observer and self._observer.is_alive():
            self._observer.stop()
            self._observer.join()
            self._observer = None
            logger.info("File watcher stopped")

    def _restart_observer(self) -> None:
        self.stop()
        if not self._watched_folders or self._collection is None:
            return

        handler = _Handler(self._collection, self._loop)  # type: ignore[arg-type]
        observer = Observer()
        for folder in self._watched_folders:
            folder = folder.expanduser().resolve()
            if folder.exists():
                observer.schedule(handler, str(folder), recursive=True)
                logger.info("Watching %s", folder)
            else:
                logger.warning("Watched folder does not exist: %s", folder)
        observer.start()
        self._observer = observer
        logger.info("File watcher started on %d folder(s)", len(self._watched_folders))


watcher = SecondBrainWatcher()
