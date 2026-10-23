from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, field_validator, model_validator

from app.schemas.voice_schema import VoiceAnalysisData


_EMOTION_TAG_PATTERN = re.compile(r"^[가-힣A-Za-z0-9 ]+$")
_ENTRY_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]+$")


REPORT_NOTICE = (
    "이 리포트는 사용자가 남긴 기록을 돌아보기 위한 참고용 요약이며, "
    "감정의 의미는 사용자가 정하며 정신건강 상태를 진단하거나 판단하지 않습니다. "
    "표현 빈도는 해당 표현이 포함된 기록 수이며 감정의 강도나 지속 기간이 아닙니다. "
    "기록하지 않은 날의 상태는 알 수 없으며, 기록만으로 기간 전체의 상태나 회복을 판단하지 않습니다. "
    "이 리포트는 심리검사나 진단을 대신하지 않습니다."
)


class ReportSchema(BaseModel):

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ReportExcerpt(ReportSchema):
    text: str = Field(min_length=2, max_length=100)
    evidence_entry_ids: list[str] = Field(min_length=1, max_length=4)


class ReportExcerpts(ReportSchema):
    excerpts: list[ReportExcerpt] = Field(max_length=3)


class ReportPeriod(ReportSchema):
    type: Literal["weekly", "monthly", "custom"] = "monthly"
    start_date: date
    end_date: date
    label: str | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def validate_dates(self) -> "ReportPeriod":
        if self.end_date < self.start_date:
            raise ValueError("end_date는 start_date보다 빠를 수 없습니다.")

        day_count = (self.end_date - self.start_date).days + 1
        if day_count > 31:
            raise ValueError("리포트 기간은 최대 31일까지 지정할 수 있습니다.")
        if self.type == "weekly" and day_count > 7:
            raise ValueError("weekly 리포트 기간은 최대 7일까지 지정할 수 있습니다.")
        return self


class SelfCheck(ReportSchema):

    mood: int | None = Field(default=None, ge=1, le=5, description="사용자가 직접 고른 기분 점수")
    energy: int | None = Field(default=None, ge=1, le=5, description="사용자가 직접 고른 에너지 점수")

    @model_validator(mode="after")
    def require_one_value(self) -> "SelfCheck":
        if self.mood is None and self.energy is None:
            raise ValueError("self_check에는 mood 또는 energy 중 하나가 필요합니다.")
        return self


class ReportSelfCheckContext(ReportSchema):
    """자가진단 원문 없이 리포트 톤만 조절하기 위한 최소 요약임."""

    result_level: Literal["LOW", "CARE", "HIGH"]
    requires_immediate_support: bool = False


class VoiceBaseline(ReportSchema):

    analysis_version: str = Field(default="legacy-v1", min_length=1, max_length=64, description="이전 기간의 음성 분석 버전. 신규 분석과 비교하려면 동일 버전임을 명시해야 함")
    good_sample_count: int = Field(ge=0, le=60)
    median_silence_ratio: float | None = Field(default=None, ge=0, le=1)
    median_speaking_rate_words_per_second: float | None = Field(default=None, ge=0, le=10)
    median_long_pause_count: float | None = Field(default=None, ge=0, le=10_000)
    median_pitch_hz: FiniteFloat | None = Field(default=None, ge=50, le=500)
    median_average_loudness_dbfs: FiniteFloat | None = Field(default=None, ge=-96, le=0)
    median_speaking_rate_eojeol_per_second: FiniteFloat | None = Field(default=None, ge=0, le=10)
    days_with_samples: int | None = Field(default=None, ge=0, le=60)
    window_start_date: date | None = None
    window_end_date: date | None = None
    metric_sample_counts: dict[Literal[
        "silence_ratio", "speaking_rate_words_per_second", "speaking_rate_eojeol_per_second",
        "long_pause_count", "pitch_median_hz", "average_loudness_dbfs",
    ], int] | None = None

    @model_validator(mode="after")
    def validate_sample_counts(self) -> "VoiceBaseline":
        if self.days_with_samples is not None and self.days_with_samples > self.good_sample_count:
            raise ValueError("기준선 기록일은 표본 수보다 많을 수 없습니다.")
        if self.metric_sample_counts is not None and any(
            count < 0 or count > self.good_sample_count for count in self.metric_sample_counts.values()
        ):
            raise ValueError("지표 표본 수는 기준선 표본 수 이하여야 합니다.")
        if (self.window_start_date is None) != (self.window_end_date is None):
            raise ValueError("기준선 기간 시작일과 종료일은 함께 필요합니다.")
        if self.window_start_date is not None and self.window_end_date is not None:
            if not 0 <= (self.window_end_date - self.window_start_date).days < 90:
                raise ValueError("기준선 기간은 1~90일이어야 합니다.")
        return self


