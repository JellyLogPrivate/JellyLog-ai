# 리포트 생성 API

상담사 피드백에 따른 [자기성찰 정책](self-reflection-policy.md)과 [문헌 참고·검증 기준](report-generation-evidence.md)을 적용함. AI가 원문 발췌와 공감 문단 후보를 생성함. 발췌·ID·안전 규칙은 코드로 확인하고, 공감 문단은 별도 모델 검토 통과 시에만 사용함. 빈도·기록일 수는 서버가 집계함. 임상적으로 검증된 심리검사나 진단 기능이 아님.

공개 연구 2편의 원문 발췌·연구 설계·결과·한계를 입력으로 제공함. 선택적으로 시간 제한과 캐시를 사용하는 공개 초록 검색을 추가함([설정과 한계](analysis-evidence.md#빠른-검색과-캐시)). 모델이 연구와 사용자 기록을 연결한 내부 analysis와 리포트 초안을 작성하고, 별도 모델이 연구 근거까지 검토함. analysis의 연구/구절 ID·기록 인용·대안 설명·불확실성은 내부 처리용이며 응답에 추가되지 않음. 사용자 본문에 논문명·출처 설명을 붙이지 않음. 새로운 검색 API 키나 DB는 필요하지 않음.

## 문헌 참고 메타데이터

- 근거 부족 시 내부 `analysis`·`narrative`에 `null`을 허용함. Gemini에 전달하는 JSON Schema에서도 nullable 대안을 유지하며 필드 설명을 전달함. 없는 연구 연결이나 공감 문단을 필수값처럼 채우게 하지 않음.
- 감정 강도에 문자열·불리언을 숫자로 자동 변환하지 않음. 잘못된 모델 출력은 검증 실패로 처리함. 부정 표현, 타인의 감정, 가정, 기록 속 변화·혼합 감정을 구분하도록 프롬프트를 보강함. 실제 해석 정확도 향상은 별도 평가가 필요함.

- 응답에 `data.methodology` 추가함. `version=research-informed-reflection-v1`, `clinical_validation=not_validated`, `standardized_assessment=not_administered`임. 참고 문헌과 적용 범위·한계는 서버에 고정되어 있으며 모델이 생성하지 않음.
- `report.opening_evidence_entry_ids`는 검토를 통과한 AI 도입 문단의 근거 ID임. 서버 집계 문단·안전 안내는 빈 배열임.
- 모델의 사실·안전·공감·혼합 표현 보존·기록 범위·측정 한계·연구 근거 검토가 하나라도 누락되거나 true가 아니면 공감 문단을 버리고 검증된 집계/발췌를 유지함. 모델 판정 자체도 오류 가능성이 있음.
- `coverage.limitations`에 요청 기간 일수와 실제 글 기록일 수를 제공함. 기록 없는 날은 상태를 추정하지 않음.
- 기존 `content_policy`와 점수 산식은 유지함. 감정 분석은 분석 가능 여부를 구분하는 `semantic-v2`임. 방법론 버전은 점수의 임상 검증 버전이 아님.
- NestJS는 기존 앱 계약을 유지하며 `insights`에 서버가 계산한 기록 범위 안내를 추가함. 현재 `methodology`와 도입 문단 근거 ID 전체를 DB·모바일 응답에 전달하는 것은 별도 작업임.

## 문맥 기반 감정 강도 API

```http
POST /api/v1/reports/emotion-analysis
Content-Type: application/json
```

일반 서버가 월간 리포트의 수치 계산 전에 호출하는 내부 API임. 질문·자가진단·원본 음성은 보내지 않고 답변 본문만 전달함.

```json
{
  "entries": [
    {
      "id": "opaque-record-001",
      "text": "오늘 많이 피곤한 날이었다. 최대한 졸지 않으려고 노력한 내 자신에게 칭찬해주고 싶다."
    }
  ]
}
```

`analysis_status=analyzable`일 때 각 강도는 `0~1` 범위임. 여러 감정이 함께 나타날 수 있으며, 진단이나 상태 판정에 사용하지 않음.

```json
{
  "success": true,
  "message": "감정 강도 분석이 완료되었습니다.",
  "data": {
    "analysis_version": "semantic-v2",
    "entries": [
      {
        "id": "opaque-record-001",
        "analysis_status": "analyzable",
        "fatigue": 0.8,
        "stress": 0.1,
        "anxiety": 0.0,
        "low_mood": 0.0,
        "positive_affect": 0.1,
        "self_compassion": 0.7,
        "confidence": 0.9,
        "keywords": ["오늘 많이 피곤한 날이었다."]
      }
    ]
  }
}
```

강도는 호환성을 위해 유지하는 실험적 AI 추정값임. 실제 감정의 강도·정신건강 상태·상담 필요 여부를 판정하지 않음. `keywords`는 원문의 2~30자 완결 문장만 허용하며 감정 이름으로 바꿔 쓰거나 문장 중간을 자르면 제외함. 긴 문장은 축약하지 않고 생략함. 일반 서버가 산식과 수치 저장을 담당함.

### 원문 근거의 별도 검토

- 생성·검토 양쪽에 [공통 문헌 자료집](analysis-evidence.md)의 감정 분석용 연구 결과와 적용 한계를 제공함. 문헌은 한국어 일기의 수치 정확도를 검증한 척도가 아님.
- 분석 가능한 기록이 있는 배치마다 별도 모델 호출에서 초안을 원문과 대조함. 0보다 큰 감정 차원마다 비어 있지 않은 300자 이하 원문 완결 문장 근거를 요구하며 코드가 원문 전체 문장과 정확히 일치하는지 확인함. `슬퍼`, `기뻐`, `불안`처럼 짧은 표현도 의미 검토를 통과하면 유지함. 부정·조건·타인의 감정을 잘라낸 근거와 빈 인용은 허용하지 않음.
- 검토 모델이 근거 부족으로 판정하거나 인용이 누락·불일치한 기록은 `insufficient_context`로 보류하고 모든 강도·confidence를 null로 반환함. 다른 기록의 검증된 결과는 유지함. 검토 호출 장애·잘못된 JSON·누락 ID는 근거 부족으로 위장하지 않고 기존 재시도 후 502 오류로 처리함.
- 이미 모든 기록이 근거 부족으로 분류된 배치는 추가 호출하지 않음. 검토는 기존 전체 리포트 시간 예산과 세마포어를 공유하므로 추가 호출의 지연·비용이 발생할 수 있음. 검토 입출력은 로그와 공개 응답에 노출하지 않음.
- 공개 필드와 `semantic-v2`의 의미는 유지함. 별도 검토도 모델 판단이며 원문에 있는 인용만으로 감정 해석·강도·confidence가 통계적으로 검증되지는 않음. 실제 Gemini와 한국어 합성·동의 기반 사례에 대한 평가가 필요함.

긴급 안전 신호가 있으면 모델을 호출하지 않고 `safety_level: "support"`와 빈 `entries`를 반환함. 일반 서버는 이를 안전 지원 응답으로 전환하며 리포트를 저장하지 않음.

### 분석할 정보가 부족한 기록

- 저장된 답변의 가치·성의를 평가하지 않음. 짧음·욕설·다른 주제라는 이유만으로 제외하지 않음.
- 모델이 무작위 문자, 의미 없는 반복, 감정 강도를 뒷받침할 표현 부족을 문맥으로 판단함. 단어 블랙리스트·최소 글자 수로 판정하지 않음.
- `analysis_status=insufficient_context`이면 모든 강도와 `confidence`가 `null`, `keywords=[]`임. 모든 입력 ID는 한 번씩 반환함. `0점`이나 중립 강도로 대체하지 않음.
- 상태 누락·불일치·API 실패는 502임. 모델 장애와 자료 부족을 구분함. 분류 자체도 모델 판단이며 오분류 가능성이 있음.
- `/generate`의 `entries[].analysis_status`는 구버전 호출과의 호환을 위해 허용하는 선택 필드임. 리포트 생성에서 이 필드를 기록 선별 기준으로 사용하지 않으며 생략해도 감정 분석을 선행 호출하지 않음.
- 리포트 생성에서는 감정 분석 상태로 기록을 제외하지 않으며 별도 감정 분석을 선행 호출하지 않음. 호환 입력 `analysis_status`가 `insufficient_context`여도 원문·기록 건수·음성 관측 대상으로 유지함. 안전 점검은 모든 전달 기록에 우선 수행함. 글 기록이 2건 미만이면 기존 간단 리포트를 제공하며 기록 건수는 실제 전달량을 유지함.
- NestJS도 감정 수치가 전부 보류됐다는 이유로 400을 반환하지 않고 본문 생성과 저장/재분석을 진행함. 실제 월간 완료 답변이 0건인 경우의 400은 유지함. 감정 API의 근거 검토와 null 반환은 수치의 한계를 표시하기 위해 유지하며, 이 상태는 리포트의 기록 삭제/제외 판정이 아님.
- 감정 API의 nullable 계약과 앱 응답 구조는 유지함. AI 서버의 리포트 재필터링 제거를 먼저 배포하고 NestJS를 배포해야 구버전의 제외 정책이 다시 적용되지 않음. DB 마이그레이션 불필요함.
- 강도의 nullable JSON Schema는 `type: ["number", "null"]`로 전달함. [Gemini 구조화 출력 공식 문서](https://ai.google.dev/gemini-api/docs/structured-output)의 지원 형식을 사용함. 상태 필드가 늘어난 15건 배치 출력을 위해 출력 한도를 4,096토큰으로 설정함.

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
  "self_check_context": {
    "result_level": "CARE",
    "requires_immediate_support": false
  },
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

`entries`는 0~60개임. 빈 배열은 `self_check_context`가 있을 때만 가능함. 텍스트는 기록당 1,500자, 전체 15,000자까지 가능함. `id`는 중복 불가하며 영문·숫자·`.`, `_`, `:`, `-`만 사용함. 기간은 최대 31일이고 모든 기록 날짜가 기간 안에 있어야 함. 원본 음성은 보내지 않고 음성 분석 API의 `data`만 전달함.

`self_check_context`는 해당 기간의 최신 자가진단 결과를 최소 요약으로 전달하는 선택 필드임. `result_level`은 `LOW`, `CARE`, `HIGH` 중 하나이고 `requires_immediate_support`는 불리언임. 원문 답변, 문항별 점수, 총점은 보내지 않음.

자가점검 결과는 발췌 모델에 보내지 않으며 감정 해석의 근거로 사용하지 않음. `requires_immediate_support`가 `true`면 모델을 호출하지 않고 `safety_support` 응답을 반환함. 일반 서버도 안전 지원 응답을 우선함.

## 응답

```json
{
  "success": true,
  "message": "리포트가 생성되었습니다.",
  "data": {
    "status": "complete",
    "content_policy": "source-excerpts-v1",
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
          "category": "원문 발췌",
          "text": "‘회의가 길어져서 퇴근 뒤에 많이 피곤했어요.’라는 표현이 1개의 기록에 있어요.",
          "evidence_entry_ids": ["opaque-record-001"],
          "confidence": "limited"
        }
      ],
      "recurring_themes": [],
      "restorative_moments": [],
      "reflection_question": "이 기록을 다시 보니 어떤 말로 남기고 싶나요? 모르겠거나 지금은 답하지 않아도 괜찮아요.",
      "notice": "이 리포트는 사용자가 남긴 기록을 돌아보기 위한 참고용 요약이며, 감정의 의미는 사용자가 정하며 정신건강 상태를 진단하거나 판단하지 않습니다. 표현 빈도는 해당 표현이 포함된 기록 수이며 감정의 강도나 지속 기간이 아닙니다."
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

`status`는 `complete`, `insufficient_data`, `safety_support` 중 하나임. `generation_mode`는 `llm`, `fallback`, `safety` 중 하나임. `safety_support`는 안전 관련 표현 또는 `requires_immediate_support`를 감지한 경우이며 모델을 호출하지 않고 도움 안내를 우선 반환함.

텍스트 기록이 2건 이상이면 AI 리포트 생성을 시도함. 텍스트 기록이 1건 이하이면 `status: "insufficient_data"`, `generation_mode: "fallback"`으로 간단한 리포트를 반환함. 텍스트 기록이 2건이어도 기간별 변화 추이는 제한적으로만 다룸.

`recurring_themes`는 같은 원문 문장이 서로 다른 2개 이상 기록에서 확인될 때만 반환함. 같은 기록에서 여러 번 써도 1건으로 셈. `restorative_moments`는 AI가 회복으로 해석하지 않도록 빈 배열을 반환함. 기록 빈도만으로 감정의 지속 기간이나 사건 전후의 인과·추세를 추론하지 않음.

`voice_analysis.quality == "good"`인 기록만 음성 집계 후보임. 음성 수치는 감정·건강 상태를 판단하는 근거가 아님.

## 공감과 근거 있는 회고

- 원문 발췌에 더해, 기록에서 드러난 노력·선택의 의미를 짚는 공감 문단을 생성함. 사용자의 말을 그대로 반복하는 문장만으로 끝내지 않음.
- 문단별 근거 기록 ID와 연구 해석에 연결된 원문 완결 문장을 받고 실제 존재·일치 여부를 검사함. 문장 일부를 잘라 부정·조건·주체를 생략한 근거는 거부함. Gemini가 원문·연구 자료와 다시 대조하여 사실 근거·안전성·구체적인 공감·연구 대상의 적용 가능성·인과 한계를 모두 확인한 경우만 사용함. 상세 기준과 검증 한계는 [문헌 참고 원칙](report-generation-evidence.md)을 참고함.
- 검증된 문단은 `opening`과 `observations`에 반영하며 `content_policy=grounded-empathy-v1`을 반환함. 해석 문단의 `confidence`는 `limited`임. 수치 계산·원문 빈도 집계는 변경하지 않음.
- 진단·성격 판정·새 감정 라벨·근거 없는 원인이나 회복 추세·억지 긍정은 금지함. 완곡한 말투만으로 근거 없는 추측을 허용하지 않음.
- 검토 실패나 시간 초과 시 검증된 사실 기반 내용만 유지하며 `source-excerpts-v1`을 반환함. 생성과 검토는 기존 전체 요청 시간 예산을 공유함. 정상 경로는 모델 호출이 2회임.
- 앱 수정은 필요 없음. 일반 서버가 두 정책을 모두 수용하도록 함께 배포해야 함. 이미 저장된 리포트는 재생성해야 문체가 변경됨. 의미 검토는 모델 판단이므로 운영 기록 사례를 통한 품질 확인이 필요함.

오류는 `{ "detail": "..." }` 형식으로 반환함. 요청 형식 오류는 `422`, 인증 실패는 `401`, 본문 초과는 `413`임.
