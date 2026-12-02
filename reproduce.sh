#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python scripts/run_suite.py --suite full --build "${BUILD_MODE:-release}" --out "${1:-results/full-$(date -u +%Y%m%dT%H%M%SZ)}"