class ReportComparison(ReportSchema):

    period_label: str = Field(min_length=1, max_length=50)
    entry_count: int = Field(ge=0, le=60)
    days_with_entries: int = Field(ge=0, le=90)
    average_mood: float | None = Field(default=None, ge=1, le=5)
    average_energy: float | None = Field(default=None, ge=1, le=5)
    voice_baseline: VoiceBaseline | None = None


class ReportEntry(ReportSchema):

    id: str = Field(min_length=1, max_length=64, description="일반 서버가 발급한 불투명한 기록 식별자")
    date: date
    source: Literal["daily_answer", "chat", "voice"] = "daily_answer"
    question: str | None = Field(default=None, max_length=300)
    text: str | None = Field(default=None, max_length=1_500)
    analysis_status: Literal["analyzable", "insufficient_context"] | None = Field(
        default=None, description="호환용 감정 수치 근거 상태. 리포트 생성 시 기록을 제외하는 기준으로 사용하지 않음",
    )
    self_check: SelfCheck | None = None
    emotion_tags: list[str] = Field(default_factory=list, max_length=5)
    voice_analysis: VoiceAnalysisData | None = Field(
        default=None,
        description="POST /voice/analyze 응답의 data 객체. 원본 음성은 보내지 않습니다.",
    )

    @field_validator("emotion_tags")
    @classmethod
    def validate_emotion_tags(cls, tags: list[str]) -> list[str]:
        cleaned = [tag.strip() for tag in tags if tag.strip()]
        if any(len(tag) > 30 for tag in cleaned):
            raise ValueError("emotion_tags의 각 항목은 최대 30자입니다.")
        if any(not _EMOTION_TAG_PATTERN.fullmatch(tag) for tag in cleaned):
            raise ValueError("emotion_tags에는 한글, 영문, 숫자, 공백만 사용할 수 있습니다.")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("emotion_tags에 중복된 값이 있습니다.")
        return cleaned

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if not _ENTRY_ID_PATTERN.fullmatch(value):
            raise ValueError("id에는 영문, 숫자, ., _, :, - 만 사용할 수 있습니다.")
        return value

    @model_validator(mode="after")
    def require_record_content(self) -> "ReportEntry":
        if not any((self.text, self.self_check, self.emotion_tags, self.voice_analysis)):
            raise ValueError("기록에는 text, self_check, emotion_tags, voice_analysis 중 하나가 필요합니다.")
        return self


