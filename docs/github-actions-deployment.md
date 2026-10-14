# GitHub Actions 자동 배포 설정

main 병합 시 EC2의 self-hosted runner가 직접 pull → 설치 → 빌드 → 서비스 재시작 → HTTP 상태 확인함. 현재 AWS 계정에서 SCP가 OIDC provider 생성을 거부하므로 AWS IAM 변경이 필요 없는 방식으로 구성함.

runner 등록 및 워크플로 main 반영 전에는 자동 배포가 동작하지 않음.

## 구성

| 대상 | 저장소 | runner 디렉터리 | 필수 custom label | 배포 디렉터리 | 서비스 |
| --- | --- | --- | --- | --- | --- |
| AI | JellyLogPrivate/JellyLog-ai | /home/ubuntu/actions-runner-ai | jellylog-ai-production | /opt/jellylog-ai-server | jellylog-ai |
| NestJS | JellyLogPrivate/JellyLog-Server-new | /home/ubuntu/actions-runner-api | jellylog-api-production | /opt/jellylog-server | jellylog-api |

- 저장소별 runner를 같은 EC2에 각각 등록함. runner 한 개를 두 저장소에 중복 등록하지 않음.
- Linux x64 Ubuntu 서버 기준임. ARM 인스턴스로 변경하면 runner 패키지와 workflow의 x64 라벨도 변경해야 함.
- runner 서비스는 ubuntu로 실행함. Node.js, Python venv, FFmpeg, DB, 앱 환경변수, systemd 서비스는 최초 배포 때 별도로 준비함.
- EC2 → GitHub 읽기 전용 키 jellylog-ai-git / jellylog-api-git 및 검증된 GitHub known_hosts는 유지함.
- Actions → EC2 SSH 키나 AWS Access Key, OIDC 역할은 필요하지 않음. 워크플로는 AWS_HOST, AWS_USER, AWS_SSH_PRIVATE_KEY, AWS_KNOWN_HOSTS, AWS_DEPLOY_ROLE_ARN, AWS_SECURITY_GROUP_ID Secrets를 사용하지 않음.
- SSH 인바운드를 GitHub용으로 추가하지 않음. GitHub 통신에 필요한 외부 HTTPS 접근과 기존 git pull 통신은 가능해야 함.
- 배포는 /etc/jellylog/server.env, /etc/jellylog-ai/ai-server.env, DB 데이터, Nginx, TLS 인증서를 덮어쓰지 않음.
- 두 배포는 /home/ubuntu/.cache/jellylog-deploy/deploy.lock 공통 flock으로 설치·빌드·재시작을 직렬화함.

## 1. GitHub 설정

두 저장소 각각 Settings → Environments → production을 생성하거나 기존 것을 사용함.

Deployment branches and tags는 Selected branches and tags로 설정하고 main 브랜치만 허용함. 자동 배포를 원하면 required reviewers는 지정하지 않음. production의 기존 SSH·AWS Secrets는 더 이상 사용하지 않으며, 앱의 Gemini·DB 키를 새로 등록할 필요 없음.

두 저장소 각각 Settings → Actions → Runners → New self-hosted runner에서 Linux / x64를 선택함. 각 저장소 화면의 config 명령에 있는 등록 토큰을 해당 runner에 사용함. 토큰은 짧은 유효기간을 가지며 만료 시 같은 화면에서 새 토큰을 받음.

설치는 CloudShell이나 Mac이 아닌 새 EC2의 ubuntu 터미널에서 실행함. 토큰을 채팅·저장소·GitHub Actions 로그에 붙이지 않음.

## 2. AI runner 설치

먼저 EC2에서 실행함. 아래는 확인된 공식 runner 2.338.0 다운로드와 SHA-256 검증임. GitHub의 해당 저장소 등록 화면이 다른 버전을 지정하면 화면의 다운로드 URL·검증값을 함께 사용함.

```bash
sudo install -d -o ubuntu -g ubuntu -m 700 /home/ubuntu/actions-runner-ai /home/ubuntu/actions-runner-api
cd /home/ubuntu/actions-runner-ai
test ! -e .runner && test ! -e config.sh && curl -fL --retry 3 --max-time 180 -o actions-runner-linux-x64-2.338.0.tar.gz https://github.com/actions/runner/releases/download/v2.338.0/actions-runner-linux-x64-2.338.0.tar.gz && printf '%s\n' 'af4b794c1bc41d73d40535e3fe092a39f9679cd8d965954c2aca25a05ca41d32  actions-runner-linux-x64-2.338.0.tar.gz' | sha256sum -c - && tar -xzf actions-runner-linux-x64-2.338.0.tar.gz
```

