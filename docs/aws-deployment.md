# AWS 배포 설정

```text
일반 서버 EC2 ── 보안 그룹 허용 ── AI 서버 EC2:8000
                                      ├─ FastAPI
                                      └─ Ollama:127.0.0.1:11434
```

## 1. 서버 파일과 Python 환경 준비

AI 서버 EC2에서 프로젝트를 `/opt/jellylog-ai-server`에 배치한 뒤 가상환경과 의존성을 설치함. 아래 서비스 파일은 Linux 사용자가 `ubuntu`이고 프로젝트 경로가 위와 같다고 가정함. 다르면 먼저 파일의 `User`, `Group`, `WorkingDirectory`, `ExecStart`를 수정함.

```bash
cd /opt/jellylog-ai-server
python3 -m venv venv
venv/bin/pip install --upgrade pip
venv/bin/pip install -r requirements.txt
```

FFmpeg와 Ollama는 AI 서버 EC2에 설치해야 함. Ollama는 systemd 서비스로 실행되는 상태여야 함.

## 2. 실제 환경 파일 만들기

실제 `.env`는 저장소에 만들거나 Git에 올리지 않음. systemd가 읽을 전용 파일을 만듦.

```bash
sudo mkdir -p /etc/jellylog-ai
sudo cp /opt/jellylog-ai-server/.env.example /etc/jellylog-ai/ai-server.env
sudo cp /opt/jellylog-ai-server/deploy/ollama.env.example /etc/jellylog-ai/ollama.env
sudo chmod 600 /etc/jellylog-ai/ai-server.env /etc/jellylog-ai/ollama.env
sudo nano /etc/jellylog-ai/ai-server.env
```

`INTERNAL_API_KEY`는 길이 16자 이상의 ASCII 난수로 변경함. 예시는 아래 명령으로 생성 가능함.

```bash
openssl rand -hex 32
```

일반 서버의 `AI_SERVER_KEY`에도 같은 값을 저장함. 일반 서버는 AI API 요청마다 `X-AI-Server-Key` 헤더에 이 값을 넣어야 함.

## 3. Ollama 메모리 제한 적용

Ollama 서비스 override를 설치하고 재시작함.

```bash
sudo mkdir -p /etc/systemd/system/ollama.service.d
sudo cp /opt/jellylog-ai-server/deploy/ollama-jellylog.conf /etc/systemd/system/ollama.service.d/jellylog-ai.conf
sudo systemctl daemon-reload
sudo systemctl restart ollama
```

`ollama.env`의 기본값은 context 8K, 병렬 요청 1개, 로드 모델 1개임. 메모리가 계속 부족하면 `OLLAMA_CONTEXT_LENGTH=4096`으로 낮추고 리포트 fallback 비율을 확인함.

E2B QAT 모델을 내려받음. 공식 Linux 설치가 `ollama` 사용자를 만들었다면 그 사용자로 실행함.

```bash
sudo -u ollama -H ollama pull gemma4:e2b-it-qat
sudo -u ollama -H ollama ps
```

## 4. AI 서버 systemd 서비스 적용

```bash
sudo cp /opt/jellylog-ai-server/deploy/jellylog-ai.service /etc/systemd/system/jellylog-ai.service
sudo systemctl daemon-reload
sudo systemctl enable --now jellylog-ai
sudo systemctl status jellylog-ai
```

AI 서버 내부에서 상태를 확인함.

```bash
curl http://127.0.0.1:8000/
sudo journalctl -u jellylog-ai -f
```

일반 서버에는 아래 두 값을 별도로 설정함. AI 서버의 private IP 또는 internal load balancer 주소만 사용함.

```env
AI_SERVER_BASE_URL=http://<AI_SERVER_PRIVATE_IP>:8000
AI_SERVER_KEY=<INTERNAL_API_KEY와_동일한_값>
```

## 업데이트 순서

```bash
cd /opt/jellylog-ai-server
git pull
venv/bin/pip install -r requirements.txt
sudo systemctl restart jellylog-ai
```

Ollama 모델이나 `ollama.env`를 바꿨으면 `sudo systemctl restart ollama`도 실행함.
