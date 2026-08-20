# JellyLog AI Server

질문 생성, 음성 분석, 리포트 생성을 담당하는 FastAPI 서버임.
일반 서버가 사용자 기록을 전달하면 AI 서버가 처리 후 결과만 반환함. AI 서버는 DB를 사용하지 않음.

## 사전 준비

- Python 3.11 이상 필요함. 현재 프로젝트는 Python 3.13.12에서 검증함.
- 음성 분석용 FFmpeg 필요함.
- 질문·리포트 생성용 Ollama 및 `gemma4:e4b-it-qat` 모델 필요함.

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

macOS(Homebrew) 기준임.

```bash
brew install ffmpeg
ffmpeg -version
```

Ubuntu/Debian은 아래 명령 사용함.

```bash
sudo apt update
sudo apt install -y ffmpeg
```

`ffmpeg` 명령을 찾지 못하는 환경이면 실행 파일 경로를 설정함.

```bash
export FFMPEG_BINARY=/absolute/path/to/ffmpeg
```

## 3. Ollama와 모델 설정

Ollama 설치 후 아래 모델을 내려받음.

```bash
ollama pull gemma4:e4b-it-qat
ollama list
```

Ollama 앱이 실행 중이지 않다면 별도 터미널에서 서버를 실행함.

```bash
ollama serve
```

Ollama 기본 주소는 `http://localhost:11434`임. 다른 주소나 모델을 사용할 경우 서버 실행 전 환경 변수 설정함.

```bash
export OLLAMA_HOST=http://localhost:11434
export OLLAMA_MODEL=gemma4:e4b-it-qat
```

macOS용 Ollama 설치는 [공식 다운로드 페이지](https://ollama.com/download/mac) 참고함.

## 4. AI 서버 실행

```bash
source venv/bin/activate
uvicorn app.main:app --reload
```

정상 실행 확인 명령임.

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

Swagger 문서는 `http://localhost:8000/docs`에서 확인 가능함.

## 5. 테스트 실행

FFmpeg 설치 후 전체 테스트 실행함.

```bash
venv/bin/python -m unittest discover -s tests -p 'test_*.py' -v
```

## API 문서

- [질문 생성 API](docs/question-generation.md)
- [음성 분석 API](docs/voice-analysis.md)
- [리포트 생성 API](docs/report-generation.md)

## 자주 발생하는 문제

| 증상 | 확인 방법 |
| --- | --- |
| `FFmpeg가 설치되어 있지 않습니다` | `ffmpeg -version` 실행 후, 필요하면 `FFMPEG_BINARY` 설정함. |
| Ollama 연결 오류 | `ollama serve` 실행 여부와 `OLLAMA_HOST` 확인함. |
| 모델을 찾을 수 없음 | `ollama pull gemma4:e4b-it-qat` 실행 후 `ollama list`로 확인함. |
| 음성 API 테스트가 건너뛰어짐 | FFmpeg 설치와 `PATH` 등록 여부 확인함. |