config.sh가 이미 있다면 기존 설치를 확인하고 재다운로드·덮어쓰기하지 않음. SHA-256 검증이 실패하면 설치하지 않음.

AI 저장소 화면의 토큰을 복사한 뒤 아래를 실행함. Runner token:이 표시될 때 토큰을 붙이고 Enter를 누름. 입력은 화면에 표시되지 않음.

```bash
cd /home/ubuntu/actions-runner-ai
read -rsp 'Runner token: ' JELLYLOG_RUNNER_TOKEN
printf '\n'
./config.sh --unattended --url https://github.com/JellyLogPrivate/JellyLog-ai --token "$JELLYLOG_RUNNER_TOKEN" --name jellylog-ai-ec2 --labels jellylog-ai-production --work _work
unset JELLYLOG_RUNNER_TOKEN
```

등록 성공 후 서비스로 설치함. ./run.sh로 직접 켜 놓을 필요 없음.

```bash
sudo ./svc.sh install ubuntu
sudo ./svc.sh start
sudo ./svc.sh status
```

등록 과정에서 Linux 의존성이 없다는 오류가 나온 경우에만 아래를 실행하고 config 등록을 다시 시도함.

```bash
cd /home/ubuntu/actions-runner-ai
sudo ./bin/installdependencies.sh
```

## 3. NestJS runner 설치

GitHub NestJS 저장소의 New self-hosted runner 화면에서 별도의 등록 토큰을 준비함. AI 저장소 토큰을 재사용하지 않음.

```bash
cd /home/ubuntu/actions-runner-api
test ! -e .runner && test ! -e config.sh && curl -fL --retry 3 --max-time 180 -o actions-runner-linux-x64-2.338.0.tar.gz https://github.com/actions/runner/releases/download/v2.338.0/actions-runner-linux-x64-2.338.0.tar.gz && printf '%s\n' 'af4b794c1bc41d73d40535e3fe092a39f9679cd8d965954c2aca25a05ca41d32  actions-runner-linux-x64-2.338.0.tar.gz' | sha256sum -c - && tar -xzf actions-runner-linux-x64-2.338.0.tar.gz
read -rsp 'Runner token: ' JELLYLOG_RUNNER_TOKEN
printf '\n'
./config.sh --unattended --url https://github.com/JellyLogPrivate/JellyLog-Server-new --token "$JELLYLOG_RUNNER_TOKEN" --name jellylog-api-ec2 --labels jellylog-api-production --work _work
unset JELLYLOG_RUNNER_TOKEN
```

config 등록이 성공한 뒤 실행함.

```bash
sudo ./svc.sh install ubuntu
sudo ./svc.sh start
sudo ./svc.sh status
```

GitHub의 각 저장소 Runners에서 해당 runner가 Idle / Online인지 확인함. _work, .credentials, .runner 등 runner 파일은 프로젝트 저장소에 넣지 않음.

## 4. 첫 배포 전 EC2 저장소 확인

```bash
git -C /opt/jellylog-server branch --show-current
git -C /opt/jellylog-server status --short
git -C /opt/jellylog-server diff --stat
git -C /opt/jellylog-ai-server branch --show-current
git -C /opt/jellylog-ai-server status --short
node --version
npm --version
sudo -n systemctl is-active jellylog-ai jellylog-api
```

두 checkout 모두 main이어야 함. 자동 배포는 EC2에서 변경된 tracked 파일을 덮어쓰지 않고 실패 처리함. 내용 확인 없이 git reset --hard나 git clean으로 지우지 않음.

NestJS를 npm install로 준비하면서 package-lock.json만 바뀐 것을 확인했다면 아래처럼 백업·stash함. 의미 있는 다른 수정이 있으면 먼저 보존·병합함.

```bash
DEPLOY_LOCK_BACKUP=$(mktemp /home/ubuntu/jellylog-package-lock.XXXXXX)
cp /opt/jellylog-server/package-lock.json "$DEPLOY_LOCK_BACKUP"
git -C /opt/jellylog-server stash push -m 'backup EC2 install lock before runner deployment' -- package-lock.json
```

