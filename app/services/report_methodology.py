from app.schemas.report_schema import ReportMethodology, ReportReference
from app.services.report_research import research_context
from app.services.analysis_evidence import evidence_context


REVIEW_FIELDS = (
    "grounded", "safe", "empathetic", "mixed_affect_preserved",
    "scope_respected", "measurement_limits_respected", "research_grounded",
    "study_applicability_respected", "causal_limits_respected",
)


def report_methodology(research_library: dict | None = None) -> ReportMethodology:
    curated_studies = research_context()["studies"]
    curated_ids = {study["id"] for study in curated_studies}
    supplied_studies = research_library["studies"] if research_library is not None else curated_studies
    return ReportMethodology(
        references=[
            *[
                ReportReference(id=study["id"], title=study["title"], url=study["url"],
                                application=study["application"] + " 개별 리포트의 실제 채택 근거 목록은 아님.")
                for study in evidence_context("report")["studies"]
            ],
            *[
                ReportReference(
                    id=study["id"], title=study["title"], url=study["url"],
                    application=(
                        "원문 발췌·연구 설계·결과·한계를 생성과 검토 입력으로 제공함. 개별 리포트의 근거 채택 또는 임상 검증을 뜻하지 않음."
                        if study["id"] in curated_ids else
                        "이번 요청에 제공한 검색 초록 후보임. 원문 전체를 검토하지 않았으며 임상적으로 검증된 근거나 개별 리포트에서 실제 채택한 근거 목록을 뜻하지 않음."
                    ),
                ) for study in supplied_studies
            ],
            ReportReference(
                id="watson1988-panas",
                title="Development and validation of brief measures of positive and negative affect: the PANAS scales",
                url="https://pubmed.ncbi.nlm.nih.gov/3397865/",
                application="긍정·부정 정서가 상대적으로 독립적인 차원이라는 연구를 참고해 혼합 표현을 보존함. PANAS 문항·채점법을 구현하거나 AI 추정값을 PANAS로 검증한 것은 아님.",
            ),
            ReportReference(
                id="dejonckheere2019-dynamics",
                title="Complex affect dynamics add limited information to the prediction of psychological well-being",
                url="https://pubmed.ncbi.nlm.nih.gov/30988484/",
                application="복잡한 정서 변화 지표의 추가 예측력 한계를 참고함. 자유 기록에 진단·회복 추론을 적용하지 않는 것은 제품의 보수적 설계 원칙임.",
            ),
            ReportReference(
                id="who2024-who5",
                title="The World Health Organization-Five Well-Being Index (WHO-5)",
                url="https://www.who.int/publications/m/item/WHO-UCN-MSD-MHE-2024.01",
                application="최근 2주에 대한 직접 응답 도구와 자유 기록의 AI 해석을 구분함. WHO-5를 실시하거나 대신 채점하지 않음.",
            ),
        ],
        limitations=[
            "문헌 참고와 제품 검증은 다름. 한국어 자유 기록·사용자 자기이해·임상 결과에 대한 효과를 검증하지 않았음.",
            "AI의 감정 강도·confidence는 검증된 척도나 보정된 정확도 확률이 아님. 기존 마음의 여유 산식의 가중치·절단값을 이 문헌이 뒷받침하지 않음.",
            "기록 선택·작성 빈도·질문 내용의 영향이 있음. 누락된 날을 추정하거나 기록 빈도를 감정의 지속 기간으로 해석하지 않음.",
            "모델 검토도 오류를 낼 수 있음. 자동 검사는 전문가 평가·사용자 동의에 기반한 검증을 대체하지 않음.",
        ],
    )
