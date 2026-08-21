# 음성 분석 API

## 요청

```http
POST /api/v1/voice/analyze
Content-Type: multipart/form-data
```

`INTERNAL_API_KEY`를 설정한 서버는 `X-AI-Server-Key: <internal-api-key>` 헤더 필요함.

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `audio` | 파일 | O | WAV, MP3, M4A, AAC, OGG, OPUS, WebM 음성 파일 |
| `transcript` | 문자열 | X | 말하기 속도 계산에 사용할 전사문 |

```bash
curl -X POST "http://localhost:8000/api/v1/voice/analyze" \
  -F "audio=@answer.m4a;type=audio/mp4" \
  -F "transcript=오늘은 조금 피곤했지만 점심은 맛있게 먹었어요"
```

## 응답

```json
{
  "success": true,
  "message": "음성 분석이 완료되었습니다.",
  "data": {
    "format": "m4a",
    "sample_rate_hz": 16000,
    "quality": "good",
    "quality_notes": [],
    "transcript_source": "client",
    "metrics": {
      "duration_seconds": 15.0,
      "speech_duration_seconds": 11.2,
      "silence_ratio": 0.25,
      "long_pause_count": 1,
      "long_pause_duration_seconds": 0.8,
      "average_loudness_dbfs": -28.5,
      "noise_floor_dbfs": -50.0,
      "signal_to_noise_db": 21.5,
      "clipping_ratio": 0.0,
      "speaking_rate_words_per_second": 2.1,
      "pitch_median_hz": 185.0,
      "pitch_range_hz": 42.0
    },
    "analysis_notice": "이 결과는 녹음 환경과 개인차에 영향을 받는 참고용 음향 지표이며, 발화 구간도 소리 크기 기반 추정치입니다. 정신건강 상태를 진단하거나 판단하지 않습니다."
  }
}
```

원본 음성은 분석 처리 뒤 영구 저장하지 않음. `quality`가 `good`인 결과만 리포트의 음성 집계 후보로 사용함. 음성 지표만으로 감정·건강 상태를 판단하지 않음.

오류는 `{ "detail": "..." }` 형식으로 반환함. 파일 형식 오류는 `415`, 빈 파일·수치 오류는 `422`, 파일 또는 본문 초과는 `413`, 처리 시간 초과는 `408`, 작업 대기열 포화는 `503`임.
