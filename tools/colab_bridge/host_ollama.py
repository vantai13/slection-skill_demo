"""Prepare the private Ollama API inside an existing Colab GPU runtime."""

from contextlib import closing, contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time


DEFAULT_MODEL = "qwen3:30b-a3b-instruct-2507-q4_K_M"
WORK = Path("/content/dsh-ollama")
MODELS = Path("/content/ollama-models")
HOST = "127.0.0.1"
PORT = 11434
CHAT_PROMPT = {"role": "user", "content": "What is 17 + 26? Reply with only the number."}


def chat_payload(model, messages, *, stream=False, max_tokens=32, **options):
    return {
        "model": model,
        "messages": messages,
        "stream": stream,
        "temperature": 0,
        "max_tokens": max_tokens,
        **options,
    }


def expect_answer(content, expected):
    if not isinstance(content, str) or content.strip().removesuffix(".") != expected:
        raise ValueError(f"Model did not return the expected answer {expected}.")


def tool_round_trip(chat, model):
    tool_name = "lookup_badge"
    tool = {
        "type": "function",
        "function": {
            "name": tool_name,
            "description": "Look up the current badge code for a named user.",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    }
    messages = [{
        "role": "user",
        "content": "Use lookup_badge with name 'demo'. Reply with only the exact badge code returned by the tool.",
    }]
    assistant = chat(chat_payload(model, messages, tools=[tool], max_tokens=256))["choices"][0]["message"]
    calls = assistant.get("tool_calls") or []
    if len(calls) != 1:
        raise ValueError("Expected exactly one lookup_badge tool call.")
    call = calls[0]
    call_id = call.get("id")
    function = call.get("function", {})
    try:
        arguments = json.loads(function.get("arguments", ""))
    except (ValueError, TypeError):
        raise ValueError("Tool arguments were not valid JSON.") from None
    if (not isinstance(call_id, str) or not call_id or call.get("type") != "function"
            or function.get("name") != tool_name or arguments != {"name": "demo"}):
        raise ValueError("Model returned an unexpected tool call.")

    badge = "cedar-729"
    messages = [
        *messages,
        {"role": "assistant", "content": assistant.get("content"), "tool_calls": calls},
        {"role": "tool", "tool_call_id": call_id, "content": badge},
    ]
    answer = chat(chat_payload(model, messages, tools=[tool]))["choices"][0]["message"]
    if answer.get("tool_calls"):
        raise ValueError("Model requested another tool call after receiving the result.")
    expect_answer(answer.get("content"), badge)


@contextmanager
def phase(label):
    started = time.monotonic()
    finished = threading.Event()

    def heartbeat():
        while not finished.wait(15):
            print(f"{label} running {time.monotonic() - started:.0f}s", flush=True)

    print(f"{label} started", flush=True)
    reporter = threading.Thread(target=heartbeat, daemon=True)
    reporter.start()
    try:
        yield
    finally:
        finished.set()
        reporter.join()
    print(f"{label} OK {time.monotonic() - started:.1f}s", flush=True)


def ready():
    try:
        with closing(HTTPConnection(HOST, PORT, timeout=1)) as connection:
            connection.request("GET", "/api/version")
            with connection.getresponse() as response:
                return response.status == 200
    except (OSError, HTTPException):
        return False


def install_ollama():
    if shutil.which("ollama"):
        return
    installer = WORK / "install-ollama.sh"
    with phase("Install Ollama"), (WORK / "install.log").open("ab") as log:
        if not shutil.which("zstd"):
            subprocess.run(["apt-get", "-qq", "update"], stdout=log, stderr=subprocess.STDOUT, check=True)
            subprocess.run(
                ["apt-get", "-y", "-qq", "install", "zstd"], stdout=log, stderr=subprocess.STDOUT, check=True,
            )
        subprocess.run(
            ["curl", "-fsSL", "https://ollama.com/install.sh", "-o", str(installer)],
            stdout=log, stderr=subprocess.STDOUT, check=True,
        )
        subprocess.run(["sh", str(installer)], stdout=log, stderr=subprocess.STDOUT, check=True)


def ensure_server(env):
    if ready():
        print("Ollama already running on loopback", flush=True)
        return
    with phase("Start Ollama"):
        with (WORK / "ollama.log").open("ab") as log:
            server = subprocess.Popen(
                ["ollama", "serve"], env=env, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if server.poll() is not None:
                raise RuntimeError(f"Ollama exited with status {server.returncode}. See {WORK / 'ollama.log'}.")
            if ready():
                return
            time.sleep(1)
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
        raise TimeoutError(f"Ollama did not start in 45s. See {WORK / 'ollama.log'}.")


def ollama_chat(payload):
    body = json.dumps(payload).encode("utf-8")
    with closing(HTTPConnection(HOST, PORT, timeout=600)) as connection:
        connection.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"Ollama chat returned HTTP {response.status}. See {WORK / 'ollama.log'}.")
            return json.load(response)


def main():
    started = time.monotonic()
    model = os.environ.get("MODEL", DEFAULT_MODEL)
    ctx = int(os.environ.get("CTX", "32768"))
    if ctx < 1 or not model or model.startswith("-"):
        raise ValueError("Expected a positive CTX and an Ollama model ID.")

    with phase("Check GPU"):
        gpu = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
            text=True, timeout=30,
        ).strip()
        print(f"GPU {gpu}", flush=True)
    WORK.mkdir(parents=True, exist_ok=True)
    MODELS.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ, OLLAMA_HOST=f"{HOST}:{PORT}", OLLAMA_MODELS=str(MODELS),
        OLLAMA_CONTEXT_LENGTH=str(ctx), OLLAMA_NUM_PARALLEL="1",
        OLLAMA_KEEP_ALIVE="60m", OLLAMA_NO_CLOUD="1",
    )
    install_ollama()
    ensure_server(env)

    pull_log = WORK / "pull.log"
    with phase("Pull model"), pull_log.open("ab") as log:
        result = subprocess.run(["ollama", "pull", model], env=env, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            raise RuntimeError(f"Ollama pull exited with status {result.returncode}. See {pull_log}.")

    with phase("Warm-up chat"):
        answer = ollama_chat(chat_payload(model, [CHAT_PROMPT]))["choices"][0]["message"]["content"]
        expect_answer(answer, "43")
    with phase("Warm-up tool round trip"):
        tool_round_trip(ollama_chat, model)
    print(f"READY {model} {time.monotonic() - started:.1f}s", flush=True)


if __name__ == "__main__":
    main()
