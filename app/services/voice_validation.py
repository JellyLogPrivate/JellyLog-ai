from __future__ import annotations

import re
import time
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, model_validator

from app.services.voice_analysis_service import VoiceAnalysisError, VoiceAnalysisService
from app.services.voice_methodology import ANALYSIS_VERSION


class ReferenceMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speech_duration_seconds: FiniteFloat | None = Field(default=None, ge=0, le=600)
    long_pause_count: int | None = Field(default=None, ge=0, le=10000)
    long_pause_duration_seconds: FiniteFloat | None = Field(default=None, ge=0, le=600)
    pitch_median_hz: FiniteFloat | None = Field(default=None, ge=50, le=500)
    average_loudness_dbfs: FiniteFloat | None = Field(default=None, ge=-96, le=0)


class ValidationRecording(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._-]+$")
    audio_path: str = Field(min_length=1, max_length=1024)
    audio_kind: Literal["human_recording", "synthetic"]
    reference_transcript: str = Field(default="", max_length=5000)
    hypothesis_transcript: str | None = Field(default=None, max_length=5000)
    reference_metrics: ReferenceMetrics = Field(default_factory=ReferenceMetrics)

    @model_validator(mode="after")
    def require_reference_for_stt(self) -> "ValidationRecording":
        if self.hypothesis_transcript is not None and not self.reference_transcript:
            raise ValueError("전사 오류 비교에는 정답 전사문이 필요합니다.")
        return self


class ValidationManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent_confirmed: bool = False
    recordings: list[ValidationRecording] = Field(min_length=1, max_length=60)

    @model_validator(mode="after")
    def validate_consent_and_ids(self) -> "ValidationManifest":
        if len({sample.id for sample in self.recordings}) != len(self.recordings):
            raise ValueError("검증 ID는 중복될 수 없습니다.")
        if any(sample.audio_kind == "human_recording" for sample in self.recordings) and not self.consent_confirmed:
            raise ValueError("실제 녹음은 제공·로컬 검증 동의를 먼저 확인해야 합니다.")
        return self


def _edit_distance(reference: list[str], hypothesis: list[str]) -> int:
    previous = list(range(len(hypothesis) + 1))
    for index, value in enumerate(reference, 1):
        current = [index]
        for position, other in enumerate(hypothesis, 1):
            current.append(min(current[-1] + 1, previous[position] + 1, previous[position - 1] + (value != other)))
        previous = current
    return previous[-1]


def transcript_errors(reference: str, hypothesis: str) -> dict:
    def normalize(text: str) -> str:
        return " ".join("".join(
            " " if char.isspace() else char for char in unicodedata.normalize("NFKC", text).lower()
            if char.isspace() or not unicodedata.category(char).startswith(("P", "C"))
        ).split())
    reference = normalize(reference)
    hypothesis = normalize(hypothesis)
    words = reference.split()
    characters = list(reference.replace(" ", ""))
    word_errors = _edit_distance(words, hypothesis.split())
    character_errors = _edit_distance(characters, list(hypothesis.replace(" ", "")))
    return {
        "word_error_count": word_errors,
        "reference_word_count": len(words),
        "wer": word_errors / len(words) if words else None,
        "character_error_count": character_errors,
        "reference_character_count": len(characters),
        "cer": character_errors / len(characters) if characters else None,
    }


def validate_recordings(manifest: ValidationManifest, directory: Path, service: VoiceAnalysisService) -> dict:
    results = []
    for sample in manifest.recordings:
        result: dict = {"id": sample.id, "declared_audio_kind": sample.audio_kind}
        started = time.perf_counter()
        try:
            path = (directory / sample.audio_path).resolve()
            if not path.is_file() or path.stat().st_size > 10 * 1024 * 1024:
                raise ValueError("Invalid local audio file")
            source_format = path.suffix.lower().lstrip(".")
            if not re.fullmatch(r"[a-z0-9]{1,12}", source_format):
                raise ValueError("Invalid local audio format")
            with path.open("rb") as audio:
                content = audio.read(10 * 1024 * 1024 + 1)
            if len(content) > 10 * 1024 * 1024:
                raise ValueError("Audio exceeded byte limit")
            analysis = service.analyze(content, source_format, sample.reference_transcript)
            elapsed = time.perf_counter() - started
            metrics = analysis.metrics.model_dump()
            errors = {}
            for name, reference in sample.reference_metrics.model_dump(exclude_none=True).items():
                measured = metrics[name]
                errors[name] = {
                    "reference": reference,
                    "measured": measured,
                    "absolute_error": round(abs(measured - reference), 4) if measured is not None else None,
                }
            result.update(
                status="analyzed", quality=analysis.quality, metrics=metrics,
                elapsed_seconds=round(elapsed, 4),
                real_time_factor=round(elapsed / metrics["duration_seconds"], 4),
                metric_errors=errors,
                stt_evaluated=sample.hypothesis_transcript is not None,
                transcript_errors=transcript_errors(sample.reference_transcript, sample.hypothesis_transcript)
                if sample.hypothesis_transcript is not None else None,
            )
        except VoiceAnalysisError as error:
            result.update(status="rejected", error_code=error.error_code)
        except (OSError, ValueError):
            result.update(status="rejected", error_code="LOCAL_INPUT_INVALID")
        results.append(result)
    annotations = {}
    for name in ReferenceMetrics.model_fields:
        errors = [entry["metric_errors"][name]["absolute_error"] for entry in results
                  if name in entry.get("metric_errors", {}) and entry["metric_errors"][name]["absolute_error"] is not None]
        annotations[name] = {"count": len(errors), "mean_absolute_error": sum(errors) / len(errors) if errors else None}
    stt = [entry["transcript_errors"] for entry in results if entry.get("transcript_errors")]
    def pooled_rate(error_field: str, count_field: str) -> float | None:
        count = sum(entry[count_field] for entry in stt)
        return sum(entry[error_field] for entry in stt) / count if count else None
    return {
        "analysis_version": ANALYSIS_VERSION,
        "validation_scope": "offline_acoustic_measurements_not_clinical",
        "external_calls": False,
        "duration_limit_seconds": 600,
        "total": len(results),
        "analyzed": sum(entry["status"] == "analyzed" for entry in results),
        "annotation_errors": annotations,
        "stt": {"evaluated_count": len(stt), "wer": pooled_rate("word_error_count", "reference_word_count"),
                "cer": pooled_rate("character_error_count", "reference_character_count")},
        "limitations": [
            "이 도구는 제공된 녹음·정답·주석만 로컬 검증하며 Gemini 전사를 실행하지 않음.",
            "말하기 속도는 정답 전사문 기준으로 계산함. STT 평가는 별도 제공한 인식문이 있을 때만 가능함.",
            "실제 녹음 여부·주석 정확성·기기 조건은 사용자가 확인해야 함. 임상 타당도나 감정 판별 정확도를 뜻하지 않음.",
            "주석이 없는 지표는 정확도를 계산하지 않음. WER·CER은 NFKC·소문자·문장부호 제거 후 계산하며 1을 넘을 수 있음.",
        ],
        "recordings": results,
    }
