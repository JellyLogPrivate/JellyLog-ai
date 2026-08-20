# Voice analysis API

`POST /api/v1/voice/analyze` extracts non-diagnostic acoustic features from one short user recording.
Raw audio is decoded and analyzed in memory only; this API does not write it to disk.

## Supported uploads

- WAV, MP3, M4A, AAC, OGG, OPUS, WebM
- Default maximum: 10 MB and 180 seconds
- The API normalizes every input to 16 kHz mono PCM through FFmpeg before analysis.

The runtime image/server must include FFmpeg. Set `FFMPEG_BINARY` when the binary is not available on `PATH`.

## Request

```bash
curl -X POST "http://localhost:8000/api/v1/voice/analyze" \
  -F "audio=@answer.m4a;type=audio/mp4" \
  -F "transcript=오늘은 조금 피곤했지만 점심은 맛있게 먹었어요"
```

`transcript` is optional. If supplied by the client, it is used only to estimate speaking rate as Korean eojeol per second. The response explicitly marks this as `transcript_source: "client"`; do not treat it as a server-verified transcription.

## Response fields

| Field | Meaning |
| --- | --- |
| `speech_duration_seconds` | Speech-like segments detected by an energy-based VAD heuristic. |
| `silence_ratio` | Proportion of non-speech audio. |
| `long_pause_*` | Pauses of at least 0.6 seconds between speech segments. |
| `average_loudness_dbfs` | Average amplitude in detected speech segments. |
| `noise_floor_dbfs`, `signal_to_noise_db` | Approximate signal quality indicators. |
| `pitch_*` | Basic pitch estimates from voiced segments. |
| `quality` | `good`, `low`, or `insufficient`; use this before showing or storing comparative metrics. |

These values vary with microphone, room noise, illness, speaking language, and recording conditions. They must not be displayed as a mental-health diagnosis or used as a standalone risk score.

## Operational limits

- `MAX_AUDIO_UPLOAD_BYTES`: upload byte limit, default `10485760`
- `MAX_AUDIO_DURATION_SECONDS`: maximum decoded duration, default `180`
- `AUDIO_ANALYSIS_TIMEOUT_SECONDS`: FFmpeg/analysis timeout, default `20`
- `MAX_CONCURRENT_AUDIO_ANALYSES`: CPU analysis concurrency, default `2`
- `FFMPEG_BINARY`: FFmpeg path, default `ffmpeg`

## Local verification

```bash
venv/bin/python -m unittest discover -s tests -p 'test_voice_analysis_service.py'
```
