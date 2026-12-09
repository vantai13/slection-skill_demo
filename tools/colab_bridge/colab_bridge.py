"""Forward a local OpenAI-compatible API to Ollama in a named Colab session."""

import argparse
import base64
import binascii
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import selectors
import shutil
import stat
import subprocess
import tempfile
import threading
import time


ROOT = Path(__file__).resolve().parent
DEFAULT_PORT = 11436
DEFAULT_KEY_FILE = ROOT / ".colab_bridge.key"
MAX_BODY = 1024 * 1024
REMOTE_TIMEOUT = 600
# Claude, 09/12: a colab exec that sends nothing for this long is treated as stuck;
# the bridge restarts the kernel (Ollama keeps running) and retries the request.
FIRST_BYTE_TIMEOUT = 90
RETRIES = 2
MODELS = "/v1/models"
CHAT = "/v1/chat/completions"
STATUS_LINE = re.compile(rb"API-STATUS ([2-5][0-9]{2}) ([a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+)")


class BridgeError(Exception):
    """An error message safe to return to the local client."""


class StuckExecError(BridgeError):
    """colab exec produced no output before FIRST_BYTE_TIMEOUT."""


def model_request_code(route, payload):
    if (route, payload is None) not in {(MODELS, True), (CHAT, False)}:
        raise ValueError("Unsupported Ollama request")
    encoded = None if payload is None else base64.b64encode(payload).decode("ascii")
    method = "GET" if payload is None else "POST"
    # Interpolated values are an allowlisted route/method and a base64 literal.
    # Keep the request in a function so it leaves no payload in kernel globals.
    return f"""
def _dsh_ollama_request():
    import base64
    from http.client import HTTPConnection

    raw = {encoded!r}
    body = None if raw is None else base64.b64decode(raw, validate=True)
    headers = {{}} if body is None else {{'Content-Type': 'application/json'}}
    connection = HTTPConnection('127.0.0.1', 11434, timeout={REMOTE_TIMEOUT})
    try:
        connection.request({method!r}, {route!r}, body=body, headers=headers)
        with connection.getresponse() as response:
            media = response.headers.get_content_type()
            print('API-STATUS', response.status, media, flush=True)
            if media == 'text/event-stream':
                for line in response:
                    print('API-DATA', base64.b64encode(line).decode('ascii'), flush=True)
            else:
                for chunk in iter(lambda: response.read(16384), b''):
                    print('API-DATA', base64.b64encode(chunk).decode('ascii'), flush=True)
            print('API-END', flush=True)
    finally:
        connection.close()

try:
    _dsh_ollama_request()
finally:
    del _dsh_ollama_request
"""


class ColabExecutor:
    def __init__(self, session):
        self.session = session
        self.executable = shutil.which("colab") or Path.home() / ".local/bin/colab"

    def __call__(self, code, timeout):
        # Use a private file in this workspace, including when TMPDIR is elsewhere.
        deadline = time.monotonic() + timeout
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".py", dir=ROOT) as script:
            script.write(code)
            script.flush()
            command = [
                self.executable, "exec", "-s", self.session,
                "-f", script.name, "--timeout", str(timeout),
            ]
            try:
                process = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                raise BridgeError("Could not start colab exec. Check the Colab CLI installation.") from None

            with process:
                try:
                    yield from self.read_lines(process.stdout, deadline, time.monotonic() + FIRST_BYTE_TIMEOUT)
                    if process.wait(timeout=max(0, deadline - time.monotonic())):
                        raise BridgeError("colab exec failed. Check the named session and Colab login.")
                except subprocess.TimeoutExpired:
                    raise BridgeError("Colab request exceeded the 600-second deadline.") from None
                finally:
                    if process.poll() is None:
                        process.kill()

    def restart(self):
        subprocess.run([self.executable, "restart-kernel", "-s", self.session], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180, check=False)

    @staticmethod
    def read_lines(pipe, deadline, first_deadline=None):
        pending = bytearray()
        seen = False
        with selectors.DefaultSelector() as selector:
            selector.register(pipe, selectors.EVENT_READ)
            while True:
                limit = deadline if seen or first_deadline is None else min(deadline, first_deadline)
                remaining = limit - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    if not seen and first_deadline is not None and first_deadline < deadline:
                        raise StuckExecError("colab exec sent no output before the first-byte timeout.")
                    raise BridgeError("Colab request exceeded the 600-second deadline.")
                chunk = os.read(pipe.fileno(), 65536)
                seen = True
                if not chunk:
                    if pending:
                        yield bytes(pending)
                    return
                lines = chunk.split(b"\n")
                pending.extend(lines[0])
                if len(lines) > 1:
                    yield bytes(pending).removesuffix(b"\r")
                    for line in lines[1:-1]:
                        yield line.removesuffix(b"\r")
                    pending = bytearray(lines[-1])


