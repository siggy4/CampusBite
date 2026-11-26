#!/usr/bin/env bash
# scripts/start.sh — CampusBite Unified Startup & Module Test Runner
#
# Usage:
#   ./scripts/start.sh              # Init/seed DB, run all module tests, start Flask on 0.0.0.0:5000
#   ./scripts/start.sh --test-only  # Init/seed DB and run all module tests without starting server
#   ./scripts/start.sh --skip-tests # Init/seed DB and start Flask directly
#   ./scripts/start.sh --public     # Also expose HTTPS URL for mobile data / off-campus testers
#
# Invariants respected:
#   - Synchronous Flask only (no asyncio, Celery, Redis, WebSockets)
#   - SQLite3 embedded DB (PRAGMA foreign_keys = ON, BEGIN IMMEDIATE)
#   - Binds 0.0.0.0:5000 for local laptop & Android Wi-Fi testing

set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_ROOT"

RUN_TESTS=1
START_SERVER=1
PUBLIC_TUNNEL=0

for arg in "$@"; do
    case "$arg" in
        --test-only)
            START_SERVER=0
            ;;
        --skip-tests)
            RUN_TESTS=0
            ;;
        --public|--mobile)
            PUBLIC_TUNNEL=1
            ;;
        -h|--help)
            echo "Usage: $0 [--test-only | --skip-tests] [--public]"
            echo "  --test-only   Seed SQLite DB and run all pytest modules without booting Flask"
            echo "  --skip-tests  Seed SQLite DB and boot Flask immediately"
            echo "  --public      Also open a public HTTPS tunnel for cross-Wi-Fi / cellular testing"
            exit 0
            ;;
        *)
            echo "Usage: $0 [--test-only | --skip-tests] [--public]" >&2
            exit 1
            ;;
    esac
done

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
if [[ "$RUN_TESTS" -eq 1 ]]; then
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

if [[ "$START_SERVER" -eq 0 ]]; then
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
echo "  Laptop URL   : http://127.0.0.1:5000/"
echo "  Same-Wi-Fi   : http://${LAN_IP}:5000/  (Android on same Wi-Fi/hotspot)"
echo "  Campus Map   : http://127.0.0.1:5000/vendors.html#campus-map-section"
echo "  API Health   : http://127.0.0.1:5000/api/v1/health"
echo "  Valid Zones  : http://127.0.0.1:5000/api/v1/zones/valid"
echo "------------------------------------------------------------"

