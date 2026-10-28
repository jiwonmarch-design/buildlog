import asyncio
from pathlib import Path
import subprocess

import imageio_ffmpeg
from PIL import Image
import pytest

from app.services.material_analysis import MaterialAnalyzer
from app.services.media_preprocessor import MediaPreprocessingError, MediaPreprocessor
from app.services.openai_analysis import FakeAnalysisProvider


def create_image(path: Path, *, size: tuple[int, int] = (2400, 1200)) -> None:
    Image.new("RGB", size, (49, 130, 246)).save(path, format="PNG")


def create_video(path: Path) -> None:
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-hide_banner",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x240:d=1",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1",
            "-shortest",
            "-pix_fmt",
            "yuv420p",
            "-y",
            str(path),
        ],
        capture_output=True,
        check=True,
        timeout=30,
    )


def test_image_analysis_resizes_and_cleans_temporary_files(tmp_path: Path) -> None:
    source = tmp_path / "source.png"
    create_image(source)
    work_root = tmp_path / "analysis"
    provider = FakeAnalysisProvider()
    analyzer = MaterialAnalyzer(provider, MediaPreprocessor(work_root))

    result = asyncio.run(
        analyzer.analyze_file(
            source=source,
            media_type="image/png",
            title="화면 캡처",
            memo=None,
        )
    )

    assert result.summary == "테스트 요약"
    assert provider.calls == 1
    assert source.is_file()
    assert list(work_root.iterdir()) == []


def test_invalid_image_is_rejected_and_cleaned(tmp_path: Path) -> None:
    source = tmp_path / "broken.png"
    source.write_bytes(b"not-an-image")
    work_root = tmp_path / "analysis"
    analyzer = MaterialAnalyzer(FakeAnalysisProvider(), MediaPreprocessor(work_root))

    with pytest.raises(MediaPreprocessingError, match="invalid_image"):
        asyncio.run(
            analyzer.analyze_file(
                source=source,
                media_type="image/png",
                title="손상 이미지",
                memo=None,
            )
        )
    assert list(work_root.iterdir()) == []


def test_video_analysis_extracts_frames_and_audio(tmp_path: Path) -> None:
    source = tmp_path / "lesson.mp4"
    create_video(source)
    work_root = tmp_path / "analysis"
    provider = FakeAnalysisProvider()
    analyzer = MaterialAnalyzer(provider, MediaPreprocessor(work_root))

    result = asyncio.run(
        analyzer.analyze_file(
            source=source,
            media_type="video/mp4",
            title="실습 영상",
            memo="짧은 영상",
        )
    )

    assert result.summary == "테스트 요약"
    assert provider.calls == 1
    assert list(work_root.iterdir()) == []
