from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator


class VoiceSchema(BaseModel):

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class VoiceMetrics(VoiceSchema):
    duration_seconds: FiniteFloat = Field(gt=0, le=600, description="전체 녹음 길이(초)")
    speech_duration_seconds: FiniteFloat = Field(ge=0, le=600, description="에너지 기반으로 발화로 추정된 구간 길이(초)")
    silence_ratio: FiniteFloat = Field(ge=0, le=1, description="녹음 시작·끝을 포함한 전체 길이 중 에너지 기반 비발화 추정 비율. 실제 침묵 비율과 다를 수 있음")
    long_pause_count: int = Field(ge=0, le=10_000, description="발화 사이 0.6초 이상 쉰 구간 수")
    long_pause_duration_seconds: FiniteFloat = Field(ge=0, le=600, description="긴 쉼 구간의 합계(초)")
    average_loudness_dbfs: FiniteFloat | None = Field(default=None, ge=-96, le=0, description="발화 추정 프레임 RMS dBFS의 산술 평균. 보정된 음압(SPL)이나 지각 음량이 아님")
    noise_floor_dbfs: FiniteFloat | None = Field(default=None, ge=-96, le=0, description="비발화 구간 평균 크기(dBFS)")
    signal_to_noise_db: FiniteFloat | None = Field(default=None, ge=-96, le=120, description="발화/비발화 추정 프레임 평균 dBFS 차이. 깨끗한 음성과 잡음을 분리한 SNR 측정값이 아닌 대리지표")
    clipping_ratio: FiniteFloat = Field(ge=0, le=1, description="과도한 음량으로 잘렸을 수 있는 샘플 비율")
    speaking_rate_words_per_second: FiniteFloat | None = Field(
        default=None,
        ge=0,
        le=10,
        description="기존 호환 필드: 공백 단위 전사 토큰 수 / 발화 추정 초. 한국어에서 어절 기반 조음 속도 대리지표이며 음절/초나 전체 녹음 기준 속도가 아님",
    )
    articulation_rate_eojeol_per_second: FiniteFloat | None = Field(
        default=None, ge=0, le=10, description="전사 공백 단위 토큰 수 / 에너지 기반 발화 추정 초. 한국어 어절 기반 대리지표",
    )
    speaking_rate_eojeol_per_second: FiniteFloat | None = Field(
        default=None, ge=0, le=10, description="전사 공백 단위 토큰 수 / 전체 녹음 초(시작·끝과 중간 쉼 포함). 비한국어는 어절로 해석하지 않음",
    )
    pitch_median_hz: FiniteFloat | None = Field(
        default=None,
        ge=50,
        le=500,
        description="발화 구간에서 추정한 기본 주파수 중앙값. 진단용 수치가 아님",
    )
    pitch_range_hz: FiniteFloat | None = Field(
        default=None,
        ge=0,
        le=450,
        description="발화 구간에서 추정한 피치 변화폭(90-10 백분위). 진단용 수치가 아님",
    )

    @model_validator(mode="after")
    def validate_metric_relationships(self) -> "VoiceMetrics":
        if self.speech_duration_seconds > self.duration_seconds:
            raise ValueError("speech_duration_seconds는 duration_seconds보다 클 수 없습니다.")
        if self.long_pause_duration_seconds > self.duration_seconds:
            raise ValueError("long_pause_duration_seconds는 duration_seconds보다 클 수 없습니다.")
        maximum_pause_count = int(self.duration_seconds / 0.6) + 1
        if self.long_pause_count > maximum_pause_count:
            raise ValueError("long_pause_count가 녹음 길이에 비해 너무 큽니다.")
        return self


class VoiceReference(VoiceSchema):
    id: str
    title: str
    url: str
    application: str


class VoiceMethodology(VoiceSchema):
    feature_set: Literal["jellylog-custom-acoustics"] = "jellylog-custom-acoustics"
    clinical_validation: Literal["not_validated"] = "not_validated"
    interpretation_scope: Literal["descriptive_only"] = "descriptive_only"
    parameters: dict[str, FiniteFloat]
    references: list[VoiceReference]
    limitations: list[str]


class VoiceAnalysisData(VoiceSchema):
    analysis_version: str = Field(default="legacy-v1", min_length=1, max_length=64, description="측정·품질 정책 버전. 버전이 없는 과거 기록을 신규 분석으로 간주하지 않음")
    methodology: VoiceMethodology | None = Field(default=None, description="신규 분석의 참고 근거와 구현 한계. 과거 기록은 null")
    format: str = Field(min_length=1, max_length=12, pattern=r"^[a-z0-9]+$", description="업로드된 원본 음성 형식")
    sample_rate_hz: int = Field(ge=8_000, le=48_000, description="분석에 사용한 정규화 샘플레이트")
    quality: Literal["good", "low", "insufficient"] = Field(description="기술적 품질 휴리스틱. good도 사람 발화 확인·임상적 신뢰도·정상 상태를 의미하지 않음")
    quality_notes: list[str] = Field(default_factory=list, max_length=10)
    transcript_source: Literal["server", "client", "not_provided"] = Field(
        description="전사문 출처. 음성 분석 API는 server를 반환함. client/not_provided는 기존 기록 호환용임",
    )
    transcript: str | None = Field(default=None, max_length=5_000, description="서버가 인식한 발화 원문. 기존 기록은 null일 수 있음")
    metrics: VoiceMetrics
    analysis_notice: str = Field(
        default=(
            "이 결과는 녹음 환경과 개인차에 영향을 받는 참고용 음향 지표이며, "
            "발화 구간도 소리 크기 기반 추정치입니다. 정신건강 상태를 진단하거나 판단하지 않습니다."
        ),
        min_length=1,
        max_length=300,
    )

    @field_validator("quality_notes")
    @classmethod
    def validate_quality_notes(cls, notes: list[str]) -> list[str]:
        if any(not note or len(note) > 200 for note in notes):
            raise ValueError("quality_notes의 각 항목은 1~200자여야 합니다.")
        return notes

    @model_validator(mode="after")
    def validate_quality_consistency(self) -> "VoiceAnalysisData":
        if self.quality == "good" and self.quality_notes:
            raise ValueError("quality가 good이면 quality_notes는 비어 있어야 합니다.")
        if self.quality == "good" and self.metrics.speech_duration_seconds < 1:
            raise ValueError("quality가 good인 음성은 추정 발화 길이가 1초 이상이어야 합니다.")
        return self


class VoiceAnalysisResponse(VoiceSchema):
    success: bool = True
    message: str = "음성 분석이 완료되었습니다."
    data: VoiceAnalysisData
