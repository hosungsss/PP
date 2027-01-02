#!/bin/bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
src="$PWD"
dest="$HOME/Applications/PpalliPpalli-2.4.1"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:/usr/bin:/bin:/usr/sbin:/sbin"
if [[ "${PP_INSTALL_CHECK_ONLY:-}" == 1 && -n "${PP_TEST_PYTHON_DIR:-}" ]]; then export PATH="$PP_TEST_PYTHON_DIR:$PATH"; fi
[[ "$(uname)" == Darwin && "$(sw_vers -productVersion | cut -d. -f1)" -ge 14 ]] || { echo 'macOS 14 이상이 필요합니다.'; exit 1; }
if [[ -x "$dest/Start.command" && -f "$dest/.complete" ]]; then exec "$dest/Start.command"; fi
echo '1/4 설치 파일 확인 중'
shasum -a 256 -c SHA256SUMS >/dev/null
echo '2/4 Python 및 Tk 확인 중'
if ! python3.12 -I -c 'import tkinter,venv' 2>/dev/null; then
 if ! command -v brew >/dev/null; then
  echo 'Homebrew를 설치한 뒤 Install.command를 다시 실행하세요.'
  open https://brew.sh
  exit 1
 fi
 osascript -e 'display dialog "Homebrew로 Python 3.12와 Tk를 설치할까요?" buttons {"취소","설치"} default button "설치" cancel button "취소"'
 brew install python@3.12 python-tk@3.12 || brew install python@3.12 python-tk@3.12
fi
arch=$(python3.12 -I -c 'import tkinter,platform;print(platform.machine())')
wheels="$src/macosx_14_0_$arch"
[[ -d "$wheels" ]]
mkdir -p "$HOME/Applications"
mkdir "$dest" || { echo '기존 설치 폴더를 보존했습니다. 폴더를 확인하세요.'; exit 1; }
trap 'if [[ ! -f "$dest/.complete" ]]; then rm -rf -- "$dest"; fi' EXIT
echo '3/4 빨리빨리 설치 중'
cp -R payload/. "$dest/"
cd "$dest"
python3.12 -I -m venv .venv
.venv/bin/python -I -m pip --isolated install --no-index --only-binary=:all: --find-links "$wheels" cryptography PyNaCl mcp keyring filelock pillow tkinterdnd2 pypdf
echo '4/4 실행 환경 확인 중'
.venv/bin/python -I -m pip check
.venv/bin/python -E -s -B -c 'import desktop,components,keyring.backends.macOS,relay_mcp,pypdf,tkinter;tkinter.Tk().destroy()'
touch .complete
echo "설치 완료. 다음 실행은 $dest/Start.command"
[[ "${PP_INSTALL_CHECK_ONLY:-}" == 1 ]] && exit 0
exec "$dest/Start.command"
