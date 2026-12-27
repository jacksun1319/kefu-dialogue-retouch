#!/usr/bin/env bash
# 运行 retouch_chat.py；首次使用时自动创建虚拟环境并安装 Pillow、numpy。
# 兼容 macOS / Linux（venv/bin/python）与 Windows Git Bash（venv/Scripts/python.exe）。
set -euo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="${KEFU_RETOUCH_VENV:-$HOME/.cache/kefu-dialogue-retouch/venv}"

pick_py() {
  if [ -x "$VENV/bin/python" ]; then echo "$VENV/bin/python"; return 0; fi
  if [ -f "$VENV/Scripts/python.exe" ]; then echo "$VENV/Scripts/python.exe"; return 0; fi
  return 1
}

if ! PY="$(pick_py)"; then
  mkdir -p "$(dirname "$VENV")"
  if command -v python3 >/dev/null 2>&1; then python3 -m venv "$VENV"; else python -m venv "$VENV"; fi
  PY="$(pick_py)" || { echo "虚拟环境创建失败：$VENV" >&2; exit 1; }
  "$PY" -m pip install --quiet --disable-pip-version-check pillow numpy
fi

if [ "${1:-}" = "--selftest" ]; then
  shift
  exec "$PY" "$DIR/selftest.py" "$@"
fi

exec "$PY" "$DIR/retouch_chat.py" "$@"
