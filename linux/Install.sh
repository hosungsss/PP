#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
if [ "$(id -u)" = 0 ]; then echo '일반 사용자 계정으로 실행하세요.' >&2; exit 1; fi
sha256sum -c --quiet SHA256SUMS
python3.12 -I -c 'import tkinter,sqlite3,venv' || { echo 'Python 3.12, venv, Tk를 먼저 설치하세요.'; exit 1; }
dest="$HOME/.local/share/PpalliPpalli-2.4.3"
if [ -e "$dest" ]; then echo "기존 설치 폴더 확인 필요: $dest"; exit 1; fi
mkdir -p "$HOME/.local/share/applications" "$HOME/.local/bin"
link="$HOME/.local/bin/ppallippalli-243"
desktop="$HOME/.local/share/applications/ppallippalli-243.desktop"
for f in "$link" "$desktop"; do
 if [[ -e "$f" || -L "$f" ]]; then echo "기존 항목 보존: $f"; exit 1; fi
done
mkdir "$dest"
cleanup() {
 if [[ "$(readlink "$link" || true)" == "$dest/Start.sh" ]]; then rm -- "$link"; fi
 rm -rf -- "$dest"
 echo '설치 실패 · 새 설치 폴더 정리 완료'
}
trap cleanup EXIT
cp -R payload/. "$dest/"
python3.12 -I -m venv "$dest/.venv"
"$dest/.venv/bin/python" -I -m pip install --only-binary=:all: -r requirements.txt
"$dest/.venv/bin/python" -I -m pip check
cd "$dest"
.venv/bin/python -B -E -s -c 'import desktop,storage,keyring.backends.SecretService,secretstorage,PIL,pypdf,mcp'
chmod 700 Start.sh
ln -s "$dest/Start.sh" "$HOME/.local/bin/ppallippalli-243"
.venv/bin/python -I - <<'PY'
from pathlib import Path
p=Path.cwd()
def escaped(s):
    return ''.join(('\\\\'+c if c in '"`$' else '\\\\\\\\' if c=='\\' else '%%' if c=='%' else c) for c in str(s))
path=Path.home()/'.local/share/applications/ppallippalli-243.desktop'
with path.open('x',encoding='utf-8') as stream:
    try:
        stream.write(f"""[Desktop Entry]
Type=Application
Name=빨리빨리 2.4.3
Comment=AI Messenger
Exec="{escaped(p/'Start.sh')}"
Icon={p/'rabbit.png'}
Terminal=false
Categories=Network;Chat;
""")
        stream.flush()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
PY
trap - EXIT
echo "설치 완료. 앱 목록 또는 $dest/Start.sh 로 실행하세요."
