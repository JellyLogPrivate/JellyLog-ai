# Stateless report-generation API

`POST /api/v1/reports/generate` creates one Korean reflection report from data supplied by the general server.

The AI server does **not** have a database, does not look up past records, and does not save the request body. The general server owns authentication and storage, then sends the period's records (and optional previous-period aggregates) in each request.

```text
general server database
  -> period records + optional comparison aggregate
  -> POST /api/v1/reports/generate
  -> structured report JSON
  -> general server stores/displays the result
```

Do not send raw audio here. First call `POST /api/v1/voice/analyze`, then attach only its `data` object as `voice_analysis` on a record.

## Request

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

`id` must be an opaque ID issued by the general server; never put a user ID in it. The response uses these IDs only to let the general server trace an observation back to a source record.

## Limits and validation

- Period: maximum 31 days (`weekly` is maximum 7 days)
- Records: 1–60 records
- Text per record: maximum 1,500 characters
- Total text: maximum 15,000 characters
- Every record date must fall within `period` and IDs must be unique
- `self_check.mood` and `self_check.energy` are direct 1–5 user selections; they are never inferred from voice or text.

Only `voice_analysis.quality == "good"` entries are aggregated. The report returns the numerical voice summary separately and never treats voice measurements as emotion, depression, or risk indicators.

## Response behavior

`data.status` is one of:

- `complete`: enough text records were supplied; the model produced a validated report or a safe fallback.
- `insufficient_data`: fewer than three text records were supplied. The API returns a limited, deterministic summary without claiming a trend.
- `safety_support`: an urgent self-harm/suicide-intent phrase was found in the supplied text. The model is not called; the response prioritizes direct support information.

`generation_mode` is `llm`, `fallback`, or `safety`. A fallback is intentional: it is used when the local model times out, produces invalid JSON, mentions diagnostic language, or cites an unknown record ID.

Every normal report includes this fixed notice:

> 이 리포트는 사용자가 남긴 기록을 돌아보기 위한 참고용 요약이며, 정신건강 상태를 진단하거나 판단하지 않습니다.

For `safety_support`, the API returns the Korean suicide-prevention helpline (`109`) and urgent help (`112` or `119`). This report-level check is only a backup; the general server should run its own real-time safety flow when a user saves an individual record.

## Configuration

- `REPORT_OLLAMA_TIMEOUT`: report LLM timeout in seconds, default `15`
- `MAX_REPORT_GENERATION_RETRIES`: valid-output retry count, default `1`
- `OLLAMA_MODEL`: default `gemma4:e4b-it-qat`

## Local verification

```bash
venv/bin/python -m unittest tests.test_report_service tests.test_report_endpoint -v
```
