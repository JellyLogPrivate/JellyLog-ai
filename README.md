# JellyLog AI Server

## 사전 준비

- Python 3.11 이상 필요함. 현재 프로젝트는 Python 3.13.12에서 검증함.
- 음성 분석용 FFmpeg 필요함.
- 녹음 파일은 서버에서 Gemini로 전사하고 음량·무음·피치 등 음향 지표를 직접 계산함. 전사에도 `GEMINI_API_KEY`가 필요하며, 음성이 외부 제공사로 전달됨. 상세 동작과 배포 순서는 [음성 분석 API](docs/voice-analysis.md) 참고함.
- 질문·대화·리포트 생성용 Gemini Developer API 키 필요함.

## 1. 프로젝트와 Python 환경 설정

```bash
git clone <repository-url>
cd JellyLog-aiserver

python3 -m venv venv
source venv/bin/activate

python -m pip install --upgrade pip
pip install -r requirements.txt
```

## 2. FFmpeg 설치

```bash
brew install ffmpeg
ffmpeg -version
```


`ffmpeg` 명령을 찾지 못하는 환경이면 실행 파일 경로를 설정함.

```bash
export FFMPEG_BINARY=/absolute/path/to/ffmpeg
```

## 3. Gemini API 설정

Gemini Developer API 키를 환경 변수로 설정함. 키는 저장소나 코드에 넣지 않음.

```bash
export GEMINI_API_KEY=<Gemini-Developer-API-키>
export GEMINI_MODEL=gemini-2.5-flash
export GEMINI_TIMEOUT_SECONDS=30
export GEMINI_REPORT_TIMEOUT_SECONDS=60
export LLM_REQUEST_TIMEOUT_SECONDS=25
export REPORT_REQUEST_TIMEOUT_SECONDS=80

export MAX_CONCURRENT_LLM_CALLS=1
export LLM_QUEUE_TIMEOUT_SECONDS=2
```

논문 검색은 production/staging에서 기본 활성화되며, 요청당 0.8초 제한과 캐시를 사용함. 서버 시작 시 백그라운드로 기능별 일반 주제의 초록을 사전 검색하고 개인 기록은 검색에 보내지 않음. local에서 사용하려면 `LIVE_RESEARCH_ENABLED=true`로 설정함. 검색 실패·지연 시 검토된 자료집으로 계속함. 설정과 한계는 [공통 분석 근거](docs/analysis-evidence.md#빠른-검색과-캐시) 참고함.

현재 로컬 Ollama/Gemma 요청 경로는 비활성화되어 있으며, `GEMINI_API_KEY` 값은 형식을 하드코딩해 제한하지 않고 Gemini SDK에 그대로 전달함.

로컬 개발도 아래처럼 `APP_ENV=local`을 명시해야 함. 설정하지 않으면 안전을 위해 production으로 처리되며 내부 인증 키 없이는 서버가 시작되지 않음. 외부 배포 전에는 `APP_ENV=staging` 또는 `APP_ENV=production`과 내부 인증 키 설정 필요함.

```bash
export APP_ENV=local
```

```bash
export APP_ENV=production
export INTERNAL_API_KEY=<16자-이상-ASCII-무작위-공유-키>
```

설정 시 모든 `/api/v1/*` 요청에 아래 헤더 필요함.

```http
X-AI-Server-Key: <길고-무작위인-공유-키>
```

## 4. AI 서버 실행

```bash
source venv/bin/activate
uvicorn app.main:app --reload
```

정상 실행 확인 명령어.

```bash
curl http://localhost:8000/
```

예상 응답임.

```json
{
  "status": "ok",
  "project": "JellyLog AI Server"
}
```

Swagger 문서는 `http://localhost:8000/docs`에서 확인 가능.

## 운영 시 확인할 점

- AI 서버는 일반 서버가 전달한 요청 데이터만 사용하며 DB에 직접 연결하지 않음.
- staging·production 환경은 시작할 때 `FFMPEG_BINARY` 실행 파일을 확인함. 설치 또는 경로 설정이 잘못되면 정상으로 보이는 상태로 실행하지 않고 서비스를 실패 처리함.
- 리버스 프록시에서도 요청 본문 크기 제한, HTTPS, 일반 서버 IP 제한 또는 서비스 메시 인증, 레이트 제한 설정 필요함.
- 기본 본문 제한은 질문 16KB, 이어서 대화 48KB, 리포트 256KB, 음성 파일 10MB와 multipart 여유 256KB임.
- `LLM_REQUEST_TIMEOUT_SECONDS`와 `REPORT_REQUEST_TIMEOUT_SECONDS`는 일반 서버의 30초·90초 AI 호출 제한보다 먼저 AI 서버 작업을 끝내는 전체 예산임. `GEMINI_TIMEOUT_SECONDS`, `GEMINI_REPORT_TIMEOUT_SECONDS`는 각각의 Gemini 호출 상한임.
- `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS`, `GEMINI_REPORT_TIMEOUT_SECONDS`, `LLM_QUEUE_TIMEOUT_SECONDS`, `MAX_CONCURRENT_LLM_CALLS`, `API_BODY_TIMEOUT_SECONDS`, `AUDIO_QUEUE_TIMEOUT_SECONDS`, `AUDIO_UPLOAD_TIMEOUT_SECONDS`로 Gemini 모델·요청 본문·음성 작업·업로드 대기 시간을 조절 가능함.
- `MAX_CONCURRENT_VOICE_REQUESTS`는 multipart 파싱 전부터 동시에 받을 음성 요청 수를 제한함. `MAX_CONCURRENT_AUDIO_ANALYSES`는 실제 분석 작업 수를 제한함.
- 일반 서버가 `X-Request-ID` 헤더를 보내면 AI 서버가 같은 값을 응답에도 반환함. 없거나 형식이 올바르지 않으면 서버가 새 식별자를 생성하므로 4xx·5xx 응답을 일반 서버 로그와 대조할 수 있음.

## 5. 테스트 실행

FFmpeg 설치 후 전체 테스트 실행.

```bash
APP_ENV=local venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v
```

## API 문서

- [공통 분석 근거와 논문 적용 한계](docs/analysis-evidence.md)
- [질문 생성 API](docs/question-generation.md)
- [이어서 대화 API](docs/follow-up-conversation.md)
- [대화 문헌 자료집과 적용 한계](docs/conversation-evidence.md)
- [음성 분석 API](docs/voice-analysis.md)
- [리포트 생성 API](docs/report-generation.md)
- [AWS 배포 설정](docs/aws-deployment.md)
- [GitHub Actions 자동 배포 설정](docs/github-actions-deployment.md)
