import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from clipper.cli import main
from clipper.fetch import download_drive, drive_file_id
from factories import setup_project

FILE_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz"


@pytest.mark.parametrize("url", [
    f"https://drive.google.com/file/d/{FILE_ID}/view?usp=sharing",
    f"https://drive.google.com/open?id={FILE_ID}",
    f"https://drive.google.com/uc?export=download&id={FILE_ID}",
])
def test_parses_drive_link_forms(url):
    assert drive_file_id(url) == FILE_ID


def test_youtube_is_refused():
    with pytest.raises(ValueError, match="YouTube links aren't supported"):
        drive_file_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
    with pytest.raises(ValueError, match="YouTube"):
        drive_file_id("https://youtu.be/dQw4w9WgXcQ")


def test_unknown_host_is_refused():
    with pytest.raises(ValueError, match="Only Google Drive"):
        drive_file_id("https://example.com/video.mp4")


@pytest.fixture
def drive_server():
    """Local stand-in for Drive: serves a real file, or an HTML page for private files."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if "private" in self.path:
                body, ctype, extra = b"<html>sign in</html>", "text/html", {}
            else:
                body, ctype = b"FAKEVIDEO" * 100, "video/mp4"
                extra = {"Content-Disposition": 'attachment; filename="my stream.mp4"'}
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            for k, v in extra.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/download"
    server.shutdown()


def test_download_keeps_drive_filename(drive_server, tmp_path):
    out = download_drive(FILE_ID, tmp_path / "downloads", base_url=drive_server)
    assert out.name == "my stream.mp4"
    assert out.read_bytes().startswith(b"FAKEVIDEO")


def test_private_file_gives_clear_message(drive_server, tmp_path):
    with pytest.raises(ValueError, match="Anyone with the link"):
        download_drive("privateFILE123456", tmp_path, base_url=drive_server)


def test_run_refuses_youtube_link_before_doing_anything(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    setup_project(tmp_path)
    assert main(["run", "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "--creator", "juan"]) == 1
    assert "YouTube links aren't supported" in capsys.readouterr().err
    assert not (tmp_path / "jobs").exists()
