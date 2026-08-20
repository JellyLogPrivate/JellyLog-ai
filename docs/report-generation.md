# 리포트 생성 API

## 요청

```http
POST /api/v1/reports/generate
Content-Type: application/json
```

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
      "id": "record-001",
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
          "clipping_ratio": 0.0,
          "speaking_rate_words_per_second": 2.1,
          "pitch_median_hz": 185.0,
          "pitch_range_hz": 42.0
        }
      }
    },
    {
      "id": "record-002",
      "date": "2026-08-12",
      "source": "daily_answer",
      "text": "동료와 점심을 먹으며 잠깐 웃었어요.",
      "self_check": {"mood": 3, "energy": 2},
      "emotion_tags": ["관계", "휴식"]
    },
    {
      "id": "record-003",
      "date": "2026-08-22",
      "source": "daily_answer",
      "text": "집에 와서 좋아하는 영상을 보며 쉬었어요.",
      "self_check": {"mood": 3, "energy": 3},
      "emotion_tags": ["휴식"]
    }
  ],
  "comparison": {
    "period_label": "직전 4주",
    "entry_count": 8,
    "days_with_entries": 6,
    "average_mood": 3.1,
    "average_energy": 2.8
  }
}
```

`entries[].voice_analysis`에는 음성 분석 API 응답의 `data` 객체를 넣음. `comparison`은 선택값임.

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
      "self_check_entry_count": 3,
      "included_voice_entry_count": 1,
      "voice_comparison_available": false,
      "limitations": []
    },
    "report": {
      "title": "기록 속 휴식의 순간을 돌아본 8월",
      "opening": "이번 기간에는 업무 뒤 피로를 남긴 기록과 쉬는 순간을 남긴 기록이 함께 있었어요.",
      "observations": [
        {
          "category": "반복된 주제",
          "text": "업무가 길어진 날에 피로를 언급한 기록이 있었어요.",
          "evidence_entry_ids": ["record-001"],
          "confidence": "supported"
        }
      ],
      "recurring_themes": ["휴식", "업무"],
      "restorative_moments": ["동료와 점심을 먹은 시간"],
      "reflection_question": "이번 달에 잠깐이라도 숨이 놓였던 순간은 언제였어?",
      "notice": "이 리포트는 사용자가 남긴 기록을 돌아보기 위한 참고용 요약이며, 정신건강 상태를 진단하거나 판단하지 않습니다."
    },
    "voice_observation": {
      "included_record_count": 1,
      "comparison_available": false,
      "metrics": {
        "median_silence_ratio": 0.28,
        "median_speaking_rate_words_per_second": 2.1,
        "median_long_pause_count": 1.0,
        "median_pitch_hz": 185.0
      },
      "summary": "분석 가능한 음성 기록이 1건 있어요.",
      "limitations": [
        "음성 지표는 녹음 환경과 개인차의 영향을 받으며, 감정이나 건강 상태를 판단하는 근거가 아닙니다."
      ]
    },
    "safety": {
      "level": "normal",
      "message": null,
      "resources": []
    }
  }
}
```
