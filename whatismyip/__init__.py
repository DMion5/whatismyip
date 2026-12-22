"""Check Your Internet Connection — Flask application factory."""

import os
import re
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, abort
from flask_compress import Compress
from flask_cors import CORS

from whatismyip.db import _DEFAULT_METRICS_DB_PATH
from whatismyip.site_config import load_site_config

__version__ = "1.11.5"

_APP_ROOT = os.path.join(os.path.dirname(__file__), "..")
load_dotenv(os.path.join(_APP_ROOT, ".env"))


_HOST_LABEL = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
_HTTPS_ORIGIN = re.compile(
    rf"https://(?:{_HOST_LABEL}(?:\.{_HOST_LABEL})*|\[[0-9a-fA-F:.]+\])(?::[0-9]{{1,5}})?"
)


def _hostinfo_origins(app: Flask) -> list:
    """Keep the split-stack origins and allow explicitly configured HTTPS clients."""
    origins = [
        app.config["SERVER_URL"],
        app.config["IPV4_SERVER_URL"],
        app.config["IPV6_SERVER_URL"],
    ]
    extra_origins = app.config["HOSTINFO_ALLOWED_ORIGINS"]
    invalid = "HOSTINFO_ALLOWED_ORIGINS must be a JSON array of exact HTTPS origins."
    if not isinstance(extra_origins, list):
        raise ValueError(invalid)
    for origin in extra_origins:
        if (
            not isinstance(origin, str)
            or len(origin) > 300
            or not _HTTPS_ORIGIN.fullmatch(origin)
        ):
            raise ValueError(invalid)
        try:
            parsed = urlsplit(origin)
            if len(parsed.hostname) > 253 or parsed.port == 0:
                raise ValueError
        except ValueError:
            raise ValueError(invalid) from None
        # Flask-CORS interprets some strings as patterns, including bracketed IPv6
        # addresses. Match only this complete origin, with all characters escaped.
        origins.append(re.compile(r"\A" + re.escape(origin) + r"\Z", re.IGNORECASE))
    return origins


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.from_object("config.Config")
    app.config.from_prefixed_env()
    app.logger.propagate = False
    app.config.setdefault("METRICS_DB_PATH", _DEFAULT_METRICS_DB_PATH)

    if test_config:
        app.config.update(test_config)

    Compress(app)

    CORS(
        app,
        resources={
            "/hostinfo": {
                "origins": _hostinfo_origins(app),
                "methods": ["GET"],
                "supports_credentials": False,
                "vary_header": True,
            }
        },
    )

    load_site_config(app)

    @app.after_request
    def disable_browser_cache(response):
        """Prevent browsers and intermediary caches from retaining responses."""
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, max-age=0"
        )
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        return response

    @app.context_processor
    def inject_globals():
        return dict(
            site_url=app.config["SERVER_URL"],
            ipv4_url=app.config["IPV4_SERVER_URL"],
            ipv6_url=app.config["IPV6_SERVER_URL"],
            bing_verification_token=app.config.get("BING_VERIFICATION_TOKEN", ""),
            app_version=__version__,
        )

    from whatismyip.routes.api import bp as api_bp
    from whatismyip.routes.main import bp as main_bp
    from whatismyip.routes.metrics import bp as metrics_bp
    from whatismyip.routes.pages import bp as pages_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(pages_bp)
    app.register_blueprint(metrics_bp)

    if app.config.get("TESTING"):

        @app.route("/trigger-500")
        def trigger_500():
            abort(500)

    return app


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    create_app().run(host="0.0.0.0", port=port, debug=True)  # nosec  # fmt: skip
