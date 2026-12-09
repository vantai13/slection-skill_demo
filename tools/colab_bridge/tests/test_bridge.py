import base64
from contextlib import redirect_stdout
from http.client import HTTPResponse
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import colab_bridge as bridge


MODEL = "test-model"
KEY = "a" * 43
PORT = bridge.DEFAULT_PORT
AUTH = {"Authorization": f"Bearer {KEY}"}
CHAT_BODY = b'{"model":"test-model","messages":[]}'
SSE_PARTS = (
    b'data: {"choices":[{"delta":{"content":"43"}}]}\n',
    b"\n",
    b"data: [DONE]\n",
    b"\n",
)


def data_line(body):
    return b"API-DATA " + base64.b64encode(body)


class FakeExecutor:
    def __init__(self, *lines):
        self.lines = lines
        self.calls = []

    def __call__(self, code, timeout):
        self.calls.append((code, timeout))
        return iter(self.lines)


class BridgeHTTPTests(unittest.TestCase):
    def open_response(self, executor, method, path, body=None, headers=None):
        # Pass raw HTTP to the handler in memory and read its response from a pipe.
        fields = {"Host": f"127.0.0.1:{PORT}", **(headers or {})}
        if body is not None:
            fields["Content-Length"] = str(len(body))
        raw = f"{method} {path} HTTP/1.1\r\n"
        raw += "".join(f"{name}: {value}\r\n" for name, value in fields.items()) + "\r\n"
        request = io.BytesIO(raw.encode("ascii") + (body or b""))
        read_fd, write_fd = os.pipe()
        reader = os.fdopen(read_fd, "rb")
        writer = os.fdopen(write_fd, "wb", buffering=0)
        handler = bridge.handler_for(executor, MODEL, KEY)

        def serve():
            with writer:
                transport = SimpleNamespace(
                    makefile=lambda *args: request, sendall=writer.write, settimeout=lambda timeout: None,
                )
                handler(transport, ("local", PORT), SimpleNamespace(server_port=PORT))

        worker = threading.Thread(target=serve, daemon=True)
        self.addCleanup(worker.join, 5)
        self.addCleanup(reader.close)
        worker.start()
        response = HTTPResponse(SimpleNamespace(makefile=lambda *args: reader), method=method)
        response.begin()
        return response

    def request(self, executor, method, path, body=None, headers=None):
        with self.open_response(executor, method, path, body, headers) as response:
            return response.status, response.headers.get_content_type(), response.read()

    def test_models_response(self):
        body = b'{"data":[{"id":"test-model"}]}'
        executor = FakeExecutor(b"API-STATUS 200 application/json", data_line(body), b"API-END")
        self.assertEqual(self.request(executor, "GET", bridge.MODELS, headers=AUTH), (200, "application/json", body))
        code, timeout = executor.calls[0]
        self.assertIn("connection.request('GET', '/v1/models'", code)
        self.assertEqual(timeout, 600)

    def test_non_streaming_json_preserves_bytes(self):
        payload = b'{"model":"test-model","messages":[{"role":"user","content":"Hello"}]}'
        body = b'{"choices":[{"message":{"content":"43"}}]}'
        executor = FakeExecutor(
            b"API-STATUS 200 application/json", data_line(body[:12]), data_line(body[12:]), b"API-END",
        )
        self.assertEqual(
            self.request(executor, "POST", bridge.CHAT, payload, {**AUTH, "Content-Type": "application/json"}),
            (200, "application/json", body),
        )
        self.assertIn(base64.b64encode(payload).decode(), executor.calls[0][0])

    def test_sse_delivers_first_event_before_executor_finishes(self):
        release = threading.Event()

        def execute(code, timeout):
            yield b"API-STATUS 200 text/event-stream"
            yield data_line(SSE_PARTS[0])
            yield data_line(SSE_PARTS[1])
            if not release.wait(timeout=5):
                raise RuntimeError("Client did not read the first event")
            yield data_line(SSE_PARTS[2])
            yield data_line(SSE_PARTS[3])
            yield b"API-END"

        headers = {**AUTH, "Content-Type": "application/json"}
        try:
            with self.open_response(execute, "POST", bridge.CHAT, CHAT_BODY, headers) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers.get_content_type(), "text/event-stream")
                self.assertEqual(response.readline(), SSE_PARTS[0])
                self.assertEqual(response.readline(), SSE_PARTS[1])
                release.set()
                self.assertEqual(response.read(), b"".join(SSE_PARTS[2:]))
        finally:
            release.set()

    def test_auth_rejection(self):
        for headers in ({}, {"Authorization": "Bearer wrong"}):
            with self.subTest(headers=headers):
                executor = FakeExecutor()
                status, _, _ = self.request(executor, "GET", bridge.MODELS, headers=headers)
                self.assertEqual(status, 401)
                self.assertEqual(executor.calls, [])

    def test_wrong_host(self):
        executor = FakeExecutor()
        status, _, _ = self.request(executor, "GET", bridge.MODELS, headers={**AUTH, "Host": "example.invalid"})
        self.assertEqual(status, 403)
        self.assertEqual(executor.calls, [])

    def test_wrong_model(self):
        executor = FakeExecutor()
        headers = {**AUTH, "Content-Type": "application/json"}
        status, _, _ = self.request(executor, "POST", bridge.CHAT, b'{"model":"other"}', headers)
        self.assertEqual(status, 400)
        self.assertEqual(executor.calls, [])

    def test_oversize_rejected_before_reading_body(self):
        executor = FakeExecutor()
        headers = {**AUTH, "Content-Type": "application/json", "Content-Length": str(bridge.MAX_BODY + 1)}
        status, _, _ = self.request(executor, "POST", bridge.CHAT, headers=headers)
        self.assertEqual(status, 413)
        self.assertEqual(executor.calls, [])

    def test_executor_failure_is_502_even_after_json_frames(self):
        def execute(code, timeout):
            yield b"API-STATUS 200 application/json"
            yield data_line(b"{}")
            yield b"API-END"
            raise RuntimeError("private process diagnostics")

        status, media, body = self.request(execute, "GET", bridge.MODELS, headers=AUTH)
        self.assertEqual((status, media), (502, "application/json"))
        self.assertIn("Colab execution failed", json.loads(body)["error"]["message"])
        self.assertNotIn(b"private process diagnostics", body)

    def test_missing_end_is_502(self):
        executor = FakeExecutor(b"API-STATUS 200 application/json", data_line(b"{}"))
        status, _, body = self.request(executor, "GET", bridge.MODELS, headers=AUTH)
        self.assertEqual(status, 502)
        self.assertIn("Incomplete Ollama response", json.loads(body)["error"]["message"])

    def test_upstream_http_error_is_relayed(self):
        body = b'{"error":"upstream refused the request"}'
        executor = FakeExecutor(b"API-STATUS 503 application/json", data_line(body), b"API-END")
        self.assertEqual(self.request(executor, "GET", bridge.MODELS, headers=AUTH), (503, "application/json", body))