class ReportGenerateRequest(ReportSchema):

    period: ReportPeriod
    entries: list[ReportEntry] = Field(default_factory=list, max_length=60)
    comparison: ReportComparison | None = None
    self_check_context: ReportSelfCheckContext | None = Field(
        default=None,
        description="자가진단 결과의 최소 요약임. 원문 답변·점수는 포함하지 않음.",
    )

    @model_validator(mode="after")
    def validate_entries(self) -> "ReportGenerateRequest":
        baseline = self.comparison.voice_baseline if self.comparison else None
        if baseline and baseline.window_end_date and baseline.window_end_date >= self.period.start_date:
            raise ValueError("음성 기준선은 요청 기간보다 이전 기록만 사용해야 합니다.")
        if not self.entries and self.self_check_context is None:
            raise ValueError("entries 또는 self_check_context 중 하나가 필요합니다.")

        ids = [entry.id for entry in self.entries]
        if len(ids) != len(set(ids)):
            raise ValueError("entries의 id는 중복될 수 없습니다.")

        outside_period = [
            entry.id
            for entry in self.entries
            if not self.period.start_date <= entry.date <= self.period.end_date
        ]
        if outside_period:
            raise ValueError("모든 entries의 date는 period 안에 있어야 합니다.")

        total_text_length = sum(len(entry.text or "") for entry in self.entries)
        if total_text_length > 15_000:
            raise ValueError("entries의 text 총 길이는 최대 15,000자입니다.")
        total_question_length = sum(len(entry.question or "") for entry in self.entries)
        if total_question_length > 5_000:
            raise ValueError("entries의 question 총 길이는 최대 5,000자입니다.")
        total_tag_length = sum(len(tag) for entry in self.entries for tag in entry.emotion_tags)
        if total_tag_length > 5_000:
            raise ValueError("entries의 emotion_tags 총 길이는 최대 5,000자입니다.")
        return self


class EmotionAnalysisEntryInput(ReportSchema):
    """문맥 기반 감정 강도 분석에 필요한 최소 기록임."""

    id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=1_500)

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if not _ENTRY_ID_PATTERN.fullmatch(value):
            raise ValueError("id에는 영문, 숫자, ., _, :, - 만 사용할 수 있습니다.")
        return value


class EmotionAnalysisRequest(ReportSchema):
    """질문·자가진단 없이 답변 본문만 의미 분석에 전달함."""

    entries: list[EmotionAnalysisEntryInput] = Field(default_factory=list, max_length=60)

    @model_validator(mode="after")
    def validate_entries(self) -> "EmotionAnalysisRequest":
        ids = [entry.id for entry in self.entries]
        if len(ids) != len(set(ids)):
            raise ValueError("entries의 id는 중복될 수 없습니다.")
        if sum(len(entry.text) for entry in self.entries) > 15_000:
            raise ValueError("entries의 text 총 길이는 최대 15,000자입니다.")
        return self


class EmotionAnalysisEntry(ReportSchema):
    """LLM이 답변 문맥에서 추출한 감정별 강도임. 진단 지표가 아님."""

    id: str = Field(min_length=1, max_length=64)
    analysis_status: Literal["analyzable", "insufficient_context"]
    fatigue: float | None = Field(strict=True, ge=0, le=1)
    stress: float | None = Field(strict=True, ge=0, le=1)
    anxiety: float | None = Field(strict=True, ge=0, le=1)
    low_mood: float | None = Field(strict=True, ge=0, le=1)
    positive_affect: float | None = Field(strict=True, ge=0, le=1)
    self_compassion: float | None = Field(strict=True, ge=0, le=1)
    confidence: float | None = Field(strict=True, ge=0, le=1, description="모델의 비보정 자기평가이며 정확도 확률·임상 신뢰도가 아님")
    keywords: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def validate_analysis_status(self) -> "EmotionAnalysisEntry":
        values = (self.fatigue, self.stress, self.anxiety, self.low_mood,
                  self.positive_affect, self.self_compassion, self.confidence)
        if self.analysis_status == "insufficient_context":
            if any(value is not None for value in values) or self.keywords:
                raise ValueError("분석 근거가 부족하면 강도·confidence는 null, keywords는 빈 배열이어야 합니다.")
        elif any(value is None for value in values):
            raise ValueError("분석 가능한 기록에는 모든 강도가 필요합니다.")
        return self

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if not _ENTRY_ID_PATTERN.fullmatch(value):
            raise ValueError("id에는 영문, 숫자, ., _, :, - 만 사용할 수 있습니다.")
        return value

    @field_validator("keywords")
    @classmethod
    def validate_keywords(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values if value.strip()]
        if any(len(value) > 30 for value in cleaned):
            raise ValueError("keywords의 각 항목은 최대 30자입니다.")
        if any(not value.isprintable() for value in cleaned):
            raise ValueError("keywords에는 제어 문자를 사용할 수 없습니다.")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("keywords에는 중복된 값이 있습니다.")
        return cleaned


