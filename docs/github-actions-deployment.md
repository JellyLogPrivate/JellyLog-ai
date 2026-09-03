# GitHub Actions 자동 배포 설정

`main` 브랜치에 병합되면 GitHub Actions가 AI 서버 EC2에 SSH로 접속해 최신 코드를 반영하고, Python 의존성을 설치한 뒤 `jellylog-ai` 서비스를 재시작함. 배포 직후 상태 API가 정상 응답하지 않으면 workflow를 실패 처리함.

## 1. EC2에서 GitHub 읽기 전용 Deploy Key 설정

조직 저장소는 Deploy key 생성을 조직 정책에서 막을 수 있음. `JellyLogPrivate` 조직의 소유자가 GitHub `Organizations → JellyLogPrivate → Settings → Member privileges → Deploy keys`에서 `Enabled`로 바꿔야 함. 저장소 Admin 권한만으로는 이 메뉴가 보이지 않을 수 있음.

AI 서버 EC2에서 아래 명령을 실행함.

```bash
sudo -u ubuntu mkdir -p /home/ubuntu/.ssh
sudo -u ubuntu chmod 700 /home/ubuntu/.ssh
sudo -u ubuntu ssh-keygen -t ed25519 -C jellylog-ai-ec2-git -f /home/ubuntu/.ssh/jellylog-ai-git -N ''
sudo -u ubuntu cat /home/ubuntu/.ssh/jellylog-ai-git.pub
```

출력된 공개 키 전체를 GitHub 저장소의 `Settings → Deploy keys → Add deploy key`에 추가함. 이름은 `jellylog-ai-ec2-read`처럼 지정하고, 쓰기 권한은 켜지 않음.

그 다음 EC2에서 저장소 원격 주소와 GitHub 호스트 키를 설정함.

```bash
sudo -u ubuntu ssh-keyscan -H github.com >> /home/ubuntu/.ssh/known_hosts
sudo -u ubuntu git -C /opt/jellylog-ai-server remote set-url origin git@github.com:JellyLogPrivate/JellyLog-ai.git
sudo -u ubuntu env GIT_SSH_COMMAND='ssh -i /home/ubuntu/.ssh/jellylog-ai-git -o IdentitiesOnly=yes' git -C /opt/jellylog-ai-server pull --ff-only origin main
```

`git pull`이 성공해야 자동 배포도 동작함. 이 키의 private key는 EC2 밖으로 복사하지 않음.

## 2. GitHub Actions용 SSH 키 설정

로컬 컴퓨터에서 Actions 전용 키를 생성함.

```bash
ssh-keygen -t ed25519 -C jellylog-ai-github-actions -f jellylog-ai-github-actions -N ''
```

`jellylog-ai-github-actions.pub`의 내용을 EC2 `ubuntu` 사용자의 `/home/ubuntu/.ssh/authorized_keys`에 한 줄로 추가함. EC2에서는 아래처럼 편집 가능함.

```bash
sudo -u ubuntu nano /home/ubuntu/.ssh/authorized_keys
```

공개 키를 저장한 뒤 권한을 확인함.

```bash
sudo -u ubuntu chmod 700 /home/ubuntu/.ssh
sudo -u ubuntu chmod 600 /home/ubuntu/.ssh/authorized_keys
```

Actions 전용 private key 파일인 `jellylog-ai-github-actions`는 GitHub Secret에만 저장함. 저장소·EC2·채팅에 올리지 않음.

## 3. GitHub Secrets 등록

GitHub 저장소의 `Settings → Secrets and variables → Actions`에서 아래 Repository secrets를 추가함.

| Secret | 값 |
| --- | --- |
| `AWS_HOST` | EC2의 public IP 또는 도메인 |
| `AWS_USER` | `ubuntu` |
| `AWS_SSH_PRIVATE_KEY` | `jellylog-ai-github-actions` private key 파일 전체 내용 |
| `AWS_KNOWN_HOSTS` | 아래 `ssh-keyscan` 명령의 출력 전체 |

로컬에서 `AWS_KNOWN_HOSTS` 값을 확인함.

```bash
ssh-keyscan -H <EC2_PUBLIC_IP_OR_DOMAIN>
```

이 workflow는 GitHub Actions Environment `production`을 사용함. 저장소의 `Settings → Environments → production`에서 배포 승인자를 지정하면 main 병합 후 승인된 사람만 실제 배포를 진행할 수 있음.

## 4. 동작 확인

`main`에 병합한 뒤 GitHub의 `Actions → Deploy AI Server` workflow가 성공하는지 확인함. SSH, `git pull`, 의존성 설치, 서비스 재시작, 헬스 체크 중 하나라도 실패하면 workflow가 실패로 표시됨.

수동 실행은 GitHub의 `Actions → Deploy AI Server → Run workflow`에서 가능함.

배포된 서버에서는 아래로 확인함.

```bash
sudo systemctl status jellylog-ai --no-pager
curl http://127.0.0.1:8000/
```