class BridgeOfflineTests(unittest.TestCase):
    def test_generated_code_preserves_arbitrary_request_and_response_bytes(self):
        payload = bytes(range(256)) + b"'\x00\xff\r\n\\"
        received = io.BytesIO(payload[::-1])
        received.headers = SimpleNamespace(get_content_type=lambda: "application/octet-stream")
        received.status = 200
        out = io.StringIO()
        with patch("http.client.HTTPConnection") as connection, redirect_stdout(out):
            connection.return_value.getresponse.return_value = received
            exec(bridge.model_request_code(bridge.CHAT, payload), {})
        connection.assert_called_once_with("127.0.0.1", 11434, timeout=600)
        connection.return_value.request.assert_called_once_with(
            "POST", bridge.CHAT, body=payload, headers={"Content-Type": "application/json"},
        )
        start, *data, end = out.getvalue().splitlines()
        self.assertEqual(start, "API-STATUS 200 application/octet-stream")
        self.assertEqual(end, "API-END")
        self.assertEqual(b"".join(base64.b64decode(line[9:]) for line in data), payload[::-1])

    def test_executor_reads_fragmented_lines_from_subprocess_stdout(self):
        fake_process = (
            "import os, time\n"
            "os.write(1, b'API-STA')\n"
            "time.sleep(0.03)\n"
            "os.write(1, b'TUS 200 application/json\\r\\nAPI-DATA e30=\\nAPI-END')\n"
        )
        popen = subprocess.Popen
        executor = bridge.ColabExecutor("fake-session")

        def start(command, **options):
            self.assertEqual(command[1:5], ["exec", "-s", "fake-session", "-f"])
            script = Path(command[5])
            self.assertEqual(script.parent, bridge.ROOT)
            self.assertEqual(script.read_text(), "# sample code")
            self.assertEqual(stat.S_IMODE(script.stat().st_mode), 0o600)
            self.assertEqual(command[6:], ["--timeout", "600"])
            return popen([sys.executable, "-B", "-c", fake_process], **options)

        with patch.object(bridge.subprocess, "Popen", side_effect=start):
            self.assertEqual(
                list(executor("# sample code", 600)),
                [b"API-STATUS 200 application/json", b"API-DATA e30=", b"API-END"],
            )

    def test_executor_deadline_kills_silent_subprocess(self):
        popen = subprocess.Popen
        executor = bridge.ColabExecutor("fake-session")
        with popen([sys.executable, "-B", "-c", "import time; time.sleep(60)"],
                   stdout=subprocess.PIPE) as child:
            with patch.object(bridge.subprocess, "Popen", return_value=child):
                with self.assertRaisesRegex(bridge.BridgeError, "deadline"):
                    list(executor("# sample code", 0.05))
            self.assertIsNotNone(child.poll())

    def test_key_file_mode_and_reuse(self):
        with tempfile.TemporaryDirectory(dir=bridge.ROOT) as folder:
            path = Path(folder) / "bridge.key"
            key = bridge.load_or_create_key(path)
            self.assertEqual(len(key), 43)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertTrue(bridge.load_or_create_key(path) == key)
            os.chmod(path, 0o644)
            with self.assertRaisesRegex(ValueError, "mode 0600"):
                bridge.read_key_file(path)
