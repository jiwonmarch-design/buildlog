from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import imageio_ffmpeg
from PIL import Image, ImageOps, UnidentifiedImageError


IMAGE_MAX_PIXELS = 40_000_000
IMAGE_MAX_EDGE = 1600
VIDEO_FRAME_MAX_EDGE = 960
AUDIO_CHUNK_SECONDS = 30 * 60
AUDIO_MAX_BYTES = 24 * 1024 * 1024
FRAME_POSITIONS = (0.05, 0.23, 0.41, 0.59, 0.77, 0.95)


class MediaPreprocessingError(RuntimeError):
    pass


@dataclass(frozen=True)
class PreparedMedia:
    image_paths: tuple[Path, ...]
    audio_paths: tuple[Path, ...]


class MediaPreprocessor:
    def __init__(self, work_root: Path, *, command_timeout: int = 120) -> None:
        self.work_root = work_root.resolve()
        self.command_timeout = command_timeout
        self.ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    def ensure_work_root(self) -> None:
        self.work_root.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def prepare(self, source: Path, media_type: str):
        self.ensure_work_root()
        temp_dir = Path(tempfile.mkdtemp(prefix="material-", dir=self.work_root))
        try:
            if media_type.startswith("image/"):
                prepared = PreparedMedia(
                    image_paths=(self._prepare_image(source, temp_dir / "image.jpg"),),
                    audio_paths=(),
                )
            elif media_type == "video/mp4":
                prepared = self._prepare_video(source, temp_dir)
            else:
                raise MediaPreprocessingError("unsupported_media")
            yield prepared
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    @staticmethod
    def _prepare_image(source: Path, destination: Path) -> Path:
        try:
            with Image.open(source) as image:
                width, height = image.size
                if width <= 0 or height <= 0 or width * height > IMAGE_MAX_PIXELS:
                    raise MediaPreprocessingError("image_too_large")
                normalized = ImageOps.exif_transpose(image).convert("RGB")
                normalized.thumbnail((IMAGE_MAX_EDGE, IMAGE_MAX_EDGE), Image.Resampling.LANCZOS)
                normalized.save(destination, format="JPEG", quality=85, optimize=True)
        except MediaPreprocessingError:
            raise
        except (UnidentifiedImageError, OSError, ValueError) as error:
            raise MediaPreprocessingError("invalid_image") from error
        return destination

    def _run(self, arguments: list[str], *, allow_failure: bool = False) -> subprocess.CompletedProcess[str]:
        try:
            completed = subprocess.run(
                [self.ffmpeg_exe, "-hide_banner", "-nostdin", *arguments],
                capture_output=True,
                text=True,
                timeout=self.command_timeout,
                check=False,
                shell=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise MediaPreprocessingError("ffmpeg_unavailable") from error
        if completed.returncode != 0 and not allow_failure:
            raise MediaPreprocessingError("invalid_video")
        return completed

    def _video_duration(self, source: Path) -> float:
        completed = self._run(["-i", str(source), "-f", "null", "-"], allow_failure=True)
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", completed.stderr)
        if match is None:
            raise MediaPreprocessingError("invalid_video")
        hours, minutes, seconds = match.groups()
        duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        if duration <= 0:
            raise MediaPreprocessingError("invalid_video")
        return duration

    def _prepare_video(self, source: Path, temp_dir: Path) -> PreparedMedia:
        duration = self._video_duration(source)
        frame_paths: list[Path] = []
        for index, position in enumerate(FRAME_POSITIONS):
            destination = temp_dir / f"frame-{index}.jpg"
            completed = self._run(
                [
                    "-ss",
                    f"{max(0.0, duration * position):.3f}",
                    "-i",
                    str(source),
                    "-frames:v",
                    "1",
                    "-vf",
                    f"scale={VIDEO_FRAME_MAX_EDGE}:{VIDEO_FRAME_MAX_EDGE}:force_original_aspect_ratio=decrease",
                    "-q:v",
                    "4",
                    "-y",
                    str(destination),
                ],
                allow_failure=True,
            )
            if completed.returncode == 0 and destination.is_file() and destination.stat().st_size:
                frame_paths.append(destination)
        if not frame_paths:
            raise MediaPreprocessingError("video_frames_unavailable")

        audio_paths: list[Path] = []
        chunk_start = 0.0
        chunk_index = 0
        while chunk_start < duration:
            destination = temp_dir / f"audio-{chunk_index}.mp3"
            completed = self._run(
                [
                    "-ss",
                    f"{chunk_start:.3f}",
                    "-t",
                    str(AUDIO_CHUNK_SECONDS),
                    "-i",
                    str(source),
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-b:a",
                    "32k",
                    "-y",
                    str(destination),
                ],
                allow_failure=True,
            )
            if completed.returncode == 0 and destination.is_file() and destination.stat().st_size:
                if destination.stat().st_size >= AUDIO_MAX_BYTES:
                    raise MediaPreprocessingError("audio_chunk_too_large")
                audio_paths.append(destination)
            chunk_start += AUDIO_CHUNK_SECONDS
            chunk_index += 1

        return PreparedMedia(image_paths=tuple(frame_paths), audio_paths=tuple(audio_paths))