if [[ "$PUBLIC_TUNNEL" -eq 1 ]]; then
    if "$PYTHON" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/api/v1/health', timeout=1)" >/dev/null 2>&1; then
        echo ""
        echo "[start] ERROR: Port 5000 is already in use by an existing server process." >&2
        echo "[start] Stop the older terminal (Ctrl+C) or run 'fuser -k 5000/tcp', then re-run '$0 --public'." >&2
        exit 1
    fi

    "$PYTHON" backend/app.py &
    SERVER_PID=$!
    TUNNEL_PID=""
    TUNNEL_LOG="$(mktemp -t campusbite-tunnel.XXXXXX.log)"

    cleanup() {
        if [[ -n "${TUNNEL_PID:-}" ]] && kill -0 "$TUNNEL_PID" 2>/dev/null; then
            kill "$TUNNEL_PID" 2>/dev/null || true
            wait "$TUNNEL_PID" 2>/dev/null || true
        fi
        if kill -0 "$SERVER_PID" 2>/dev/null; then
            echo ""
            echo "[start] Stopping Flask server (PID $SERVER_PID)..."
            kill "$SERVER_PID" 2>/dev/null || true
            wait "$SERVER_PID" 2>/dev/null || true
        fi
        rm -f "${TUNNEL_LOG:-}"
    }
    trap cleanup EXIT INT TERM

    for _ in $(seq 1 30); do
        if ! kill -0 "$SERVER_PID" 2>/dev/null; then
            echo "[start] ERROR: Flask exited unexpectedly on startup (is port 5000 busy?)." >&2
            exit 1
        fi
        if "$PYTHON" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/api/v1/health', timeout=1)" >/dev/null 2>&1; then
            break
        fi
        sleep 0.5
    done

    CLOUDFLARED_BIN="$(command -v cloudflared || true)"
    if [[ -z "$CLOUDFLARED_BIN" && -x "$HOME/.local/bin/cloudflared" ]]; then
        CLOUDFLARED_BIN="$HOME/.local/bin/cloudflared"
    fi

    print_public_banner() {
        local url="$1"
        echo ""
        echo "============================================================"
        echo "  MOBILE DATA / OFF-CAMPUS HTTPS URL READY:"
        echo "    Login     : ${url}/LOGIN.HTML"
        echo "    Home      : ${url}/HOME.html"
        echo "    Drop Map  : ${url}/vendors.html#campus-map-section"
        echo "    API Health: ${url}/api/v1/health"
        echo "============================================================"
        echo "  Open any https:// link above on 4G/5G mobile data."
        echo "  Note: http://${LAN_IP}:5000/ only works on the same Wi-Fi."
        echo "  Press Ctrl+C to stop both tunnel and Flask server."
        echo ""
    }

    echo ""
    echo "[public] Opening cross-network HTTPS tunnel (works off-campus / on mobile data)..."
    if [[ -n "$CLOUDFLARED_BIN" ]]; then
        echo "[public] Provider: Cloudflare Quick Tunnel (--protocol http2)"
        "$CLOUDFLARED_BIN" tunnel --protocol http2 --no-autoupdate --url http://127.0.0.1:5000 >"$TUNNEL_LOG" 2>&1 &
        TUNNEL_PID=$!
        PUBLIC_URL=""
        REGISTERED=0
        for _ in $(seq 1 40); do
            if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then
                echo "[public] cloudflared exited unexpectedly:" >&2
                cat "$TUNNEL_LOG" >&2
                exit 1
            fi
            if [[ -z "$PUBLIC_URL" ]]; then
                PUBLIC_URL="$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$TUNNEL_LOG" | head -n 1 || true)"
            fi
            if grep -q "Registered tunnel connection" "$TUNNEL_LOG" 2>/dev/null; then
                REGISTERED=1
            fi
            if [[ -n "$PUBLIC_URL" && "$REGISTERED" -eq 1 ]]; then
                break
            fi
            sleep 0.5
        done
        if [[ -n "$PUBLIC_URL" ]]; then
            print_public_banner "$PUBLIC_URL"
        else
            echo "[public] Waiting for Cloudflare tunnel URL (logs):"
            cat "$TUNNEL_LOG"
        fi
        wait "$TUNNEL_PID"
    elif command -v ngrok >/dev/null 2>&1; then
        echo "[public] Provider: ngrok"
        echo "[public] Share the printed https://*.ngrok-free.app URL. Press Ctrl+C to stop both."
        ngrok http 5000
    elif command -v ssh >/dev/null 2>&1; then
        echo "[public] Provider: localhost.run over SSH (non-TUI mode)"
        ssh -T -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -o ExitOnForwardFailure=yes -R 80:127.0.0.1:5000 nokey@localhost.run </dev/null >"$TUNNEL_LOG" 2>&1 &
        TUNNEL_PID=$!
        PUBLIC_URL=""
        for _ in $(seq 1 30); do
            if ! kill -0 "$TUNNEL_PID" 2>/dev/null; then
                echo "[public] localhost.run exited unexpectedly:" >&2
                cat "$TUNNEL_LOG" >&2
                exit 1
            fi
            PUBLIC_URL="$(grep -oE 'https://[a-z0-9.-]+\.lhr\.life' "$TUNNEL_LOG" | head -n 1 || true)"
            if [[ -n "$PUBLIC_URL" ]]; then
                break
            fi
            sleep 0.5
        done
        if [[ -n "$PUBLIC_URL" ]]; then
            print_public_banner "$PUBLIC_URL"
        else
            cat "$TUNNEL_LOG"
        fi
        wait "$TUNNEL_PID"
    else
        echo "[public] ERROR: No tunnel client found (install cloudflared, ngrok, or openssh-client)." >&2
        echo "[public] Continuing with local server only on http://${LAN_IP}:5000/..."
        wait "$SERVER_PID"
    fi
else
    echo "  Tip: Run '$0 --public' for an HTTPS URL across different Wi-Fi/cellular networks."
    echo "  Press Ctrl+C to stop the server."
    echo ""
    exec "$PYTHON" backend/app.py
fi
