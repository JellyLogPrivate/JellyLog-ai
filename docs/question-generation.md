# 질문 생성 API

## 요청

```http
POST /api/v1/questions/daily
Content-Type: application/json
```

`INTERNAL_API_KEY`를 설정한 서버는 아래 헤더 필요함.

```http
X-AI-Server-Key: <internal-api-key>
```

```json
{
  "user_name": "서연",
  "category": "휴식",
  "time_zone": "22시 (밤)",
  "past_context": "어제 야근해서 피곤하다고 했음",
  "self_check_context": {
    "result_level": "CARE",
    "requires_immediate_support": false
  }
}
```

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `user_name` | 문자열 | O | 사용자 이름 |
| `category` | 문자열 | X | 질문 카테고리, 기본값 `휴식`임 |
| `time_zone` | 문자열 | X | 질문 생성 시간대, 기본값 `22시 (밤)`임 |
| `past_context` | 문자열 | X | 일반 서버가 전달하는 이전 대화·기록 요약임 |
| `self_check_context` | 객체 | X | 최신 자가진단의 최소 요약임. 원문 답변·점수는 포함하지 않음 |

`self_check_context.result_level`은 `LOW`, `CARE`, `HIGH` 중 하나임. `CARE`, `HIGH`는 질문의 부담과 말투만 조절함. 자가진단·점수·등급·결과를 질문에 노출하지 않음.

`requires_immediate_support`가 `true`면 모델을 호출하지 않고 지원 우선 질문과 도움 정보를 반환함. 일반 서버는 최신 완료 결과면 이 API 호출보다 안전 지원 화면을 먼저 반환함. 이 처리는 AI 서버의 방어적 안전장치임.

## 응답

```json
{
  "success": true,
  "message": "질문이 성공적으로 생성되었습니다.",
  "data": {
    "user_name": "서연",
    "category": "휴식",
    "time_zone": "22시 (밤)",
    "question": "오늘 퇴근 후 잠깐이라도 마음이 편해진 순간이 있었어?",
    "generation_mode": "llm",
    "safety": {
      "level": "normal",
      "message": null,
      "resources": []
    }
  }
}
```

`generation_mode`는 `llm`, `fallback`, `safety` 중 하나임. `fallback`은 모델 응답을 사용하지 못해 기본 질문을 반환한 경우임. `safety`는 이전 맥락의 안전 관련 표현 또는 `requires_immediate_support`를 감지해 모델을 호출하지 않고 지원 우선 질문을 반환한 경우임. 이때 `safety.level`은 `support`이고 `safety.message`, `safety.resources`에 `109`, `112 또는 119` 도움 정보가 포함됨. 일반 서버는 `generation_mode == "safety"` 또는 `safety.level == "support"`를 일반 질문처럼 표시하지 않고 즉시 안전 지원 화면으로 처리해야 함.

오류는 `{ "detail": "..." }` 형식으로 반환함. 잘못된 요청은 `422`, 인증 실패는 `401`, 본문 초과는 `413`임.
