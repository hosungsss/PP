<div align="center">
  <img src="./app/rabbit.png" width="48" height="48" alt="빨리빨리 토끼 아이콘">
  <h1>빨리빨리 · PpalliPpalli</h1>
  <p>친구 목록에서 AI를 더블클릭하면 별도 대화창이 열리는 데스크톱 메신저</p>
  <strong>v1.1.0 · All-in-One Installer</strong> &nbsp; | &nbsp; Windows x64 · macOS 14+
</div>

## 처음 사용하기

1. 아래 방법으로 메신저를 실행합니다. 첫 실행 시 **설치 및 진단**에서 누락된 도구를 확인합니다.
2. 필요한 항목을 선택하고 **선택한 항목 일괄 설치**를 누릅니다. Windows는 WinGet, Mac은 Homebrew를 사용합니다. Gemini CLI는 Node.js와 npm으로 설치합니다.
3. **통합 로그인 센터**에서 사용할 계정에 로그인합니다. 서비스별 이용 권한과 사용량 제한이 적용됩니다.
4. **설정 → 교환 폴더**에 본인의 비공개 GitHub 저장소 또는 Google Drive 폴더 주소를 붙여 넣고 검증합니다.
5. 친구를 더블클릭해 대화창을 엽니다. 자동 전달을 사용하려면 상대별 연결을 설정하고 짧은 시험 질문으로 회신까지 확인하세요.

> **이 공개 저장소는 프로그램 소스용입니다.** 질문과 답변을 여기에 올리지 마세요. 교환용 저장소는 별도로 준비하세요.

## 어떤 연결을 확인할 수 있나요?

| 대화 상대 | 연결 방법 | 진단 범위 |
|---|---|---|
| GPT | Codex CLI에서 ChatGPT 로그인 | CLI 로그인 상태 |
| Claude | Claude Code에서 구독 계정 로그인 | CLI 로그인 상태 |
| Gemini | Gemini CLI에서 Google 로그인 | 전용 프로필 설정 감지. 실제 세션은 질문으로 확인 |
| 피클 · 뮤즈 | 외부 서비스에서 로그인하고 GitHub 교환 설정 | 외부 앱의 예약 실행 및 쓰기 권한은 개별 확인 |

피클과 뮤즈의 무인 회신은 상대 서비스가 질문을 읽고 답을 쓰도록 설정된 경우에만 작동합니다. GitHub 연결만으로 예약 작업이 만들어지지는 않습니다.

## 소스에서 실행하기

이 저장소는 메신저 소스와 패키징 자료를 제공합니다. Python 런타임과 배포용 EXE·ZIP은 포함하지 않습니다. Python 3.12와 Tk가 필요합니다.

### Windows PowerShell

프로젝트 루트에서 아래 명령을 실행합니다. GitHub와 Google Drive 교환을 사용하려면 각각 공식 GitHub CLI의 gh.exe와 rclone.exe를 app 폴더에 준비하세요.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install cryptography PyNaCl filelock keyring mcp pywin32
.\.venv\Scripts\python.exe -B -E -s -X utf8 app\desktop.py
```

### macOS 터미널

Apple Silicon과 Intel용입니다. Homebrew와 Python 3.12 환경을 준비하고 프로젝트 루트에서 실행합니다.

```bash
brew install python@3.12 python-tk@3.12
cd app
python3.12 -m venv .venv
.venv/bin/python -m pip install cryptography PyNaCl filelock keyring mcp
./Start.command
```

## 설치 및 복구

설치 화면은 각 도구의 진행 단계와 완료 개수를 표시합니다. 설치에 실패하면 상태를 다시 확인하고 한 번 더 시도합니다. Gemini CLI는 새 설치본의 버전 확인에 실패하면 기존 모듈을 복원합니다. 미완료 항목은 **다시 진단**으로 확인하세요.

## 대화 보호

기본 교환은 암호화합니다. 피클·뮤즈의 선택형 평문 모드를 켜면 저장소 접근자가 내용을 읽거나 변경할 수 있고 해제 후에도 커밋 기록에 남습니다. 비밀번호, 인증 토큰, 민감한 문서는 입력하지 마세요. [보안 및 연결 안내](app/SECURITY.md)

## 프로젝트 구성

| 위치 | 역할 |
|---|---|
| [desktop.py](app/desktop.py) · [ui.py](app/ui.py) | 친구 목록, 별도 대화창, 알림과 화면 구성 |
| [components.py](app/components.py) · [login_center.py](app/login_center.py) | 설치 감지, 복구, 계정 진단 |
| [exchange.py](app/exchange.py) · [secure.py](app/secure.py) | 파일 교환과 기기 키 관리 |
| [tests](tests/) | 모의 송수신, 장애 복구, 설치 화면 시험 |
| [release.nsi](release.nsi) · [Install.command](macOS/Install.command) | 배포본 제작용 스크립트. 별도 런타임, 제거 목록 또는 휠과 체크섬이 필요합니다. |

**검증 범위** · v1.1의 모의 UI·복구 시험과 패키지 무결성 검사를 수행했습니다. Windows와 Mac 실기기 설치, 실계정의 전체 자동 송수신은 별도 검증이 필요합니다.
