import os
from decimal import Decimal
from flask import Flask, render_template
from werkzeug.middleware.proxy_fix import ProxyFix

from config import config_by_name
from app.extensions import csrf, db, login_manager


def create_app(config_name: str = "default") -> Flask:
    """Application factory for Smart Expense Tracker."""
    app = Flask(__name__, instance_relative_config=True)
    cfg = config_by_name.get(config_name, config_by_name["default"])
    app.config.from_object(cfg)

    if config_name == "production":
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1
        )

    if config_name != "testing":
        env_db_url = os.environ.get("DATABASE_URL")
        if env_db_url:
            env_db_url = env_db_url.strip().strip('"').strip("'")
            if env_db_url.startswith("postgres://"):
                env_db_url = env_db_url.replace("postgres://", "postgresql+psycopg2://", 1)
            app.config["SQLALCHEMY_DATABASE_URI"] = env_db_url

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Register blueprints
    from app.routes.auth import auth_bp
    from app.routes.dashboard import dashboard_bp
    from app.routes.transactions import transactions_bp
    from app.routes.budgets import budgets_bp
    from app.routes.savings import savings_bp
    from app.routes.reports import reports_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(transactions_bp)
    app.register_blueprint(budgets_bp)
    app.register_blueprint(savings_bp)
    app.register_blueprint(reports_bp)

    # Template filters
    @app.template_filter("currency")
    def format_currency(value, symbol: str = "$") -> str:
        if value is None:
            value = Decimal("0.00")
        dec = Decimal(str(value)).quantize(Decimal("0.01"))
        if dec < 0:
            return f"-{symbol}{abs(dec):,.2f}"
        return f"{symbol}{dec:,.2f}"

    # Security response headers
    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    # Error handlers
    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("error.html", code=403, title="Access Denied", message="You do not have permission to access this resource."), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("error.html", code=404, title="Page Not Found", message="The requested page could not be found."), 404

    @app.errorhandler(413)
    def file_too_large(_err):
        return render_template("error.html", code=413, title="File Too Large", message="Uploaded file exceeds the maximum allowed size."), 413

    with app.app_context():
        from app import models  # noqa: F401
        try:
            db.create_all()
        except Exception as exc:
            print(f"[STARTUP ERROR] Database initialization failed: {exc}", flush=True)
            raise

    return app
