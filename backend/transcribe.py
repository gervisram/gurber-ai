import asyncio
from pathlib import Path

from config import AUDIO_EXTENSIONS


async def transcribe_file(path: Path) -> str:
    if path.suffix.lower() not in AUDIO_EXTENSIONS:
        raise ValueError(f"Unsupported audio format: {path.suffix}")

    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, _transcribe_sync, path)
    return result


def _transcribe_sync(path: Path) -> str:
    import mlx_whisper  # type: ignore

    output = mlx_whisper.transcribe(str(path), path_or_hf_repo="mlx-community/whisper-large-v3-mlx")
    segments = output.get("segments", [])
    if segments:
        return " ".join(seg["text"].strip() for seg in segments)
    return output.get("text", "").strip()
