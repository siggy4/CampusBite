#!/usr/bin/env bash
# scripts/start.sh — CampusBite Unified Startup & Module Test Runner
#
# Usage:
#   ./scripts/start.sh              # Init/seed DB, run all module tests, start Flask on 0.0.0.0:5000
#   ./scripts/start.sh --test-only  # Init/seed DB and run all module tests without starting server
#   ./scripts/start.sh --skip-tests # Init/seed DB and start Flask directly
#
# Invariants respected:
#   - Synchronous Flask only (no asyncio, Celery, Redis, WebSockets)
#   - SQLite3 embedded DB (PRAGMA foreign_keys = ON, BEGIN IMMEDIATE)
#   - Binds 0.0.0.0:5000 for local laptop & Android Wi-Fi testing

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

MODE="all"
if [[ "${1:-}" == "--test-only" ]]; then
    MODE="test-only"
elif [[ "${1:-}" == "--skip-tests" ]]; then
    MODE="skip-tests"
elif [[ -n "${1:-}" ]]; then
    echo "Usage: $0 [--test-only | --skip-tests]"
    exit 1
fi

# ---------------------------------------------------------------------------
# 1. Locate Python interpreter (.venv preferred, fallback to python3)
# ---------------------------------------------------------------------------
if [[ -x "$PROJECT_ROOT/.venv/bin/python" ]]; then
    PYTHON="$PROJECT_ROOT/.venv/bin/python"
else
    PYTHON="$(command -v python3 || true)"
    if [[ -z "$PYTHON" ]]; then
        echo "[start] ERROR: Neither .venv/bin/python nor python3 was found." >&2
        exit 1
    fi
    echo "[start] WARNING: .venv not found; using system python3 ($PYTHON)."
fi

export PYTHONPATH="$PROJECT_ROOT"

echo "============================================================"
echo "  CampusBite — Pre-Flight Init, Module Tests & Server Boot"
echo "============================================================"

# ---------------------------------------------------------------------------
# 2. Initialize & Seed SQLite Database (idempotent)
# ---------------------------------------------------------------------------
echo "[1/3] Initialising and seeding SQLite database (campusbite.db)..."
"$PYTHON" scripts/seed_db.py

# ---------------------------------------------------------------------------
# 3. Run Automated Module & Integration Tests
# ---------------------------------------------------------------------------
if [[ "$MODE" != "skip-tests" ]]; then
    echo ""
    echo "[2/3] Running all module tests (zones, routes, auth/vendors/slots/ledger)..."
    "$PYTHON" -m pytest \
        tests/test_zones.py \
        tests/test_routes.py \
        tests/test_francis_routes.py \
        tests/test_rbac_and_map.py \
        tests/test_placeholder.py \
        -v --tb=short
    echo "[start] All module tests passed!"
else
    echo ""
    echo "[2/3] Skipping tests (--skip-tests)."
fi

if [[ "$MODE" == "test-only" ]]; then
    echo ""
    echo "[start] --test-only complete. Server not started."
    exit 0
fi

# ---------------------------------------------------------------------------
# 4. Detect Local Wi-Fi IP for Android / Multi-Device Testing
# ---------------------------------------------------------------------------
LAN_IP="$("$PYTHON" -c "
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.connect(('8.8.8.8', 80))
    print(s.getsockname()[0])
except Exception:
    print('127.0.0.1')
finally:
    s.close()
")"

echo ""
echo "[3/3] Starting synchronous Flask server on 0.0.0.0:5000..."
echo "------------------------------------------------------------"
echo "  Laptop URL  : http://127.0.0.1:5000/"
echo "  Android URL : http://${LAN_IP}:5000/  (same Wi-Fi/hotspot)"
echo "  API Health  : http://127.0.0.1:5000/api/v1/health"
echo "  Valid Zones : http://127.0.0.1:5000/api/v1/zones/valid"
echo "------------------------------------------------------------"
echo "  Press Ctrl+C to stop the server."
echo ""

exec "$PYTHON" backend/app.py
