from contextlib import redirect_stdout
from email.message import Message
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import colab_bridge as bridge
import host_ollama as host
import smoke


def choice(content=None, **fields):
    return {"choices": [{"message": {"role": "assistant", "content": content, **fields}}]}


def tool_call():
    return choice(tool_calls=[{
        "id": "call_test",
        "type": "function",
        "function": {"name": "lookup_badge", "arguments": '{"name":"demo"}'},
    }])


class FakeResponse(io.BytesIO):
    def __init__(self, body, media="application/json", status=200):
        super().__init__(body if isinstance(body, bytes) else json.dumps(body).encode())
        self.headers = Message()
        self.headers["Content-Type"] = media
        self.status = status


class WorkflowTests(unittest.TestCase):
    def test_smoke_reports_models_streaming_and_tool_round_trip(self):
        model = host.DEFAULT_MODEL
        sse = (
            b'data: {"choices":[{"delta":{"content":"4"}}]}\r\n\r\n'
            b'data: {"choices":[{"delta":{"content":"3"}}]}\n\n'
            b'data: [DONE]\n\n'
        )
        responses = [
            FakeResponse({"data": [{"id": model}]}),
            FakeResponse(sse, "text/event-stream; charset=utf-8"),
            FakeResponse(tool_call()),
            FakeResponse(choice("cedar-729")),
        ]
        out = io.StringIO()
        args = ["smoke.py", "--base-url", "http://127.0.0.1:11436/v1", "--model", model]
        with (
            patch.object(sys, "argv", args),
            patch.dict(smoke.os.environ, {smoke.KEY_ENV: "fake_key"}),
            patch.object(smoke, "HTTPConnection") as connect,
            redirect_stdout(out),
        ):
            conn = connect.return_value
            conn.getresponse.side_effect = responses
            self.assertEqual(smoke.main(), 0)
        results = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([result["check"] for result in results], ["models", "streaming_chat", "tool_round_trip"])
        for result in results:
            self.assertEqual(result["status"], "PASS")
            self.assertGreaterEqual(result["seconds"], 0)
        requests = conn.request.call_args_list
        self.assertEqual([entry.args[:2] for entry in requests], [
            ("GET", "/v1/models"),
            ("POST", "/v1/chat/completions"),
            ("POST", "/v1/chat/completions"),
            ("POST", "/v1/chat/completions"),
        ])
        self.assertTrue(json.loads(requests[1].args[2])["stream"])
        self.assertEqual(json.loads(requests[2].args[2])["tools"][0]["function"]["name"], "lookup_badge")
        self.assertEqual(json.loads(requests[3].args[2])["messages"][-1], {
            "role": "tool", "tool_call_id": "call_test", "content": "cedar-729",
        })
        self.assertNotIn("fake_key", out.getvalue())

    def test_smoke_fails_on_truncated_stream_from_bridge(self):
        api = smoke.API("http://127.0.0.1:11436/v1", "fake_key")
        with patch.object(smoke, "HTTPConnection") as connect:
            connect.return_value.getresponse.return_value = FakeResponse(
                b'data: {"choices":[{"delta":{"content":"43"}}]}\n\n', "text/event-stream",
            )
            with self.assertRaisesRegex(ValueError, r"before \[DONE\]"):
                smoke.check_stream(api, host.DEFAULT_MODEL)

    def test_host_reuses_running_server_and_runs_warmups_twice(self):
        with tempfile.TemporaryDirectory(dir=bridge.ROOT) as folder:
            work = Path(folder) / "work"
            models = Path(folder) / "models"
            out = io.StringIO()
            with (
                patch.object(host, "WORK", work),
                patch.object(host, "MODELS", models),
                patch.dict(host.os.environ, {"MODEL": "custom-model", "CTX": "16384"}),
                patch.object(host, "ready", side_effect=[False, True, True]),
                patch.object(host.shutil, "which", return_value="/usr/bin/ollama"),
                patch.object(host.subprocess, "check_output", return_value="NVIDIA L4, 23034 MiB\n"),
                patch.object(host.subprocess, "Popen") as launch,
                patch.object(host.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run,
                patch.object(host, "ollama_chat", side_effect=[choice("43"), tool_call(), choice("cedar-729")] * 2),
                redirect_stdout(out),
            ):
                launch.return_value.poll.return_value = None
                host.main()
                host.main()
            launch.assert_called_once()
            env = launch.call_args.kwargs["env"]
            self.assertEqual(
                {key: env[key] for key in (
                    "OLLAMA_HOST", "OLLAMA_MODELS", "OLLAMA_CONTEXT_LENGTH", "OLLAMA_NUM_PARALLEL", "OLLAMA_KEEP_ALIVE",
                )},
                {
                    "OLLAMA_HOST": "127.0.0.1:11434", "OLLAMA_MODELS": str(models),
                    "OLLAMA_CONTEXT_LENGTH": "16384", "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_KEEP_ALIVE": "60m",
                },
            )
            self.assertEqual([entry.args[0] for entry in run.call_args_list], [["ollama", "pull", "custom-model"]] * 2)
            self.assertTrue((work / "pull.log").is_file())
            self.assertTrue((work / "ollama.log").is_file())
            self.assertEqual(out.getvalue().count("READY custom-model "), 2)
