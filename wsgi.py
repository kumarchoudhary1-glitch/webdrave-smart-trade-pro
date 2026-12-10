"""Production WSGI entry point for Gunicorn / Render / Railway / Koyeb."""

from backend.notifier import run_full_scan_and_process
from app import create_app

app = create_app(start_worker=True)

try:
    run_full_scan_and_process(force=True, trigger_notifications=False)
except Exception:
    pass
