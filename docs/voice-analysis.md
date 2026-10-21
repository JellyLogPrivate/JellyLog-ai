# 음성 분석 API

논문별 적용 범위·산식·품질 기준·검증 한계는 [음성 분석 근거](voice-analysis-evidence.md)에 정리함. 현재는 연구 참고형 기술적 관찰 도구이며 임상 검증된 상태 판별기가 아님.

신규 응답은 `analysis_version: descriptive-acoustics-v3`이며 `methodology`에 참고 문헌·계산 설정·한계를 제공함. `metrics.articulation_rate_eojeol_per_second`는 발화 추정 시간 기준, `metrics.speaking_rate_eojeol_per_second`는 쉼을 포함한 전체 녹음 기준 어절 속도임. 아래는 기존 필드 중심 응답 예시이며 신규 필드 전체 형식은 `/openapi.json`에서 확인 가능함.

피치 중앙값과 변화폭은 유효한 추정 프레임이 3개 이상일 때만 반환함. 0~2개이면 두 값 모두 `null`이며 발화 추정 길이가 0.5초 이상인 결과에는 피치 부족 안내와 `quality=low`를 적용함. 기존 발화 부족 결과는 `quality=insufficient`를 유지함. `methodology.parameters`의 `pitch_sampled_frame_count`, `pitch_valid_frame_count`, `minimum_valid_pitch_frames`로 실제 추정 시도·유효 프레임 수와 최소 표시 기준을 확인할 수 있음. 프레임 수는 정확도 확률이나 임상 신뢰도가 아님.

`v2`는 유효 피치 1~2개에서도 중앙값을 반환할 수 있었으므로 새 품질 정책과 구분해 `v3`로 올림. 기존 저장값의 버전은 변경하지 않으며 `v2` 기준선과 `v3` 결과는 비교하지 않음.

## 요청

에너지 기반 발화 추정 길이만으로 전사를 거절하지 않음. WAV PCM이 전부 0인 완전 무음은 전사 호출 없이 거절하고, 신호가 있는 낮은 음량·짧은 발화는 서버 전사를 시도함. 인식 결과가 비어 있으면 계속 422로 거절함. 전사에 성공해도 음향 품질을 `good`으로 올리지 않으며, 발화 추정이 부족하면 속도는 `null`로 유지함.

모바일 M4A는 파일 끝에 `moov` 메타데이터를 둘 수 있으므로 FFmpeg 입력을 `cache:pipe:0`으로 읽음. 단순 `pipe:0`은 파일 내부 재탐색이 불가능해 정상 파일도 디코딩 실패할 수 있음. 입력 탐색용 임시 디스크 캐시는 요청별 임시 디렉터리를 사용하고 성공·실패·시간 초과 후 정리함. 읽기 전진 한도는 업로드 바이트 수로 제한하며, 기존 파일 크기·분석 시간·동시성 제한을 유지함. `cache,pipe`만 허용하고 외부 파일·네트워크 입력 프로토콜은 허용하지 않음. [FFmpeg cache 프로토콜](https://ffmpeg.org/ffmpeg-protocols.html#cache) 참고함.

```http
POST /api/v1/voice/analyze
Content-Type: multipart/form-data
```

`INTERNAL_API_KEY`를 설정한 서버는 `X-AI-Server-Key: <internal-api-key>` 헤더 필요함.

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| `audio` | 파일 | O | WAV, MP3, M4A, AAC, OGG, OPUS, WebM 음성 파일 |
| `transcript` | 문자열 | X | 구버전 호환용 필드임. 현재는 무시하고 서버에서 직접 전사함 |

```bash
curl -X POST "http://localhost:8000/api/v1/voice/analyze" \
  -F "audio=@answer.m4a;type=audio/mp4"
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
    "transcript_source": "server",
    "transcript": "오늘은 조금 피곤했지만 점심은 맛있게 먹었어요",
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

FFmpeg로 음성을 PCM으로 한 번 디코딩하여 음량·무음·쉼·피치 지표를 계산함. 정규화한 WAV를 Gemini로 전달해 원래 언어로 전사함. 전사문과 추정 발화 길이로 초당 어절 수를 계산함. 에너지 기반 발화 추정이므로 실제 발화와 다를 수 있음.

원본 음성은 앱/일반 서버/AI 서버 외에 외부 제공사인 Google Gemini로 전송됨. 서비스의 음성 처리 동의·개인정보 안내에 외부 제공사 전사 처리가 포함되어 있는지 운영 전 확인 필요함. 이 서버는 음성 파일을 영구 저장하지 않으며 Gemini Files API 업로드도 사용하지 않음. 제공사의 데이터 처리 정책과는 별개임.

일반 서버는 `transcript_source=server`인 전사문을 답변 본문으로 저장하고 음향 분석 JSON과 함께 보관함. 전사문으로 초기 AI 답변 작업도 생성함. 빈 전사문·실패 시 임의의 '음성 답변' 문구로 저장하지 않음. 전사 결과는 인식 오류가 있을 수 있음.

`quality`가 `good`인 결과만 리포트의 음성 집계 후보로 사용함. 음성 지표만으로 감정·건강 상태를 판단하지 않음.

기존 `GEMINI_API_KEY`, `GEMINI_MODEL`, FFmpeg를 사용함. 별도 로컬 STT 모델 설치는 필요 없음. 전사 대기와 호출은 `AUDIO_TRANSCRIPTION_TIMEOUT_SECONDS`(기본 25초) 제한을 공유함. 기본 음향 분석 20초 및 전사 25초 예산을 고려해 일반 서버와 앱은 60초 타임아웃을 유지함. 설정을 늘리면 상위 요청 제한도 함께 검토해야 함. 전사 요청은 기존 LLM 동시 실행 제한을 공유함.

기본 업로드 10MB·녹음 180초 제한을 유지함. 정규화 WAV가 14MiB를 넘으면 인라인 요청 크기 보호를 위해 413으로 거절함. 생성이 잘린 전사문과 5,000자 초과 결과는 사용하지 않음.

AI 서버를 먼저 배포하고 일반 서버를 배포함. 기존 DB JSON 컬럼을 사용하므로 마이그레이션은 필요 없음. 이미 저장된 과거 '음성 답변' 기록은 원본 파일이 없어 자동 복구하지 않음.

오류는 `{ "detail": "..." }` 형식으로 반환함. 파일 형식 오류는 `415`, 빈 파일·발화 부족·빈 전사문은 `422`, 크기 초과는 `413`, 시간 초과는 `408`, 대기열 포화는 `503`, 전사 제공사 오류·잘못된 전사 결과는 `502`임.

422 처리 실패에는 `X-Voice-Error-Code` 헤더로 `AUDIO_EMPTY`, `AUDIO_TOO_SHORT`, `AUDIO_DECODE_FAILED`, `NO_SPEECH_DETECTED`, `TRANSCRIPT_EMPTY`를 구분함. 요청 필드 검증 오류는 FastAPI의 기존 `detail` 배열 형식임. 모든 422가 파일 형식 오류인 것은 아님. 일반 서버는 안전한 코드에 대응하는 안내만 앱에 표시하고, 로그에는 요청 ID·상태·사유 코드를 남김. 음성·전사문·제공사 임의 응답 본문은 로그에 남기지 않음.
