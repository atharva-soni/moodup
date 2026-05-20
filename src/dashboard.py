"""
Teacher Dashboard — Flask app serving mood log data on localhost.
Read-only view of anonymous mood trends. Runs in a background thread.
"""
import os
import threading
import time
from datetime import datetime
from flask import Flask, render_template, jsonify

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def create_app(cfg, mood_logger):
    templates_dir = os.path.join(_BASE_DIR, "templates")
    app = Flask(__name__, template_folder=templates_dir)

    @app.template_filter("ts_format")
    def ts_format(epoch):
        """Convert epoch timestamp to human-readable string."""
        try:
            return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError, OSError):
            return str(epoch)

    @app.route("/")
    def index():
        total = mood_logger.total_count()
        recent = mood_logger.recent(limit=100)
        # Counts for today (last 24h)
        since = int(time.time()) - 86400
        counts = mood_logger.zone_counts(since_ts=since)
        return render_template("dashboard.html",
                               total=total, recent=recent, counts=counts)

    @app.route("/api/counts")
    def api_counts():
        since = int(time.time()) - 86400
        return jsonify(mood_logger.zone_counts(since_ts=since))

    @app.route("/api/counts/<date_str>")
    def api_counts_for_date(date_str):
        """Zone counts for a specific date (YYYY-MM-DD)."""
        return jsonify(mood_logger.zone_counts_for_date(date_str))

    @app.route("/api/dates")
    def api_dates():
        """List of dates that have mood data."""
        return jsonify(mood_logger.available_dates())

    @app.route("/api/recent")
    def api_recent():
        return jsonify(mood_logger.recent(limit=50))

    return app


def start_dashboard(cfg, mood_logger):
    """Start Flask in a daemon thread. Non-blocking."""
    if not cfg["dashboard"]["enabled"]:
        print("[Dashboard] Disabled in config")
        return None

    app = create_app(cfg, mood_logger)
    host = cfg["dashboard"]["host"]
    port = cfg["dashboard"]["port"]

    def run():
        # Suppress Flask's default logging in production
        import logging
        log = logging.getLogger("werkzeug")
        log.setLevel(logging.WARNING)
        app.run(host=host, port=port, debug=False, use_reloader=False)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    print(f"[Dashboard] Running at http://{host}:{port}")
    return t
