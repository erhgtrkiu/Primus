"""Primus — локальный сервер: раздаёт веб-чат и проксирует запросы к ИИ.

Поддерживает два бэкенда:
  * Ollama (локально, по умолчанию) — http://127.0.0.1:11434
  * Любой OpenAI-совместимый API (OpenRouter, OpenAI, ...) — ключ и адрес
    передаёт клиент в поле "remote", ответ конвертируется в формат Ollama,
    чтобы фронтенду было всё равно, откуда пришёл поток.
"""
import json
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OLLAMA_URL = "http://127.0.0.1:11434/api/chat"
ROOT = Path(__file__).parent
PORT = 8760


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            data = (ROOT / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/api/chat":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length))
        try:
            if payload.get("remote"):
                self.proxy_openai(payload)
            else:
                payload.pop("remote", None)
                self.proxy_ollama(payload)
        except Exception as e:
            try:
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode())
            except (ConnectionAbortedError, BrokenPipeError):
                pass

    # ---------- Ollama (локально) ----------
    def proxy_ollama(self, payload):
        req = urllib.request.Request(
            OLLAMA_URL,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=600) as resp:
            self.begin_stream()
            while True:
                chunk = resp.readline()
                if not chunk:
                    break
                if not self.emit(chunk):
                    break

    # ---------- OpenAI-совместимый API ----------
    def proxy_openai(self, payload):
        remote = payload["remote"]  # {base_url, api_key, model}
        base = remote["base_url"].rstrip("/")
        stream = bool(payload.get("stream", True))
        body = {
            "model": remote["model"],
            "messages": payload["messages"],
            "stream": stream,
        }
        opts = payload.get("options") or {}
        if "temperature" in opts:
            body["temperature"] = opts["temperature"]
        if payload.get("format") == "json":
            body["response_format"] = {"type": "json_object"}

        req = urllib.request.Request(
            base + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer " + remote["api_key"],
            },
        )
        with urllib.request.urlopen(req, timeout=600) as resp:
            self.begin_stream()
            if not stream:
                data = json.loads(resp.read())
                content = data["choices"][0]["message"]["content"]
                self.emit(json.dumps({"message": {"content": content}}).encode() + b"\n")
                return
            # конвертация SSE -> ndjson формата Ollama
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    delta = json.loads(data)["choices"][0]["delta"].get("content")
                except (KeyError, IndexError, json.JSONDecodeError):
                    continue
                if delta:
                    out = json.dumps({"message": {"content": delta}}, ensure_ascii=False)
                    if not self.emit(out.encode() + b"\n"):
                        break

    # ---------- утилиты ----------
    def begin_stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()

    def emit(self, chunk):
        try:
            self.wfile.write(chunk)
            self.wfile.flush()
            return True
        except (ConnectionAbortedError, BrokenPipeError):
            return False


if __name__ == "__main__":
    print(f"Primus запущен: http://localhost:{PORT}")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
