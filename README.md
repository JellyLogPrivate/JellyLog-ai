# JellyLog AI Server

## 사전 준비

- Python 3.11 이상 필요함. 현재 프로젝트는 Python 3.13.12에서 검증함.
- 음성 분석용 FFmpeg 필요함.
- 질문·리포트 생성용 Ollama 및 `gemma4:e2b-it-qat` 모델 필요함.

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

## 3. Ollama와 모델 설정

Ollama 설치 후 아래 모델을 내려받음.

```bash
ollama pull gemma4:e2b-it-qat
```

Ollama 기본 주소는 `http://localhost:11434`임. 다른 주소나 모델을 사용할 경우 서버 실행 전 환경 변수 설정함.

```bash
export OLLAMA_HOST=http://localhost:11434
export OLLAMA_MODEL=gemma4:e2b-it-qat

export MAX_CONCURRENT_LLM_CALLS=1
export QUESTION_OLLAMA_NUM_CTX=2048
export CONVERSATION_OLLAMA_NUM_CTX=4096
export REPORT_OLLAMA_NUM_CTX=8192
```


```bash
export OLLAMA_CONTEXT_LENGTH=8192
export OLLAMA_NUM_PARALLEL=1
export OLLAMA_MAX_LOADED_MODELS=1
```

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
- 리버스 프록시에서도 요청 본문 크기 제한, HTTPS, 일반 서버 IP 제한 또는 서비스 메시 인증, 레이트 제한 설정 필요함.
- 기본 본문 제한은 질문 16KB, 이어서 대화 48KB, 리포트 256KB, 음성 파일 10MB와 multipart 여유 256KB임.
- `OLLAMA_TIMEOUT`, `REPORT_OLLAMA_TIMEOUT`, `LLM_QUEUE_TIMEOUT_SECONDS`, `MAX_CONCURRENT_LLM_CALLS`, `QUESTION_OLLAMA_NUM_CTX`, `CONVERSATION_OLLAMA_NUM_CTX`, `REPORT_OLLAMA_NUM_CTX`, `API_BODY_TIMEOUT_SECONDS`, `AUDIO_QUEUE_TIMEOUT_SECONDS`, `AUDIO_UPLOAD_TIMEOUT_SECONDS`로 모델·context·요청 본문·음성 작업·업로드 대기 시간을 조절 가능함.
- `MAX_CONCURRENT_VOICE_REQUESTS`는 multipart 파싱 전부터 동시에 받을 음성 요청 수를 제한함. `MAX_CONCURRENT_AUDIO_ANALYSES`는 실제 분석 작업 수를 제한함.

## 5. 테스트 실행

FFmpeg 설치 후 전체 테스트 실행.

```bash
APP_ENV=local venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v
```

## API 문서

- [질문 생성 API](docs/question-generation.md)
- [이어서 대화 API](docs/follow-up-conversation.md)
- [음성 분석 API](docs/voice-analysis.md)
- [리포트 생성 API](docs/report-generation.md)
- [AWS 배포 설정](docs/aws-deployment.md)
