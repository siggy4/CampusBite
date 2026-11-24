# backend/app.py
"""
CampusBite Flask application entry point.

Stack constraints enforced:
- Synchronous Flask only (no asyncio, Celery, Redis, WebSockets).
- Real-time updates via client-side 4-second HTTP short-polling (Fetch API).
- Frontend uses CDN Bootstrap 5 + Leaflet.js — no npm build chain here.
"""

from flask import Flask
from backend.config import Config

from backend.routes.auth_stub import auth_bp
from backend.routes.orders import orders_bp
from backend.routes.wallet import wallet_bp
from backend.routes.zones import zones_bp


def create_app(config_object: type = Config) -> Flask:
    """Application factory — returns a fully configured Flask app."""
    app = Flask(__name__)
    app.config.from_object(config_object)

    # --- Register blueprints ------------------------------------------------
    app.register_blueprint(auth_bp,   url_prefix="/api/v1/auth")
    app.register_blueprint(zones_bp,  url_prefix="/api/v1/zones")
    app.register_blueprint(orders_bp, url_prefix="/api/v1/orders")
    app.register_blueprint(wallet_bp, url_prefix="/api/v1/wallet")

    @app.get("/api/v1/health")
    def health():
        return {"status": "ok", "service": "campusbite-backend"}, 200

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
