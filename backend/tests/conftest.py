import os
import tempfile

# Point the app at a throwaway SQLite database before any rcm module reads its settings.
_TMP = tempfile.mkdtemp(prefix="rcm-test-")
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or (
    "sqlite:///" + os.path.join(_TMP, "test.db").replace("\\", "/"))
os.environ["DATA_DIR"] = _TMP
os.environ["ADMIN_TOKEN"] = "test-token"
os.environ.pop("SEED_FILE", None)

import functools
import http.server
import socketserver
import threading
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="session")
def fixture_server():
    handler = functools.partial(_Quiet, directory=str(FIXTURES))
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield f"http://127.0.0.1:{server.server_address[1]}"
        server.shutdown()