def handler_for(executor, model, api_key):
    lock = threading.Lock()
    bearer = ("Bearer " + api_key).encode("ascii")

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def log_message(self, *args):
            pass

        def send_headers(self, status, media, length=None):
            self.send_response(status)
            self.send_header("Content-Type", media)
            self.send_header("Connection", "close")
            if length is not None:
                self.send_header("Content-Length", str(length))
            self.end_headers()

        def send_json_error(self, status, message):
            body = json.dumps({"error": {"message": message, "type": "bridge_error"}}).encode("utf-8")
            self.send_headers(status, "application/json", len(body))
            self.wfile.write(body)

        def do_GET(self):
            self.forward(MODELS)

        def do_POST(self):
            self.forward(CHAT)

        def forward(self, route):
            port = self.server.server_port
            hosts = self.headers.get_all("Host", [])
            if len(hosts) != 1 or hosts[0] not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                self.send_json_error(403, "Expected a loopback Host header for this bridge.")
                return
            auth = self.headers.get_all("Authorization", [])
            if len(auth) != 1 or not hmac.compare_digest(auth[0].encode("latin-1"), bearer):
                self.send_json_error(401, "Missing or invalid bridge bearer key.")
                return
            if self.path != route:
                self.send_json_error(404, "Unknown OpenAI API route.")
                return

            payload = None
            if route == CHAT:
                lengths = self.headers.get_all("Content-Length", [])
                if (len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0])
                        or self.headers.get("Transfer-Encoding") is not None):
                    self.send_json_error(400, "Expected one Content-Length and a fixed-length body.")
                    return
                digits = lengths[0].lstrip("0") or "0"
                if len(digits) > len(str(MAX_BODY)) or int(digits) > MAX_BODY:
                    self.send_json_error(413, "Request exceeds the 1 MiB body limit.")
                    return
                if self.headers.get_content_type() != "application/json":
                    self.send_json_error(415, "Expected Content-Type: application/json.")
                    return
                length = int(digits)
                try:
                    payload = self.rfile.read(length)
                    if len(payload) != length:
                        raise ValueError
                    request = json.loads(payload)
                except (ValueError, RecursionError, TimeoutError):
                    self.send_json_error(400, "Expected a complete JSON request body.")
                    return
                if not isinstance(request, dict) or request.get("model") != model:
                    self.send_json_error(400, f"Expected model ID {model!r}.")
                    return

            with lock:
                code = model_request_code(route, payload)
                for attempt in range(RETRIES + 1):
                    try:
                        self.relay(code, stuck_raises=attempt < RETRIES)
                        return
                    except StuckExecError:
                        print(f"colab exec stuck before any output; restarting kernel (attempt {attempt + 1})", flush=True)
                        if restart := getattr(executor, "restart", None):
                            restart()

        def relay(self, code, stuck_raises=False):
            status = None
            media = None
            streaming = False
            ended = False
            body = bytearray()
            try:
                lines = iter(executor(code, REMOTE_TIMEOUT))
                try:
                    for line in lines:
                        match = STATUS_LINE.fullmatch(line)
                        if match and status is None:
                            status = int(match[1])
                            media = match[2].decode("ascii")
                            if media == "text/event-stream":
                                streaming = True
                                self.send_headers(status, media)
                        elif line.startswith(b"API-DATA ") and status is not None and not ended:
                            data = base64.b64decode(line.removeprefix(b"API-DATA "), validate=True)
                            if streaming:
                                self.wfile.write(data)
                                self.wfile.flush()
                            else:
                                body.extend(data)
                        elif line == b"API-END" and status is not None and not ended:
                            ended = True
                        elif line.startswith((b"API-STATUS", b"API-DATA", b"API-END")):
                            raise BridgeError("Invalid response framing from the Colab kernel.")
                finally:
                    if close := getattr(lines, "close", None):
                        close()
                if not ended:
                    raise BridgeError("Incomplete Ollama response from Colab. Check the session and Ollama.")
            except (BrokenPipeError, ConnectionResetError):
                return
            except StuckExecError:
                if stuck_raises and status is None:
                    raise
                if not streaming:
                    self.send_json_error(502, "colab exec sent no output; the kernel was restarted without success.")
                return
            except Exception as error:
                if not streaming:
                    if isinstance(error, BridgeError):
                        message = str(error)
                    elif isinstance(error, binascii.Error):
                        message = "Invalid base64 response from the Colab kernel."
                    else:
                        message = "Colab execution failed. Check the named session and Ollama."
                    self.send_json_error(502, message)
                # SSE already has HTTP headers. Close the partial response.
                return
            if not streaming:
                self.send_headers(status, media, len(body))
                self.wfile.write(body)

    return Handler


def read_key_file(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, encoding="ascii") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.getuid():
            raise ValueError("API key file must be a regular file owned by you with mode 0600.")
        key = stream.read(256).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", key):
            raise ValueError("API key file does not contain a bridge key.")
        return key


def load_or_create_key(path):
    try:
        return read_key_file(path)
    except FileNotFoundError:
        # Publish a complete new key without overwriting an existing file.
        with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=path.parent) as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(secrets.token_urlsafe(32) + "\n")
            stream.flush()
            try:
                os.link(stream.name, path)
            except FileExistsError:
                pass
        return read_key_file(path)


def selftest():
    import unittest

    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
    return 0 if unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful() else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", help="Named session in Colab CLI")
    parser.add_argument("--model", help="Exact Ollama model ID")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--api-key-file", type=Path, default=DEFAULT_KEY_FILE)
    parser.add_argument("--selftest", action="store_true", help="Run offline tests with a fake executor")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    if not args.session or not args.model or not 1 <= args.port <= 65535:
        parser.error("--session and --model are required and --port must be between 1 and 65535")
    try:
        key = load_or_create_key(args.api_key_file)
    except (OSError, ValueError):
        parser.exit(1, "Cannot open or create the bridge key. Check the path, ownership and mode 0600.\n")
    try:
        with ThreadingHTTPServer(
            ("127.0.0.1", args.port), handler_for(ColabExecutor(args.session), args.model, key),
        ) as server:
            print(f"Bridge ready at http://127.0.0.1:{args.port}/v1 for {args.model}", flush=True)
            print(f"API key file {args.api_key_file}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        return 0
    except OSError:
        parser.exit(1, f"Cannot bind the bridge to 127.0.0.1:{args.port}.\n")


if __name__ == "__main__":
    raise SystemExit(main())
