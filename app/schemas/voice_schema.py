from typing import Literal

from pydantic import BaseModel, Field


class VoiceMetrics(BaseModel):
    duration_seconds: float = Field(description="전체 녹음 길이(초)")
    speech_duration_seconds: float = Field(description="발화로 판정된 구간 길이(초)")
    silence_ratio: float = Field(ge=0, le=1, description="전체 길이 중 무음/비발화 구간 비율")
    long_pause_count: int = Field(ge=0, description="발화 사이 0.6초 이상 쉰 구간 수")
    long_pause_duration_seconds: float = Field(ge=0, description="긴 쉼 구간의 합계(초)")
    average_loudness_dbfs: float | None = Field(default=None, description="발화 구간 평균 크기(dBFS)")
    noise_floor_dbfs: float | None = Field(default=None, description="비발화 구간 평균 크기(dBFS)")
    signal_to_noise_db: float | None = Field(default=None, description="발화와 배경 소리의 평균 차이(dB)")
    clipping_ratio: float = Field(ge=0, le=1, description="과도한 음량으로 잘렸을 수 있는 샘플 비율")
    speaking_rate_words_per_second: float | None = Field(
        default=None,
        description="클라이언트가 제공한 전사문 기준 초당 어절 수. 전사문이 없으면 null",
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
    format: str = Field(description="업로드된 원본 음성 형식")
    sample_rate_hz: int = Field(description="분석에 사용한 정규화 샘플레이트")
    quality: Literal["good", "low", "insufficient"]
    quality_notes: list[str]
    transcript_source: Literal["client", "not_provided"] = Field(
        description="말속도 계산에 사용한 전사문의 출처. client 값은 클라이언트 제공 전사문임",
    )
    metrics: VoiceMetrics
    analysis_notice: str = (
        "이 결과는 녹음 환경과 개인차에 영향을 받는 참고용 음향 지표이며, "
        "정신건강 상태를 진단하거나 판단하지 않습니다."
    )


class VoiceAnalysisResponse(BaseModel):
    success: bool = True
    message: str = "음성 분석이 완료되었습니다."
    data: VoiceAnalysisData
