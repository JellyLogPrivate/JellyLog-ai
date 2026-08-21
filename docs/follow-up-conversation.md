# 이어서 대화 API

질문에 답한 뒤 사용자가 더 이야기하고 싶을 때 사용하는 API임. AI 서버는 대화 내용을 저장하지 않음. 일반 서버가 `conversation_id`별 최근 대화 이력을 보관하고 매 요청마다 전달해야 함.

## 첫 응답 요청

```http
POST /api/v1/conversations/reply
Content-Type: application/json
```

`INTERNAL_API_KEY`를 설정한 서버는 `X-AI-Server-Key: <internal-api-key>` 헤더 필요함.

```json
{
  "conversation_id": "daily-20260820-001",
  "user_name": "서연",
  "daily_question": "오늘 퇴근길에 가장 오래 남은 장면이 있었어?",
  "messages": [],
  "user_message": "비가 와서 우산을 같이 쓴 순간이 기억에 남아."
}
```

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `conversation_id` | 문자열 | X | 일반 서버가 관리하는 대화 식별자임. AI 서버는 저장하거나 모델에 전달하지 않음 |
| `user_name` | 문자열 | O | 사용자 이름임 |
| `daily_question` | 문자열 | O | 처음 답한 오늘의 질문임 |
| `messages` | 배열 | O | 이번 메시지 전까지의 이전 턴임. 최대 6개이며 `user`, `assistant` 순서의 완결된 쌍으로 보냄 |
| `user_message` | 문자열 | O | 사용자가 방금 보낸 답변 또는 후속 메시지임 |

`messages` 전체는 최대 4,000자, `user_message`는 최대 1,500자임. 원본 대화 전체를 계속 보내지 말고 최근 턴만 보내면 됨. 첫 요청은 `messages: []`로 보내고, 다음 요청부터는 직전 `user_message`, AI의 `reply`를 차례로 넣으면 됨.

## 응답

```json
{
  "success": true,
  "message": "대화 응답이 생성되었습니다.",
  "data": {
    "conversation_id": "daily-20260820-001",
    "reply": "비 오는 퇴근길에 함께한 순간이 따뜻하게 남았나 봐. 그때 어떤 말이나 분위기가 가장 기억나?",
    "generation_mode": "llm",
    "conversation_status": "ongoing",
    "can_continue": true,
    "safety": {
      "level": "normal",
      "message": null,
      "resources": []
    }
  }
}
```

`can_continue`이 `true`면 일반 서버가 사용자 답변과 `reply`를 저장한 뒤, 다음 메시지를 `messages`에 넣어 다시 요청하면 됨.

안전 관련 표현이 감지되면 모델을 호출하지 않음. 이때 `generation_mode`는 `safety`, `conversation_status`는 `safety_support`, `can_continue`은 `false`임. 일반 대화 UI 대신 `safety.message`, `109`, `112 또는 119` 안내를 바로 표시해야 함.

모델 오류·시간 초과·안전하지 않은 출력은 `generation_mode: "fallback"`의 중립 응답으로 바뀜. 오류는 `{ "detail": "..." }` 형식이며 요청 형식 오류는 `422`, 인증 실패는 `401`, 본문 초과는 `413`임.
