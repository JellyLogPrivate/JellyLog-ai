`POST /api/v1/reports/generate`는 일반 서버가 전달한 데이터를 바탕으로 회고 리포트 생성.


## 요청 예시

```json
{
  "period": {
    "type": "monthly",
    "start_date": "2026-08-01",
    "end_date": "2026-08-31",
    "label": "8월"
  },
  "entries": [
    {
      "id": "opaque-record-001",
      "date": "2026-08-03",
      "source": "daily_answer",
      "question": "오늘 업무 보면서 유독 마음이 답답했던 순간이 있었어?",
      "text": "회의가 길어져서 퇴근 뒤에 많이 피곤했어요.",
      "self_check": {"mood": 2, "energy": 2},
      "emotion_tags": ["피로", "업무"],
      "voice_analysis": {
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
          "clipping_ratio": 0,
          "speaking_rate_words_per_second": 2.1,
          "pitch_median_hz": 185.0,
          "pitch_range_hz": 42.0
        }
      }
    }
  ],
  "comparison": {
    "period_label": "직전 4주",
    "entry_count": 8,
    "days_with_entries": 6,
    "average_mood": 3.1,
    "average_energy": 2.8,
    "voice_baseline": {
      "good_sample_count": 4,
      "median_silence_ratio": 0.31,
      "median_speaking_rate_words_per_second": 2.4,
      "median_long_pause_count": 1.0
    }
  }
}
```

## 제한 및 검증

- 기간: 최대 31일, `weekly`는 최대 7일
- 기록: 1~60개
- 기록 1개당 텍스트: 최대 1,500자
- 전체 텍스트: 최대 15,000자
- 모든 기록의 날짜는 `period` 안에 있어야 하며 ID는 중복될 수 없음.
- `self_check.mood`, `self_check.energy`는 사용자가 직접 선택한 1~5점 값. 음성이나 텍스트에서 추론하지 않음.

`voice_analysis.quality == "good"`인 기록만 음성 집계에 포함. 음성 수치 요약은 리포트 본문과 분리해 반환하며, 감정·우울·위험 신호를 판단하는 지표로 사용하지 않음.

## 응답 동작

`data.status` 값은 아래 중 하나입니다.

- `complete`: 텍스트 기록이 충분합니다. 모델이 검증된 리포트를 만들거나 안전한 기본 리포트를 반환.
- `insufficient_data`: 텍스트 기록이 3개 미만입니다. 변화 추이를 단정하지 않는 제한적인 기본 요약을 반환.
- `safety_support`: 전달된 텍스트에서 긴급한 자해·자살 의도 표현이 확인됐습니다. 모델을 호출하지 않고 즉시 도움 안내를 우선 반환.

`generation_mode`는 `llm`, `fallback`, `safety` 중 하나입니다.

일반 리포트에는 아래 안내 문구가 항상 포함됩.

> 이 리포트는 사용자가 남긴 기록을 돌아보기 위한 참고용 요약이며, 정신건강 상태를 진단하거나 판단하지 않습니다.

`safety_support` 응답에는 자살예방 상담전화(`109`)와 긴급 도움(`112` 또는 `119`)을 포함. 이 리포트 단계의 검사는 보조 수단이므로, 일반 서버는 사용자가 기록을 저장하는 시점에도 별도의 실시간 안전 처리 흐름을 운영함..

## 설정값

- `REPORT_OLLAMA_TIMEOUT`: 리포트 LLM 제한 시간(초), 기본값 `15`
- `MAX_REPORT_GENERATION_RETRIES`: 유효한 출력 재시도 횟수, 기본값 `1`
- `OLLAMA_MODEL`: 기본값 `gemma4:e4b-it-qat`

## 로컬 검증

```bash
venv/bin/python -m unittest tests.test_report_service tests.test_report_endpoint -v
```
