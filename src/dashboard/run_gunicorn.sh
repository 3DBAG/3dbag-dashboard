#!/bin/sh
cd "$(dirname "$0")/../.." || exit 1
exec gunicorn --pythonpath src --timeout 0 --bind 0.0.0.0:8050 dashboard.wsgi:server
