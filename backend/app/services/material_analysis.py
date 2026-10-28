from __future__ import annotations

from pathlib import Path

from app.services.media_preprocessor import MediaPreprocessor
from app.services.openai_analysis import AnalysisProvider, MaterialAnalysisResult


TRANSCRIPT_DIRECT_LIMIT = 24_000
TRANSCRIPT_CHUNK_SIZE = 12_000


class MaterialAnalyzer:
    def __init__(self, provider: AnalysisProvider, preprocessor: MediaPreprocessor) -> None:
        self.provider = provider
        self.preprocessor = preprocessor

    async def analyze_file(
        self,
        *,
        source: Path,
        media_type: str,
        title: str,
        memo: str | None,
    ) -> MaterialAnalysisResult:
        with self.preprocessor.prepare(source, media_type) as prepared:
            transcripts = [
                text
                for audio_path in prepared.audio_paths
                if (text := await self.provider.transcribe(audio_path))
            ]
            transcript = "\n\n".join(transcripts)
            if len(transcript) > TRANSCRIPT_DIRECT_LIMIT:
                summaries = []
                for start in range(0, len(transcript), TRANSCRIPT_CHUNK_SIZE):
                    summaries.append(
                        await self.provider.summarize_transcript(
                            transcript[start : start + TRANSCRIPT_CHUNK_SIZE]
                        )
                    )
                transcript = "\n\n".join(summaries)

            return await self.provider.analyze(
                title=title,
                memo=memo,
                image_paths=prepared.image_paths,
                transcript=transcript or None,
            )