class EmotionAnalysisData(ReportSchema):
    analysis_version: Literal["semantic-v2"] = "semantic-v2"
    entries: list[EmotionAnalysisEntry] = Field(default_factory=list, max_length=60)
    safety_level: Literal["normal", "support"] = "normal"
    safety_message: str | None = None

    @model_validator(mode="after")
    def validate_entries(self) -> "EmotionAnalysisData":
        ids = [entry.id for entry in self.entries]
        if len(ids) != len(set(ids)):
            raise ValueError("분석 결과 entries의 id는 중복될 수 없습니다.")
        return self


class EmotionAnalysisResponse(ReportSchema):
    success: bool = True
    message: str = "감정 강도 분석이 완료되었습니다."
    data: EmotionAnalysisData


class ReportCoverage(ReportSchema):
    entry_count: int = Field(ge=0)
    days_with_entries: int = Field(ge=0)
    text_entry_count: int = Field(ge=0)
    self_check_entry_count: int = Field(ge=0)
    included_voice_entry_count: int = Field(ge=0)
    voice_comparison_available: bool
    limitations: list[str]


class VoiceReportMetrics(ReportSchema):
    median_silence_ratio: float | None = Field(default=None, ge=0, le=1)
    median_speaking_rate_words_per_second: float | None = Field(default=None, ge=0, le=10)
    median_long_pause_count: float | None = Field(default=None, ge=0, le=10_000)
    median_pitch_hz: float | None = Field(default=None, ge=50, le=500)
    median_average_loudness_dbfs: FiniteFloat | None = Field(default=None, ge=-96, le=0)
    median_speaking_rate_eojeol_per_second: FiniteFloat | None = Field(default=None, ge=0, le=10)


class VoiceMetricComparison(ReportSchema):
    metric: str
    unit: str
    current: FiniteFloat
    baseline: FiniteFloat
    difference: FiniteFloat
    current_sample_count: int = Field(ge=3, le=60)
    baseline_sample_count: int = Field(ge=3, le=60)


class VoiceReportObservation(ReportSchema):
    included_record_count: int = Field(ge=0)
    comparison_available: bool
    metrics: VoiceReportMetrics
    summary: str = Field(min_length=1, max_length=500)
    limitations: list[str]
    comparisons: list[VoiceMetricComparison] = Field(default_factory=list, max_length=6)


