#!/usr/bin/env bash
# Roda os testes de regras (Firestore/Storage) no Firebase Emulator Suite sem chaves/projeto real.
# Requer Node/npx e JDK 17 (firebase-tools 13.35.1; versões novas exigem JDK 25).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BASE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${BASE_DIR}"
FB_TOOLS_VERSION="${FB_TOOLS_VERSION:-13.35.1}"
npx --yes "firebase-tools@${FB_TOOLS_VERSION}" emulators:exec \
  --project demo-lume-voice --only auth,firestore,storage \
  "python3 tests/emulator/check_rules.py"
