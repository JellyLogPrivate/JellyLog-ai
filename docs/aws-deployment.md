# AWS 배포 설정

```text
일반 서버 EC2 ── 보안 그룹 허용 ── AI 서버 EC2:8000
                                      ├─ FastAPI
                                      ├─ Gemini Developer API: HTTPS
                                      └─ FFmpeg: 음성 메트릭 추출
```

## 1. 서버 파일과 Python 환경 준비

AI 서버 EC2에서 프로젝트를 `/opt/jellylog-ai-server`에 배치한 뒤 가상환경과 의존성을 설치함. 아래 서비스 파일은 Linux 사용자가 `ubuntu`이고 프로젝트 경로가 위와 같다고 가정함. 다르면 먼저 파일의 `User`, `Group`, `WorkingDirectory`, `ExecStart`를 수정함.

```bash
cd /opt/jellylog-ai-server
python3 -m venv venv
venv/bin/pip install --upgrade pip
venv/bin/pip install -r requirements.txt
```

FFmpeg는 AI 서버 EC2에 설치해야 함. Gemini Developer API를 사용하므로 Ollama 설치·모델 다운로드·별도 Ollama 서비스는 필요하지 않음. AI 서버에서 외부 HTTPS(443) 통신은 허용되어야 함.

## 2. 실제 환경 파일 만들기

실제 `.env`는 저장소에 만들거나 Git에 올리지 않음. systemd가 읽을 전용 파일을 만듦.

```bash
sudo mkdir -p /etc/jellylog-ai
sudo cp /opt/jellylog-ai-server/.env.example /etc/jellylog-ai/ai-server.env
sudo chmod 600 /etc/jellylog-ai/ai-server.env
sudo nano /etc/jellylog-ai/ai-server.env
```

`INTERNAL_API_KEY`는 길이 16자 이상의 ASCII 난수로 변경함. 예시는 아래 명령으로 생성 가능함.

```bash
openssl rand -hex 32
```

일반 서버의 `AI_SERVER_KEY`에도 같은 값을 저장함. 일반 서버는 AI API 요청마다 `X-AI-Server-Key` 헤더에 이 값을 넣어야 함.

`GEMINI_API_KEY`에는 Gemini Developer API 키를 입력함. 키는 Git, 로그, 일반 서버 환경 변수에 저장하지 않음. `GEMINI_MODEL`은 기본값인 `gemini-2.5-flash`를 사용함.

## 3. AI 서버 systemd 서비스 적용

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

Gemini API 키·모델·시간 제한을 바꿨으면 `sudo systemctl restart jellylog-ai`를 실행함.
