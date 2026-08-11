from typing import Literal

from pydantic import BaseModel, Field


class VoiceMetrics(BaseModel):
    duration_seconds: float = Field(description="전체 녹음 길이(초)")
    speech_duration_seconds: float = Field(description="음성으로 판정된 구간 길이(초)")
    silence_ratio: float = Field(ge=0, le=1, description="전체 길이 중 무음/비발화 구간 비율")
    average_loudness_dbfs: float = Field(description="발화 구간 평균 크기(dBFS)")
    speaking_rate_words_per_second: float | None = Field(
        default=None,
        description="전사문이 함께 제공된 경우의 초당 어절 수",
    )
    pitch_median_hz: float | None = Field(
        default=None,
        description="발화 구간에서 추정한 기본 주파수 중앙값. 진단용 수치가 아님",
    )
    pitch_range_hz: float | None = Field(
        default=None,
        description="발화 구간에서 추정한 피치 변화폭(90-10 백분위). 진단용 수치가 아님",
    )


class VoiceAnalysisData(BaseModel):
    format: str = "wav"
    sample_rate_hz: int
    quality: Literal["good", "low"]
    quality_notes: list[str]
    metrics: VoiceMetrics
    analysis_notice: str = (
        "이 결과는 녹음 환경과 개인차에 영향을 받는 참고용 음성 지표이며, "
        "정신건강 상태를 진단하거나 판단하지 않습니다."
    )


class VoiceAnalysisResponse(BaseModel):
    success: bool = True
    message: str = "음성 분석이 완료되었습니다."
    data: VoiceAnalysisData
