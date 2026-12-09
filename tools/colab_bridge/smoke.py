"""Check models, streaming chat and one tool round trip through a local bridge."""

import argparse
from contextlib import closing, contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlsplit

from colab_bridge import DEFAULT_KEY_FILE, REMOTE_TIMEOUT, read_key_file
from host_ollama import CHAT_PROMPT, chat_payload, expect_answer, tool_round_trip


KEY_ENV = "DSH_COLAB_BRIDGE_API_KEY"


class API:
    def __init__(self, base_url, key):
        url = urlsplit(base_url)
        if (url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost"}
                or url.username is not None or url.password is not None
                or url.query or url.fragment or url.path.rstrip("/") != "/v1"):
            raise ValueError("Expected a loopback HTTP base URL ending in /v1.")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
            raise ValueError("Invalid bearer key format.")
        self.host = url.hostname
        self.port = url.port if url.port is not None else 80
        self.headers = {"Authorization": f"Bearer {key}", "Host": f"{self.host}:{self.port}"}

    @contextmanager
    def open(self, path, payload=None):
        headers = self.headers.copy()
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        with closing(HTTPConnection(self.host, self.port, timeout=REMOTE_TIMEOUT + 30)) as connection:
            connection.request("POST" if body is not None else "GET", f"/v1{path}", body, headers)
            with connection.getresponse() as response:
                if response.status != 200:
                    raise ValueError(f"Bridge returned HTTP {response.status} for {path}.")
                yield response

    def chat(self, payload):
        with self.open("/chat/completions", payload) as response:
            return json.load(response)


def check_models(api, model):
    with api.open("/models") as response:
        models = json.load(response)["data"]
    if not any(entry.get("id") == model for entry in models):
        raise ValueError("Configured model is missing from /v1/models.")


def check_stream(api, model):
    tokens = []
    done = False
    event = []
    with api.open("/chat/completions", chat_payload(model, [CHAT_PROMPT], stream=True)) as response:
        if response.headers.get_content_type() != "text/event-stream":
            raise ValueError("Streaming chat did not return text/event-stream.")
        for line in response:
            line = line.rstrip(b"\r\n")
            if line:
                if line.startswith(b"data:"):
                    event.append(line[5:].removeprefix(b" "))
                continue
            if not event:
                continue
            data = b"\n".join(event)
            event.clear()
            if data == b"[DONE]":
                done = True
                break
            for choice in json.loads(data)["choices"]:
                content = choice["delta"].get("content")
                if isinstance(content, str):
                    tokens.append(content)
    if not done:
        raise ValueError("Streaming chat ended before [DONE].")
    expect_answer("".join(tokens), "43")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--api-key-file", type=Path, help=f"Use this file instead of {KEY_ENV} or the default key file")
    args = parser.parse_args()
    try:
        key = (read_key_file(args.api_key_file) if args.api_key_file else
               os.environ.get(KEY_ENV) or read_key_file(DEFAULT_KEY_FILE))
        api = API(args.base_url, key)
    except (OSError, ValueError):
        parser.error("Check the loopback base URL and the owner-only bridge key file or key environment variable.")

    checks = (
        ("models", check_models, api),
        ("streaming_chat", check_stream, api),
        ("tool_round_trip", tool_round_trip, api.chat),
    )
    failed = False
    for name, check, client in checks:
        started = time.monotonic()
        result = {"check": name}
        try:
            check(client, args.model)
            result["status"] = "PASS"
        except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            failed = True
            result["status"] = "FAIL"
            result["error"] = (
                str(error) if type(error) is ValueError else type(error).__name__
            )
        result["seconds"] = round(time.monotonic() - started, 3)
        print(json.dumps(result), flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