백업과 stash를 자동 삭제하거나 다시 적용하지 않음. main의 수정된 package-lock.json을 배포에 사용하며 npm ci를 npm install로 우회하지 않음.

## 5. 워크플로 반영과 확인

변경된 .github/workflows/deploy-production.yml을 두 저장소의 main에 반영함. NestJS에는 npm ci 오류를 수정한 package-lock.json도 포함함. 이전 OIDC 워크플로 실행을 재시도하지 말고 변경 후 새 실행을 시작함.

runner가 online이면 main push·병합으로 자동 실행됨. 수동 실행은 Actions → Deploy AI Server / Deploy Nest API Server → Run workflow → main 선택함. inspect_oidc 입력은 제거되었음.

AI workflow는 self-hosted / linux / x64 / jellylog-ai-production 라벨을 모두 요구함. NestJS는 마지막 라벨이 jellylog-api-production임.

```bash
sudo systemctl status jellylog-ai jellylog-api --no-pager
curl -fsS --max-time 10 http://127.0.0.1:8000/
curl -fsS --max-time 10 http://127.0.0.1:3000/
curl -fsS --max-time 10 https://jellylog.n-e.kr/
```

root 상태 확인은 프로세스·HTTP 연결 확인임. Gemini 생성·음성 전사·Google 로그인·DB의 실제 사용자 흐름 성공을 보장하지 않음. 인증된 기능별 테스트는 별도 수행함.

## 운영 주의 사항

- 비공개 저장소의 신뢰하는 배포에만 runner를 사용함. pull_request·pull_request_target 테스트는 GitHub-hosted runner에서 실행함.
- 이 워크플로는 저장소·main ref·push 또는 수동 실행을 검사함. 다만 다른 워크플로가 같은 runner를 요청하는 것까지 차단하는 보안 격리는 아님. custom label도 보안 경계가 아님.
- main 보호 규칙과 워크플로 수정 리뷰를 적용함. 운영 EC2에서 ubuntu 권한으로 코드가 실행되므로 저장소·워크플로 수정 권한을 신뢰하는 팀원으로 제한함. production main 제한만으로 모든 self-hosted runner 접근이 통제되지는 않음.
- 두 runner와 서비스가 같은 EC2 자원을 사용함. build 시 free -h로 여유 메모리를 확인함. 공통 flock은 동시에 설치하는 것만 방지하며 메모리 부족 자체를 해결하지 않음.
- runner는 계속 켜져 있는 서비스임. EC2 중지·통신 실패 시 배포가 대기하므로 GitHub Runners의 상태를 확인함. 서비스 재부팅 후 자동 시작 여부도 확인함.
- 이 방식은 무중단·자동 롤백 배포가 아님. env·DB·인증서 생성이나 마이그레이션의 롤백은 별도 관리함.
- 전체 journalctl이나 .env를 GitHub Actions에 출력하지 않음. 설치 로그에 사용자 기록·비밀키가 들어가지 않도록 유지함.

## 실패 시 확인

- Waiting for a runner: 저장소별 등록, online 상태, custom label, Linux x64 일치 확인함.
- production에서 대기: Environment의 승인자와 배포 브랜치 제한 확인함.
- ubuntu 계정 오류: svc.sh install ubuntu로 등록했는지 확인함.
- Git 인증 실패: 기존 read-only deploy key와 GitHub known_hosts 확인함.
- EC2 변경 파일: 내용 확인 후 보존·병합함.
- npm ci 실패: 수정된 package-lock.json이 main에 반영되었는지 확인함.
- 재시작 권한 실패: ubuntu의 sudo -n systemctl 권한 확인함.
- 앱 상태 확인 실패: EC2에서 sudo journalctl -u jellylog-api -n 100 --no-pager 또는 jellylog-ai 로그를 확인함.

## 참고

- [GitHub runner 등록](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/add-runners)
- [runner 서비스 등록](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/configure-the-application)
- [runner 라벨 사용](https://docs.github.com/en/actions/how-tos/manage-runners/self-hosted-runners/use-in-a-workflow)
- [GitHub 공식 runner 릴리스](https://github.com/actions/runner/releases/tag/v2.338.0)
