#!/usr/bin/env bash
# Build local installers from the platform PyInstaller specs.
# Signing/notarization require developer credentials (see SIGNING.md).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
OUT="$ROOT/dist/studio-package"
DIST_PYI="$ROOT/dist"
rm -rf "$OUT"
mkdir -p "$OUT" "$DIST_PYI"

# Stage app files (no .env)
mkdir -p "$OUT/studio"
cp -a studio/. "$OUT/studio/"
find "$OUT/studio" -name '.env' -delete
find "$OUT/studio" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
find "$OUT/studio" -name '*.pyc' -delete
cp requirements.txt "$OUT/"
if [ -f "$OUT/.env" ]; then echo "Unexpected .env in package"; exit 1; fi

# Package scan must fail on .env / identity leaks
PY="${ROOT}/.venv/bin/python"
if [ ! -x "$PY" ]; then
  PY="$(command -v python3 || command -v python)"
fi
PYTHONPATH="$ROOT" "$PY" -m studio.packaging_scan "$OUT"

cat > "$OUT/SUPPORTED_OS.txt" <<EOF
macOS: 13 Ventura or later (Apple Silicon arm64). Signed and notarized when credentials are present.
Windows: Windows 10 21H2 or later (x64). Signed; SmartScreen may warn until reputation exists.
Upgrade keeps ~/.academic-outreach-studio/studio.sqlite. Uninstall leaves data unless delete is ticked.
EOF

cat > "$OUT/PERFORMANCE.txt" <<EOF
Cold start to S1: target <5s
Library search @ fixture: target <200ms
Fixture import: target <10s
Match: target <5s
Deterministic draft: target <2s
Navigation: target <300ms
Idle RSS: target <300MB
EOF

echo "Staged package at $OUT"

OS="$(uname -s)"
case "$OS" in
  Darwin|MINGW*|MSYS*|CYGWIN*|Windows_NT)
    ;;
  *)
    cat > "$OUT/INSTALLER_STATUS.txt" <<EOF
status=host_unsupported
host_os=$OS
detail=Native Mac/Windows installer binaries require Darwin or Windows builders.
staged_source=$OUT
specs=studio/packaging/build_macos.spec , studio/packaging/build_windows.spec
do_not=pyinstaller studio/__main__.py
EOF
    echo "Host OS '$OS' cannot produce Mac/Windows installers."
    echo "Staged source package is ready; run this script on macOS or Windows to build."
    echo "status written to $OUT/INSTALLER_STATUS.txt"
    # Non-zero so CI/scripts that expect a binary fail closed instead of shipping a fake installer.
    exit 2
    ;;
esac

PYI=".venv/bin/pyinstaller"
if [ ! -x "$PYI" ]; then
  echo "ERROR: $PYI missing. Install with: .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

# Refuse bare entry builds — they omit templates/static and brick the UI.
refuse_bare() {
  echo "ERROR: Refusing bare 'pyinstaller studio/__main__.py'." >&2
  echo "Use the platform .spec so templates/static/data ship inside the bundle." >&2
  exit 1
}

verify_datas() {
  local root="$1"
  if [ ! -d "$root/studio/templates" ] && [ ! -d "$root/_internal/studio/templates" ]; then
    # onefile extracts at runtime; for onedir check collected datas
    if ! find "$root" -type d -name templates 2>/dev/null | grep -q .; then
      echo "ERROR: Built bundle is missing studio/templates (bare build symptom)." >&2
      exit 1
    fi
  fi
  echo "Verified templates present under $root"
}

case "$OS" in
  Darwin)
    echo "Building macOS arm64 onedir via build_macos.spec…"
    "$PYI" --noconfirm --distpath "$DIST_PYI" --workpath "$DIST_PYI/pyi-work" \
      studio/packaging/build_macos.spec
    APP_DIR="$DIST_PYI/AcademicOutreachStudio"
    if [ ! -d "$APP_DIR" ]; then
      echo "ERROR: Expected $APP_DIR after PyInstaller." >&2
      exit 1
    fi
    verify_datas "$APP_DIR"
    echo "UNSIGNED macOS build at $APP_DIR — see studio/packaging/SIGNING.md"
    echo "status=macos_unsigned" > "$OUT/INSTALLER_STATUS.txt"
    ;;
  MINGW*|MSYS*|CYGWIN*|Windows_NT)
    echo "Building Windows EXE via build_windows.spec…"
    "$PYI" --noconfirm --distpath "$DIST_PYI" --workpath "$DIST_PYI/pyi-work" \
      studio/packaging/build_windows.spec
    EXE="$DIST_PYI/AcademicOutreachStudio.exe"
    if [ ! -f "$EXE" ] && [ ! -d "$DIST_PYI/AcademicOutreachStudio" ]; then
      echo "ERROR: Expected Windows artifact under $DIST_PYI" >&2
      exit 1
    fi
    echo "UNSIGNED Windows build under $DIST_PYI — run signtool per SIGNING.md"
    echo "status=windows_unsigned" > "$OUT/INSTALLER_STATUS.txt"
    ;;
esac
