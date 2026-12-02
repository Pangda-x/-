import argparse
from contextlib import closing
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import socket
import sqlite3
import threading
from urllib.parse import quote, urlsplit
from urllib.request import urlopen
import uuid
import webbrowser

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
from studio_audio import narrate, prepare

DATA = ROOT / "我的配音"
DATABASE = DATA / "studio.sqlite"
WEB = ROOT / "studio"
PORT = 18746
lock = threading.RLock()
prepare_lock = threading.Lock()
staged = {}
job = {"status": "idle"}


def db():
    conn = sqlite3.connect(DATABASE, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init():
    DATA.mkdir(exist_ok=True)
    with closing(db()) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS voice (
                id INTEGER PRIMARY KEY CHECK (id=1), words TEXT, seconds REAL, audio BLOB);
            CREATE TABLE IF NOT EXISTS works (
                id TEXT PRIMARY KEY, script TEXT, speed REAL, created TEXT, seconds REAL, audio BLOB);
        """)


def save_voice(raw, words, seconds):
    with closing(db()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO voice VALUES(1,?,?,?)", (words, seconds, raw))


def current_state():
    with closing(db()) as conn:
        ref = conn.execute("SELECT words, seconds FROM voice WHERE id=1").fetchone()
        rows = conn.execute("SELECT id,script,speed,created,seconds FROM works ORDER BY created DESC,rowid DESC")
        works = [dict(row) for row in rows]
    with lock:
        return {"voice": dict(ref) if ref else None, "works": works, "job": dict(job)}


def generate(task_id, script, speed, voice):
    def progress(message):
        with lock:
            job.update(message=message)
    try:
        raw, seconds = narrate(script, speed, voice, progress)
        with lock:
            with closing(db()) as conn, conn:
                conn.execute("INSERT INTO works VALUES (?,?,?,?,?,?)",
                             (task_id, script, speed, datetime.now().astimezone().isoformat(), seconds, raw))
            job.update(status="done", message="配音已存入作品架。")
    except Exception as exc:
        logging.exception("配音失败")
        with lock:
            job.update(status="failed", message=str(exc) if isinstance(exc, ValueError) else "这次配音没完成，请再试一次。")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def send_bytes(self, body, mime, status=200, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, obj, status=200):
        self.send_bytes(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def body(self, limit):
        size = int(self.headers.get("Content-Length", "0"))
        if not 0 < size <= limit:
            raise ValueError("文件为空或太大了，请选 30 MB 以内的录音。")
        return self.rfile.read(size)

    def host_ok(self):
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def audio(self, raw, filename=None):
        headers = {"Accept-Ranges": "bytes"}
        if filename:
            headers["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(filename)
        byte_range = self.headers.get("Range")
        if not byte_range:
            return self.send_bytes(raw, "audio/wav", headers=headers)
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", byte_range)
        if not match or not any(match.groups()):
            return self.send_bytes(b"", "audio/wav", 416, {"Content-Range": f"bytes */{len(raw)}"})
        low, high = match.groups()
        start = int(low) if low else max(0, len(raw) - int(high))
        end = min(int(high), len(raw)-1) if high and low else len(raw)-1
        if start > end:
            return self.send_bytes(b"", "audio/wav", 416, {"Content-Range": f"bytes */{len(raw)}"})
        headers["Content-Range"] = f"bytes {start}-{end}/{len(raw)}"
        return self.send_bytes(raw[start:end+1], "audio/wav", 206, headers)

    def do_GET(self):
        if not self.host_ok():
            return self.send_json({"error": "请从本机打开配音室。"}, 403)
        url = urlsplit(self.path)
        path = url.path
        if path == "/api/health":
            return self.send_json({"app": "panda-voice-studio"})
        if path == "/api/state":
            return self.send_json(current_state())
        if path == "/api/job":
            with lock:
                return self.send_json(dict(job))
        if path == "/audio/voice":
            with closing(db()) as conn:
                ref = conn.execute("SELECT audio FROM voice WHERE id=1").fetchone()
            if ref:
                return self.audio(ref[0])
        if re.fullmatch(r"/audio/staged/[a-f0-9]{32}", path):
            with lock:
                clip = staged.get(path.rsplit("/", 1)[1])
            if clip:
                return self.audio(clip[0])
        if re.fullmatch(r"/audio/[a-f0-9]{32}", path):
            with closing(db()) as conn:
                row = conn.execute("SELECT script,audio FROM works WHERE id=?", (path[7:],)).fetchone()
            if row:
                title = re.sub(r'[\\/:*?"<>|\s]+', "", row["script"])[:22] or "配音"
                return self.audio(row["audio"], f"胖达配音室-{title}.wav" if url.query == "save" else None)
        files = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css", "/cover.webp": "cover.webp"}
        if path in files:
            file = WEB / files[path]
            if file.is_file():
                return self.send_bytes(file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        self.send_json({"error": "找不到这份内容。"}, 404)

    do_HEAD = do_GET

    def do_POST(self):
        origin = self.headers.get("Origin", "")
        if not self.host_ok() or (origin and origin != "http://" + self.headers["Host"]) or self.headers.get("X-Studio") != "1":
            return self.send_json({"error": "请回到配音室再试。"}, 403)
        try:
            self.post()
        except (ValueError, TypeError) as exc:
            self.send_json({"error": str(exc) or "输入内容有误。"}, 400)
        except (ConnectionAbortedError, BrokenPipeError, ConnectionResetError):
            pass
        except Exception:
            logging.exception("请求失败")
            self.send_json({"error": "这次操作没完成，请重试。"}, 500)

    def post(self):
        target = re.fullmatch(r"/api/works/([a-f0-9]{32})/delete", self.path)
        if target:
            work_id = target[1]
            with lock:
                with closing(db()) as conn, conn:
                    conn.execute("DELETE FROM works WHERE id = ?", (work_id,))
                if job["status"] == "done" and job.get("id") == work_id:
                    job.clear()
                    job["status"] = "idle"
            return self.send_json({"ok": True})
        if self.path == "/api/prepare":
            if not prepare_lock.acquire(blocking=False):
                return self.send_json({"error": "正在整理上一段录音，请稍等。"}, 409)
            try:
                clip = prepare(self.body(30 * 1024 * 1024))
                token = uuid.uuid4().hex
                with lock:
                    if len(staged) >= 5:
                        del staged[next(iter(staged))]
                    staged[token] = clip
            finally:
                prepare_lock.release()
            return self.send_json({"token": token, "words": clip[1], "seconds": clip[2]})
        if self.path not in {"/api/voice", "/api/generate"}:
            return self.send_json({"error": "找不到这项操作。"}, 404)
        data = json.loads(self.body(24000))
        if not isinstance(data, dict):
            raise ValueError("请重新填写内容。")
        if self.path == "/api/voice":
            words = str(data.get("words", "")).strip()
            with lock:
                clip = staged.get(str(data.get("token")))
            if not clip or not 1 <= len(words) <= 500:
                raise ValueError("请重新选择录音，确认录音里的台词。")
            save_voice(clip[0], words, clip[2])
            return self.send_json({"ok": True})
        script = str(data.get("script", "")).strip()
        speed = float(data.get("speed", 1))
        if not 1 <= len(script) <= 1600 or not any(c.isalnum() for c in script):
            raise ValueError("请写 1 到 1600 字的台词。")
        if speed not in (.9, 1, 1.15):
            raise ValueError("请选择页面里的语速。")
        with closing(db()) as conn:
            voice = conn.execute("SELECT audio,words FROM voice WHERE id=1").fetchone()
        if not voice:
            raise ValueError("先添加自己的声音，就可以配音了。")
        with lock:
            if job["status"] == "running":
                return self.send_json({"error": "上一段还在配音，请稍等。"}, 409)
            task_id = uuid.uuid4().hex
            job.update(id=task_id, status="running", message="正在准备声音…")
            threading.Thread(target=generate, args=(task_id, script, speed, voice), daemon=True).start()
            self.send_json(dict(job), 202)


class StudioServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    init()
    logging.basicConfig(filename=DATA / "运行记录.log", encoding="utf-8", level=logging.WARNING)
    url = f"http://127.0.0.1:{PORT}"
    try:
        server = StudioServer(("127.0.0.1", PORT), Handler)
    except OSError:
        with urlopen(url + "/api/health", timeout=2) as response:
            if json.load(response).get("app") != "panda-voice-studio":
                raise
        if args.open:
            webbrowser.open(url)
        return
    if args.open:
        webbrowser.open(url)
    server.serve_forever()


if __name__ == "__main__":
    main()
