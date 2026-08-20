# 음성 분석 API

## 요청

```http
POST /api/v1/voice/analyze
Content-Type: multipart/form-data
```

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
    "analysis_notice": "이 결과는 녹음 환경과 개인차에 영향을 받는 참고용 음향 지표이며, 정신건강 상태를 진단하거나 판단하지 않습니다."
  }
}
```
