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

# ---------------------------------------------------------------------------
# Blueprint imports — enable as routes are implemented
# ---------------------------------------------------------------------------
from backend.routes.auth import auth_bp
from backend.routes.vendors import vendors_bp
# from backend.routes.menu import menu_bp
# from backend.routes.orders import orders_bp
# from backend.routes.delivery import delivery_bp
# from backend.routes.wallet import wallet_bp
# from backend.routes.zones import zones_bp
from backend.routes.slots import slots_bp
from backend.routes.ledger import ledger_bp


def create_app(config_object: type = Config) -> Flask:
    """Application factory — returns a fully configured Flask app."""
    app = Flask(__name__)
    app.config.from_object(config_object)

    # --- register blueprints (uncomment as routes are implemented) ----------
    app.register_blueprint(auth_bp,      url_prefix="/api/v1/auth")
    app.register_blueprint(vendors_bp,   url_prefix="/api/v1/vendors")
    # app.register_blueprint(menu_bp,      url_prefix="/api/v1/menu")
    # app.register_blueprint(orders_bp,    url_prefix="/api/v1/orders")
    # app.register_blueprint(delivery_bp,  url_prefix="/api/v1/delivery")
    # app.register_blueprint(wallet_bp,    url_prefix="/api/v1/wallet")
    # app.register_blueprint(zones_bp,     url_prefix="/api/v1/zones")
    app.register_blueprint(slots_bp,     url_prefix="/api/v1/slots")
    app.register_blueprint(ledger_bp,    url_prefix="/api/v1/ledger")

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
