# 질문 생성 API

## 요청

```http
POST /api/v1/questions/daily
Content-Type: application/json
```

```json
{
  "user_name": "서연",
  "category": "휴식",
  "time_zone": "22시 (밤)",
  "past_context": "어제 야근해서 피곤하다고 했음"
}
```

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `user_name` | 문자열 | O | 사용자 이름 |
| `category` | 문자열 | X | 질문 카테고리, 기본값 `휴식`임 |
| `time_zone` | 문자열 | X | 질문 생성 시간대, 기본값 `22시 (밤)`임 |
| `past_context` | 문자열 | X | 일반 서버가 전달하는 이전 대화·기록 요약임 |

## 응답

```json
{
  "success": true,
  "message": "질문이 성공적으로 생성되었습니다.",
  "data": {
    "user_name": "서연",
    "category": "휴식",
    "time_zone": "22시 (밤)",
    "question": "오늘 퇴근 후 잠깐이라도 마음이 편해진 순간이 있었어?"
  }
}
```
