# 공통 분석 근거와 적용 범위

원문 확인일: 2026-10-21. 자료집 버전: `analysis-evidence-2026-10-21-v1`.

`app/services/analysis_evidence.py`는 검토한 논문의 연구 대상·설계·결과·적용 범위·한계를 함께 제공함. 내용은 원문 인용이 아닌 요약이며, 논문을 학습시켰거나 JellyLog의 정확도·임상 타당도·상담 효과를 입증했다는 의미가 아님. 모델 검토와 자동 테스트도 실제 사용자 효과 검증을 대신하지 않음.

## 확인한 원문

| 연구 | 확인 절과 좁은 발견 | 서비스에서 참고하는 범위와 한계 |
| --- | --- | --- |
| Fisher, Medaglia & Jeronimus (2018), *Lack of group-to-individual generalizability is a threat to human subjects research*. DOI: `10.1073/pnas.1711978115`. [공개 원문](https://pmc.ncbi.nlm.nih.gov/articles/PMC6142277/) | Method·Discussion. 미국·네덜란드의 반복측정 자료 6개를 재분석했으며 집단과 개인의 변동·상관이 일관되게 일치하지 않았음. | 모든 경로에서 집단 연구를 개인의 원인·상태·미래로 확정하지 않는 원칙에 참고함. 개인 기록 분석의 정확도를 검증한 연구가 아님. |
| Levy-Gigi & Shamay-Tsoory (2022), *Affect labeling: The role of timing and intensity*. DOI: `10.1371/journal.pone.0279303`. [PLOS 원문](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0279303) | Participants·Results·General discussion. 비임상 표본의 사진 자극 실험 두 개, 각 63명·79명. 감정 명명은 강한 불쾌 자극에서는 괴로움을 줄였지만 낮은 강도에서는 증가시켰음. | 감정 명명·성찰을 필수 단계로 강요하지 않는 설계에 참고함. 두 감정 중 선택하는 실험이며 한국어 자유 기록이나 AI 질문 수·대화 효과를 직접 검증하지 않았음. CC BY 공개 자료임. |
| Milkman et al. (2011), *Using implementation intentions prompts to enhance influenza vaccination rates*. DOI: `10.1073/pnas.1103170108`. [공개 원문](https://pmc.ncbi.nlm.nih.gov/articles/PMC3127912/) | Methods·Results·Discussion. 미국 한 기업의 접종 대상 직원 3,272명을 무작위 배정함. 날짜와 시간을 쓰는 프롬프트는 실제 접종을 늘렸으며 날짜만 제시한 조건은 유의하지 않았음. | 사용자가 해결 방법을 원할 때 행동·실행 시점을 구체화하는 구조에 참고함. 감정 개선이나 모든 행동의 실행을 보장하지 않음. 권장 행동 수·소요 시간·질문 수는 제품 규칙이며 논문의 결과가 아님. |
| Menne et al. (2026), *Validating objective and scalable speech markers of depression across two independent psychiatric cohorts*. DOI: `10.1186/s12991-026-00691-0`. [출판사 원문](https://link.springer.com/article/10.1186/s12991-026-00691-0) | Abstract·Methods·Discussion. 독일어 사건 이야기 과제, 두 임상 코호트 총 135명. 독립 코호트 ROC-AUC는 0.63이었으며 jitter·shimmer 관계는 장소별로 일관되지 않았음. | 음향 지표의 녹음 조건·과제·언어·표본 한계에 참고함. ROC-AUC는 정확도나 개인 확률이 아님. 이 앱의 산식이나 한국어 감정·우울 판별을 검증한 결과가 아님. |

## 입력과 API

```python
from app.services.analysis_evidence import EVIDENCE_VERSION, evidence_context

context = evidence_context("conversation")
```

`evidence_context(domain: str) -> dict[str, object]`는 `version`, `principles`, `studies`를 반환함. 각 연구는 `id`, `title`, `doi`, `url`, `population`, `design`, `findings`, `application`, `limits`를 포함함. 반환값은 매번 깊은 복사되므로 호출부가 수정해도 다른 요청의 자료에 영향을 주지 않음. 모르는 domain은 `ValueError`로 거부함.

| domain | 포함 연구 |
| --- | --- |
| `conversation` | Fisher, Levy-Gigi, Milkman |
| `emotion` | Fisher, Levy-Gigi |
| `voice` | Fisher, Menne |
| `report` | Fisher, Levy-Gigi; 기존 리포트 전용 자료집과 함께 사용 가능함 |

자료집 자체는 작은 정적 입력이며 요청 시 웹 검색·논문 다운로드를 하지 않음. 사용자 기록을 검색 서비스에 보내지 않음. 감정 분석은 별도 모델 검토 호출을 추가하며 기존 제공사·시간 예산을 사용함([감정 분석 검토](report-generation.md#원문-근거의-별도-검토)). 논문 목록의 제공과 실제 출력의 근거 적합성은 별도이므로 호출부는 연구 대상·설계·한계까지 함께 전달해야 함. 관련 없는 문헌을 억지로 연결하지 않으며 일반적인 실용 제안을 특정 논문에서 입증된 개인 효과로 표현하지 않음.

출력에서는 사용자 원문과 관측값을 우선하며, 해석은 잠정적으로 작성함. 자유 기록의 모델 수치·자가점검 제품 점수·음향 관측을 검증된 심리검사나 진단 결과로 바꾸지 않음. 사용자에게 문헌을 표시할 때에는 존재하는 자료집 출처와 그 연구의 범위만 사용하고 개인에게 효과를 보장하는 인용을 만들지 않음.
