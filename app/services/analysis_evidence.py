"""Small, reviewed research summaries for analysis prompts; no runtime retrieval."""

from copy import deepcopy


EVIDENCE_VERSION = "analysis-evidence-2026-10-21-v1"

# These are paraphrases of the named sections, not quotations or product validation.
_STUDIES = {
    "fisher2018-individual-generalization": {
        "id": "fisher2018-individual-generalization",
        "title": "Lack of group-to-individual generalizability is a threat to human subjects research",
        "doi": "10.1073/pnas.1711978115",
        "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC6142277/",
        "population": "미국·네덜란드의 기존 반복측정 자료 6개; 임상·비임상 표본을 포함함.",
        "design": "개인 내 변동·상관과 집단 간 변동·상관을 비교한 재분석; Method, Discussion 확인.",
        "findings": "집단의 변동·상관 추정이 개별 참여자의 추정과 일관되게 일치하지 않았음.",
        "application": "집단 문헌은 가능한 관점을 제공함. 사용자가 기록한 사실과 개인에게 적용한 잠정 해석을 구분함.",
        "limits": "개인 기록의 원인·성격·질환·미래나 AI 해석의 정확도를 확정하는 근거가 아님. 집단의 상관관계를 개인의 인과관계로 바꾸지 않음.",
    },
    "levygigi2022-affect-labeling": {
        "id": "levygigi2022-affect-labeling",
        "title": "Affect labeling: The role of timing and intensity",
        "doi": "10.1371/journal.pone.0279303",
        "url": "https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0279303",
        "population": "캠퍼스와 주변에서 모집한 비임상 표본; 실험 1은 63명, 실험 2는 79명.",
        "design": "불쾌 사진을 보며 두 감정 이름 중 선택하는 실험; Participants, Results, General discussion 확인.",
        "findings": "실험 2에서 감정 명명은 강한 불쾌 자극의 괴로움을 줄였지만 낮은 강도에서는 증가시켰음.",
        "application": "감정 명명·성찰을 항상 유익한 필수 단계로 요구하지 않음. 사용자의 모름·생략·중단 의사를 존중함.",
        "limits": "사진 자극·제한된 감정 선택 실험임. 한국어 자유 기록, AI 질문 횟수, 상담·치료 효과를 검증하지 않았음. 사용자가 말하지 않은 감정을 대신 판정하지 않음.",
    },
    "milkman2011-action-planning": {
        "id": "milkman2011-action-planning",
        "title": "Using implementation intentions prompts to enhance influenza vaccination rates",
        "doi": "10.1073/pnas.1103170108",
        "url": "https://pmc.ncbi.nlm.nih.gov/articles/PMC3127912/",
        "population": "미국 한 기업의 접종 대상 직원 3,272명; 당시 연령 또는 만성질환 기준을 충족함.",
        "design": "접종 안내 우편의 계획 프롬프트를 비교한 무작위 현장 실험; Methods, Results, Discussion 확인.",
        "findings": "날짜와 시간을 쓰게 한 조건은 실제 접종을 늘렸고 날짜만 쓰게 한 조건의 차이는 유의하지 않았음.",
        "application": "사용자가 실행 방법을 원하면 상황에 맞는 행동과 실행 시점을 구체화하는 작성 구조를 참고함.",
        "limits": "특정 접종 행동에 대한 결과임. 감정 개선·증상 완화·JellyLog 조언 효과나 모든 행동의 성공을 보장하지 않음. 행동 수·시간 길이·질문 수는 제품 선택이지 연구 결과가 아님.",
    },
    "menne2026-speech-transfer": {
        "id": "menne2026-speech-transfer",
        "title": "Validating objective and scalable speech markers of depression across two independent psychiatric cohorts",
        "doi": "10.1186/s12991-026-00691-0",
        "url": "https://link.springer.com/article/10.1186/s12991-026-00691-0",
        "population": "독일 두 임상 코호트의 총 135명; 우울장애 환자 64명과 대조군 71명, 독일어 사건 이야기 과제.",
        "design": "한 코호트에서 학습한 음성 모델을 독립 코호트에서 평가; Abstract, Methods, Discussion 확인.",
        "findings": "외부 코호트 ROC-AUC는 0.63이었고 jitter·shimmer의 집단 차이는 장소에 따라 일관되지 않았음.",
        "application": "음향 관측을 심리 상태 판정과 분리하고 녹음 조건·과제·언어·표본에 따른 해석 한계를 유지함.",
        "limits": "이 앱의 한국어 음향 산식이나 감정·우울 판별을 검증하지 않음. ROC-AUC를 정확도 63%나 개인의 우울 확률로 표현하지 않음. 단일 음향 변화로 감정·질환·회복을 판정하지 않음.",
    },
}

_COMMON_PRINCIPLES = [
    "문헌은 일반적인 연구 배경임. 이 서비스의 정확도·임상 타당도·사용자 효과가 검증됐다는 뜻이 아님.",
    "사용자 표현·측정된 사실·잠정 해석·실용적 제안을 구분하고, 없는 원인·감정·진단·회복을 만들어내지 않음.",
    "관련 문헌이 적용되지 않으면 연결을 강제하지 않음. 일반 제안을 특정 논문의 입증된 개인 효과로 포장하거나 출처·효과 크기를 지어내지 않음.",
]

_DOMAIN_STUDIES = {
    "conversation": (
        "fisher2018-individual-generalization",
        "levygigi2022-affect-labeling",
        "milkman2011-action-planning",
    ),
    "emotion": (
        "fisher2018-individual-generalization",
        "levygigi2022-affect-labeling",
    ),
    "voice": (
        "fisher2018-individual-generalization",
        "menne2026-speech-transfer",
    ),
    "report": (
        "fisher2018-individual-generalization",
        "levygigi2022-affect-labeling",
    ),
}


def evidence_context(domain: str) -> dict[str, object]:
    """Return an independent, domain-specific context from reviewed static sources.

    Supported domains are conversation, emotion, voice, and report. Unknown
    domains raise ValueError rather than silently receiving unrelated evidence.
    """
    if domain not in _DOMAIN_STUDIES:
        raise ValueError(f"Unsupported evidence domain: {domain}")
    return deepcopy(
        {
            "version": EVIDENCE_VERSION,
            "principles": _COMMON_PRINCIPLES,
            "studies": [_STUDIES[study_id] for study_id in _DOMAIN_STUDIES[domain]],
        }
    )


def add_live_evidence(library: dict, result: dict) -> dict:
    """Freeze retrieved abstracts with the reviewed library for one request."""
    snapshot = deepcopy(library)
    snapshot["live_search"] = {key: result[key] for key in ("version", "status", "scope", "retrieval") if key in result}
    if result.get("status") == "available":
        known_ids = {study["id"] for study in snapshot["studies"]}
        snapshot["studies"].extend(deepcopy([
            study for study in result.get("studies", []) if study["id"] not in known_ids
        ]))
    return snapshot
