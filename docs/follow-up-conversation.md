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
    "reply": "우산을 같이 쓴 순간이 기억에 남았구나. 그때 나눈 말 중 남기고 싶은 말이 있어?",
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

모델 오류·시간 초과·검증 실패가 재시도 후에도 이어지면 HTTP `503`을 반환함. 정해진 대체 문구를 성공한 AI 답변으로 저장하지 않도록 변경함. 일반 서버의 기존 작업 큐가 실패를 재시도하며, 소진하면 실패 상태를 반환함. 정상 응답은 `llm` 또는 안전 지원 `safety`임.

이전 AI 답변과 공백·문장부호를 제외하고 동일하면 전체 전달 이력과 함께 재작성함. 재작성도 반복되면 성공 처리하지 않음. 최근 이력 범위 밖의 반복이나 의미만 유사한 답변까지 감지하는 것은 아님.

대화 생성 출력 한도는 1,024토큰, 재작성은 768토큰임. Gemini 2.5 Flash/Flash-Lite에서만 대화 요청의 thinking budget을 0으로 지정함. 다른 모델에는 강제로 적용하지 않음. 제공사가 `MAX_TOKENS` 또는 차단 종료 사유를 반환하면 부분 응답을 사용하지 않음. [Google thinking 설정 문서](https://ai.google.dev/gemini-api/docs/generate-content/thinking) 참고함.

로그에는 `finish_reason`, 출력·thinking 토큰 수, `mode=llm`, 이력 메시지 수와 재시도 실패를 기록함. 이 진단 로그에는 사용자 본문이나 API 키를 넣지 않음. 운영 장애 원인은 해당 시점 로그로 별도 확인해야 함.

오류는 `{ "detail": "..." }` 형식이며 요청 형식 오류는 `422`, 인증 실패는 `401`, 본문 초과는 `413`임.

## 분석 근거가 부족한 입력

대화 생성 시 모델이 이전 대화와 이번 메시지의 의미를 함께 확인함. 내부 구조화 결과에 `input_status=understood|unclear`를 요구함. `unclear`이면 모델이 작성한 감정 해석을 버리고 다시 표현하거나 멈출 수 있다는 안내를 반환함. 이 안내는 반복 문장 재작성 대상에서 제외하여 근거 없는 감정을 추가하지 않음. 짧은 말·욕설·다른 주제 자체는 차단하지 않으며, 안전 신호 검사는 이 처리보다 먼저 수행함. 앱 응답 구조는 변경하지 않음.
