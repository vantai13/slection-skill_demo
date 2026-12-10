"""Run the loopback Ollama bridge over one reusable Colab kernel connection."""

import argparse
from http.server import ThreadingHTTPServer
from pathlib import Path
from queue import Queue
import sys
from threading import Thread

from colab_cli.common import state
from colab_cli.runtime import ColabRuntime

BRIDGE_DIR = Path('/home/vantai/inseclab/colab/dsh_bridge')
sys.path.insert(0, str(BRIDGE_DIR))

from colab_bridge import BridgeError, handler_for, read_key_file
from host_ollama import DEFAULT_MODEL


class KernelExecutor:
    def __init__(self, session_name):
        self.session_name = session_name
        self.runtime = None

    def close(self):
        if self.runtime is not None:
            self.runtime.stop()
            self.runtime = None

    def get_runtime(self):
        session = state.get_session(self.session_name, ignore_missing_session=True)
        if session is None or not session.kernel_id:
            raise BridgeError('Colab session or kernel is unavailable.')
        if self.runtime is not None and (
            self.runtime.token != session.token or self.runtime.kernel_id != session.kernel_id
        ):
            self.close()
        if self.runtime is None:
            self.runtime = ColabRuntime(session.url, session.token, kernel_id=session.kernel_id)
        return self.runtime

    def __call__(self, code, timeout):
        messages = Queue()

        def on_output(output):
            if output.get('output_type') == 'stream' and output.get('name') == 'stdout':
                messages.put(output['text'].encode('utf-8'))

        def run():
            try:
                outputs = self.get_runtime().execute_code(code, output_hook=on_output, timeout=timeout)
                if any(out.get('output_type') == 'error' for out in outputs):
                    raise BridgeError('Ollama request failed in the Colab kernel.')
                messages.put(None)
            except (Exception, SystemExit) as error:
                print(f'Colab request failed ({type(error).__name__})', flush=True)
                self.close()
                messages.put(BridgeError('Could not complete the request in the Colab runtime.'))

        worker = Thread(target=run, daemon=True)
        worker.start()
        pending = b''
        try:
            while (message := messages.get()) is not None:
                if isinstance(message, BridgeError):
                    raise message
                *lines, pending = (pending + message).split(b'\n')
                yield from lines
            if pending:
                yield pending
        finally:
            worker.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=11436)
    args = parser.parse_args()
    executor = KernelExecutor('dshm')
    key = read_key_file(BRIDGE_DIR / '.colab_bridge.key')
    try:
        with ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(executor, DEFAULT_MODEL, key)) as server:
            print(f'Bridge ready at http://127.0.0.1:{args.port}/v1', flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        executor.close()


if __name__ == '__main__':
    main()
