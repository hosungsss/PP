# 빨리빨리 1.4.1 · Linux Preview

Ubuntu 24.04 계열 x86_64 데스크톱이 대상입니다. Python 3.12와 Tk, venv, 인터넷, 사용자 D-Bus 세션과 잠금 해제된 Secret Service 키링이 필요합니다. 서버나 root 세션은 지원하지 않습니다.

1. 필요한 패키지를 확인합니다. Ubuntu 기준 예시 명령은 `sudo apt install python3.12-venv python3-tk gnome-keyring xdg-utils xterm fonts-noto-cjk` 입니다.
2. 압축을 풀고 Install.sh가 있는 폴더에서 일반 사용자로 `bash Install.sh`를 실행합니다. 설치기는 PyPI 패키지를 전용 가상환경에 설치합니다.
3. 앱 목록에서 빨리빨리 1.4.1을 선택하거나 `~/.local/bin/ppallippalli-141`로 시작합니다.
4. 사용할 gh, rclone, Codex CLI, Claude Code, Node.js 22 이상과 npm을 직접 설치하고 앱을 재시작합니다. Gemini CLI는 준비된 Node.js 환경에서 설치 및 진단으로 설치합니다. GitHub 인증은 터미널에서 `gh auth login`으로 먼저 완료하는 편이 좋습니다.
5. Linux에서는 업데이트 페이지에서 직접 설치본을 확인합니다. Windows 트레이와 한국어 음성은 제공하지 않습니다. 개인 데이터는 ~/.ppalli080에 보관됩니다. 기존 기기 키를 지우지 마세요.

설치 전 출처와 해시를 확인하세요. 그룹 질문이나 GitHub 평문 교환에는 직전 대화가 포함될 수 있습니다. 공개 저장소에 개인 대화를 기록하지 마세요.
