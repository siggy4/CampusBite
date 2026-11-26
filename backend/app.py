# backend/app.py
"""
CampusBite Flask application entry point.

Stack constraints enforced:
- Synchronous Flask only (no asyncio, Celery, Redis, WebSockets).
- Real-time updates via client-side 4-second HTTP short-polling (Fetch API).
- Frontend uses CDN Bootstrap 5 + Leaflet.js — no npm build chain here.
"""

from pathlib import Path
from flask import Flask, jsonify, send_file, redirect
from werkzeug.middleware.proxy_fix import ProxyFix
from backend.config import Config

from backend.routes.admin import admin_bp
from backend.routes.auth import auth_bp
from backend.routes.delivery import delivery_bp
from backend.routes.ledger import ledger_bp
from backend.routes.orders import orders_bp
from backend.routes.slots import slots_bp
from backend.routes.vendors import vendors_bp
from backend.routes.wallet import wallet_bp
from backend.routes.zones import zones_bp

BASE_DIR = Path(__file__).resolve().parent.parent


def create_app(config_object: type = Config) -> Flask:
    """Application factory — returns a fully configured Flask app."""
    app = Flask(__name__)
    app.config.from_object(config_object)
    # Honor X-Forwarded-* headers when accessed over public HTTPS tunnels (cross-network testing)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # --- Register API blueprints at /api/v1/ ---------------------------------
    app.register_blueprint(auth_bp,     url_prefix="/api/v1/auth")
    app.register_blueprint(zones_bp,    url_prefix="/api/v1/zones")
    app.register_blueprint(orders_bp,   url_prefix="/api/v1/orders")
    app.register_blueprint(wallet_bp,   url_prefix="/api/v1/wallet")
    app.register_blueprint(vendors_bp,  url_prefix="/api/v1/vendors")
    app.register_blueprint(slots_bp,    url_prefix="/api/v1/slots")
    app.register_blueprint(ledger_bp,   url_prefix="/api/v1/ledger")
    app.register_blueprint(delivery_bp, url_prefix="/api/v1/delivery")
    app.register_blueprint(admin_bp,    url_prefix="/api/v1/admin")

    # --- Friendly Root & Status Endpoints -----------------------------------
    @app.get("/")
    def index():
        # If HOME.html exists, serve it as the home page
        home_file = BASE_DIR / "HOME.html"
        if home_file.exists():
            return send_file(home_file)
        return jsonify({
            "service": "CampusBite Backend API",
            "status": "online",
            "version": "1.0.0",
            "endpoints": [
                "/api/v1/health",
                "/api/v1/auth/me",
                "/api/v1/zones",
                "/api/v1/zones/valid",
                "/api/v1/orders",
                "/api/v1/wallet/balance",
                "/api/v1/vendors",
                "/api/v1/slots",
                "/api/v1/ledger",
            ],
        }), 200

    @app.get("/health")
    @app.get("/api/v1/health")
    def health():
        return {"status": "ok", "service": "campusbite-backend"}, 200

    # --- Permissive static HTML page serving (case-insensitive) -------------
    @app.get("/<path:filename>")
    def serve_frontend_page(filename: str):
        # 1. Exact match in project root
        exact_path = BASE_DIR / filename
        if exact_path.is_file():
            return send_file(exact_path)

        # 2. Case-insensitive lookup for .html / .HTML / images
        lower_name = filename.lower()
        for candidate in BASE_DIR.glob("*"):
            if candidate.is_file() and candidate.name.lower() == lower_name:
                return send_file(candidate)

        # 3. Friendly redirect for common API paths typed without /api/v1/
        api_aliases = {
            "zones": "/api/v1/zones",
            "orders": "/api/v1/orders",
            "wallet": "/api/v1/wallet/balance",
            "vendors": "/api/v1/vendors",
            "slots": "/api/v1/slots",
            "me": "/api/v1/auth/me",
        }
        if lower_name in api_aliases:
            return redirect(api_aliases[lower_name])

        return jsonify({"error": f"Path '/{filename}' not found. Did you mean '/api/v1/{filename}'?"}), 404

    return app


# ---------------------------------------------------------------------------
# Entry point — binds to 0.0.0.0:5000 for LAN / Wi-Fi cross-device testing
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    application = create_app()
    application.run(
        host=Config.HOST,   # "0.0.0.0"
        port=Config.PORT,   # 5000
        debug=Config.DEBUG,
    )