class ReportObservation(ReportSchema):
    category: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=350)
    evidence_entry_ids: list[str] = Field(min_length=1, max_length=4)
    confidence: Literal["supported", "limited"] = Field(description="원문/집계 근거의 종류를 나타내는 제품 표기이며 임상 신뢰도·통계적 유의성이 아님")

    @field_validator("evidence_entry_ids")
    @classmethod
    def validate_evidence_entry_ids(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("evidence_entry_ids에는 중복된 값이 있을 수 없습니다.")
        if any(len(value) > 64 or not _ENTRY_ID_PATTERN.fullmatch(value) for value in values):
            raise ValueError("evidence_entry_ids 형식이 올바르지 않습니다.")
        return values


class ReportEvidenceItem(ReportSchema):
    text: str = Field(min_length=1, max_length=100)
    evidence_entry_ids: list[str] = Field(min_length=1, max_length=4)

    @field_validator("evidence_entry_ids")
    @classmethod
    def validate_evidence_entry_ids(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("evidence_entry_ids에는 중복된 값이 있을 수 없습니다.")
        if any(len(value) > 64 or not _ENTRY_ID_PATTERN.fullmatch(value) for value in values):
            raise ValueError("evidence_entry_ids 형식이 올바르지 않습니다.")
        return values


class RecurringTheme(ReportEvidenceItem):
    evidence_entry_ids: list[str] = Field(min_length=2, max_length=4)


class ReportContent(ReportSchema):
    title: str = Field(min_length=1, max_length=60)
    opening: str = Field(min_length=1, max_length=350)
    opening_evidence_entry_ids: list[str] = Field(default_factory=list, max_length=4, description="검토를 통과한 AI 도입 문단의 원문 ID. 서버 집계 문단·기존 응답은 빈 배열임")
    observations: list[ReportObservation] = Field(max_length=3)
    recurring_themes: list[RecurringTheme] = Field(max_length=5)
    restorative_moments: list[ReportEvidenceItem] = Field(max_length=3)
    reflection_question: str = Field(min_length=1, max_length=150)
    notice: str = REPORT_NOTICE


class GroundedReportText(ReportSchema):
    text: str = Field(min_length=1, max_length=350)
    evidence_entry_ids: list[str] = Field(min_length=1, max_length=4)
    interpretation_ids: list[str] = Field(default_factory=list, max_length=3)


class ResearchRecordEvidence(ReportSchema):
    entry_id: str = Field(min_length=1, max_length=64)
    quote: str = Field(min_length=3, max_length=300)


class ResearchInterpretation(ReportSchema):
    id: str = Field(min_length=1, max_length=64)
    study_id: str = Field(min_length=1, max_length=64)
    passage_ids: list[str] = Field(min_length=1, max_length=2)
    evidence: list[ResearchRecordEvidence] = Field(min_length=1, max_length=4)
    hypothesis: str = Field(min_length=5, max_length=400)
    evidence_connection: str = Field(min_length=5, max_length=500)
    alternative_explanation: str = Field(min_length=5, max_length=300)
    uncertainty: str = Field(min_length=5, max_length=300)


class ResearchAnalysis(ReportSchema):
    interpretations: list[ResearchInterpretation] = Field(max_length=3)
    insufficient_evidence_reason: str = Field(max_length=300)


class ReportNarrative(ReportSchema):
    opening: GroundedReportText
    reflections: list[GroundedReportText] = Field(min_length=1, max_length=2)


class EmpatheticReportDraft(ReportExcerpts):
    analysis: ResearchAnalysis | None = None
    narrative: ReportNarrative | None = None


class SupportResource(ReportSchema):
    name: str
    contact: str
    description: str


class ReportSafety(ReportSchema):
    level: Literal["normal", "support"]
    message: str | None = None
    resources: list[SupportResource] = Field(default_factory=list)


class ReportReference(ReportSchema):
    id: str
    title: str
    url: str
    application: str


class ReportMethodology(ReportSchema):
    version: Literal["research-informed-reflection-v1"] = "research-informed-reflection-v1"
    clinical_validation: Literal["not_validated"] = "not_validated"
    interpretation_scope: Literal["record_based_reflection"] = "record_based_reflection"
    standardized_assessment: Literal["not_administered"] = "not_administered"
    references: list[ReportReference]
    limitations: list[str]


class ReportData(ReportSchema):
    methodology: ReportMethodology | None = None
    content_policy: Literal["source-excerpts-v1", "grounded-empathy-v1"] = "source-excerpts-v1"
    status: Literal["complete", "insufficient_data", "safety_support"]
    generation_mode: Literal["llm", "fallback", "safety"]
    period: ReportPeriod
    coverage: ReportCoverage
    report: ReportContent
    voice_observation: VoiceReportObservation
    safety: ReportSafety


class ReportGenerateResponse(ReportSchema):
    success: bool = True
    message: str = "리포트가 생성되었습니다."
    data: ReportData
