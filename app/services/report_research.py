from copy import deepcopy
from app.services.analysis_evidence import evidence_context


CORPUS_VERSION = "psychology-evidence-2026-10-21-v2"

# Short original excerpts and section-based paraphrases; not entire papers.
_STUDIES = [
    {
        "id": "wendsche2017-detachment",
        "title": "A Meta-Analysis on Antecedents and Outcomes of Detachment from Work",
        "authors": "Wendsche and Lohmann-Haislah (2017)",
        "url": "https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2016.02072/full",
        "doi": "10.3389/fpsyg.2016.02072",
        "access": "open-access full-text sections reviewed; CC BY",
        "design": "86 publications, 91 independent employee samples, N=38,124; meta-analysis of associations.",
        "population": {"group": "employees", "sample_size": 38124, "independent_samples": 91},
        "generalization_limits": [
            "직장인의 업무와 비업무 시간을 대상으로 한 연구이며 학생이나 업무와 무관한 피로에 자동 적용할 수 없음.",
            "다수 관련성에서 연구 간 이질성이 중간에서 높아 평균적 관련성을 개인의 효과로 볼 수 없음.",
        ],
        "causal_limits": [
            "주로 자기보고 관련성에 근거하며 종단·실험 연구가 제한됨. 거리두기가 특정 개인의 회복 원인이라고 확정할 수 없음.",
            "업무 생각의 긍정·부정 내용을 구분하며 업무를 떠올린다는 사실을 일률적으로 해롭다고 보지 않음.",
        ],
        "passages": [
            {
                "id": "detachment-definition",
                "section": "Study coding / Detachment from work",
                "original_excerpt": "Detachment was operationalized as absence of work-related thoughts during daily non-work time.",
                "interpretation": "심리적 거리두기는 퇴근이라는 물리적 이동과 구별되는, 일 생각에서 정신적으로 떨어지는 경험임. 업무와 비업무 시간의 경계를 살피는 관점임.",
            },
            {
                "id": "detachment-outcomes",
                "section": "Abstract; Discussion / Valence of work-related thoughts; Limitations and future research directions",
                "findings": "거리두기는 평균적으로 낮은 소진·피로, 나은 수면·안녕감과 관련됨. 다만 긍정적 업무 회상과 부정적 반추는 구별해야 하며 업무를 생각한다는 사실만으로 해롭다고 볼 수 없음.",
                "limits": "집단 수준 관련성은 개인의 인과관계가 아님. 일과 무관한 피로에 자동 적용할 수 없고, 한국어 일기만으로 척도나 질병을 판정한 연구가 아님.",
            },
        ],
    },
    {
        "id": "andersson2022-compassion",
        "title": "Cultivating Compassion and Reducing Stress and Mental Ill-Health in Employees—A Randomized Controlled Study",
        "authors": "Andersson, Mellner, Lilliengren, Einhorn, Bergsten, Stenstrom and Osika (2022)",
        "url": "https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2021.748140/full",
        "doi": "10.3389/fpsyg.2021.748140",
        "access": "open-access full-text sections reviewed; CC BY",
        "design": "Swedish employees from two organizations, N=49; six-week compassion intervention versus active physical-exercise control, three-month follow-up.",
        "population": {"group": "employees", "country": "Sweden", "organizations": 2,
                       "sample_size": 49, "women_percent": 96},
        "generalization_limits": [
            "스웨덴 2개 조직의 비임상 직장인 49명, 여성 96%인 소규모 탐색적 연구로 다른 집단이나 장기 효과에 자동 일반화하기 어려움.",
            "6주 훈련과 3개월 추적에 근거함. 자유 기록 한 문장은 훈련 참여·척도 점수·회복을 입증하지 않음.",
        ],
        "causal_limits": [
            "자기 친절 정의는 서론의 배경 이론이며 이 시험의 효과 측정 결과가 아님.",
            "자기연민의 집단 간 변화 차이는 유의했지만 스트레스·불안/우울 증상·삶의 만족도에서 운동 대조군 대비 유의한 우위는 확인되지 않음.",
        ],
        "passages": [
            {
                "id": "compassion-definition",
                "section": "Introduction / Compassion and Self-Compassion (background theory, not a finding of this trial)",
                "original_excerpt": "Self-kindness refers to refraining from criticizing oneself for mistakes or flaws, instead behaving toward oneself with understanding and support.",
                "interpretation": "배경 이론은 자기 친절, 보편적 인간 경험, 감정에 대한 균형 잡힌 인식을 구분함. 어려움을 지우는 낙관과 달리 어려움 속 자신을 대하는 태도에 초점을 둠.",
            },
            {
                "id": "compassion-trial",
                "section": "Results; Discussion / Strengths, Limitations, and Suggestions for Future Research",
                "findings": "두 집단 모두 스트레스와 정신적 어려움이 감소했고 자기연민 증가는 연민 훈련 집단에서 나타남. 스트레스·정신적 어려움·삶의 만족도에서 운동보다 유의하게 우수하지 않았음.",
                "limits": "소규모 비임상 표본·짧은 추적·탐색적 연구임. 자신을 칭찬한 문장은 훈련 참여나 높은 자기연민 점수, 회복 또는 치료 효과의 증거가 아님.",
            },
        ],
    },
]


def research_context() -> dict[str, object]:
    return {"version": CORPUS_VERSION, "studies": deepcopy(_STUDIES),
            "interpretation_guidance": evidence_context("report")}


def passage_ids() -> dict[str, set[str]]:
    return {study["id"]: {p["id"] for p in study["passages"]} for study in _STUDIES}
