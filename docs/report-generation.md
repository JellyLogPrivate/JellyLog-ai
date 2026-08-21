# 리포트 생성 API

## 요청

```http
POST /api/v1/reports/generate
Content-Type: application/json
```

`INTERNAL_API_KEY`를 설정한 서버는 `X-AI-Server-Key: <internal-api-key>` 헤더 필요함.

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

`entries`는 1~60개임. 텍스트는 기록당 1,500자, 전체 15,000자까지 가능함. `id`는 중복 불가하며 영문·숫자·`.`, `_`, `:`, `-`만 사용함. 기간은 최대 31일이고 모든 기록 날짜가 기간 안에 있어야 함. 원본 음성은 보내지 않고 음성 분석 API의 `data`만 전달함.

## 응답

```json
{
  "success": true,
  "message": "리포트가 생성되었습니다.",
  "data": {
    "status": "complete",
    "generation_mode": "llm",
    "period": {
      "type": "monthly",
      "start_date": "2026-08-01",
      "end_date": "2026-08-31",
      "label": "8월"
    },
    "coverage": {
      "entry_count": 3,
      "days_with_entries": 3,
      "text_entry_count": 3,
      "self_check_entry_count": 2,
      "included_voice_entry_count": 1,
      "voice_comparison_available": false,
      "limitations": []
    },
    "report": {
      "title": "기록을 돌아본 8월",
      "opening": "이번 기간에 남긴 기록을 차분히 정리했어요.",
      "observations": [
        {
          "category": "기록 흐름",
          "text": "업무 뒤 피로를 언급한 기록이 이어졌어요.",
          "evidence_entry_ids": ["opaque-record-001"],
          "confidence": "limited"
        }
      ],
      "recurring_themes": [],
      "restorative_moments": [],
      "reflection_question": "이번 기간에 잠깐 숨이 놓였던 순간은 언제였어?",
      "notice": "이 리포트는 사용자가 남긴 기록을 돌아보기 위한 참고용 요약이며, 정신건강 상태를 진단하거나 판단하지 않습니다."
    },
    "voice_observation": {
      "included_record_count": 1,
      "comparison_available": false,
      "metrics": {
        "median_silence_ratio": 0.25,
        "median_speaking_rate_words_per_second": 2.1,
        "median_long_pause_count": 1.0,
        "median_pitch_hz": 185.0
      },
      "summary": "분석 가능한 음성 기록이 1건 있어요. 기간별 변화를 말하기에는 비슷한 환경의 녹음이 조금 더 필요해요.",
      "limitations": ["음성 지표는 녹음 환경과 개인차의 영향을 받으며, 감정이나 건강 상태를 판단하는 근거가 아닙니다."]
    },
    "safety": {
      "level": "normal",
      "message": null,
      "resources": []
    }
  }
}
```

`status`는 `complete`, `insufficient_data`, `safety_support` 중 하나임. `generation_mode`는 `llm`, `fallback`, `safety` 중 하나임. `safety_support`는 안전 관련 표현을 감지한 경우이며 모델을 호출하지 않고 도움 안내를 우선 반환함.

`recurring_themes` 항목은 서로 다른 2개 이상 기록 ID가 근거로 확인될 때만 반환함. `restorative_moments`는 단일 기록 근거도 가능함.

`voice_analysis.quality == "good"`인 기록만 음성 집계 후보임. 음성 수치는 감정·건강 상태를 판단하는 근거가 아님.

오류는 `{ "detail": "..." }` 형식으로 반환함. 요청 형식 오류는 `422`, 인증 실패는 `401`, 본문 초과는 `413`임.
