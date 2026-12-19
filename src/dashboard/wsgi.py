import sys
from pathlib import Path

# Direct script and wsgi:server launches otherwise resolve dashboard.py as the package.
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dashboard.dashboard import app

server = app.server

if __name__ == "__main__":
    app.run(port=8050)
