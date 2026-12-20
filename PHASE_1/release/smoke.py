"""Exercise the CLI, task worker, DuckDB, answer reference and CSV export offline."""

import json
import os
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread


class Mock(BaseHTTPRequestHandler):
    count = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path == "/v1/chat/completions"
        assert body["model"] == "qwen3.5-35b-a3b" and body["temperature"] == 0
        actions = [
            {
                "action": "query_data",
                "action_input": {"sql": "SELECT SUM(CAST(qty AS INTEGER)) AS total FROM inventory"},
            },
            {"action": "answer", "action_input": {"source_step": 1}},
        ]
        action = actions[Mock.count]
        Mock.count += 1
        message = {"role": "assistant", "content": json.dumps(action)}
        result = {
            "id": "local",
            "object": "chat.completion",
            "created": 0,
            "model": body["model"],
            "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        }
        data = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    project = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory() as tmp, HTTPServer(("127.0.0.1", 0), Mock) as server:
        root = Path(tmp)
        folder = root / "input/task_1"
        (folder / "context").mkdir(parents=True)
        (folder / "task.json").write_text(
            json.dumps(
                {
                    "task_id": "task_1",
                    "difficulty": "easy",
                    "question": "What is the total quantity in inventory?",
                }
            )
        )
        (folder / "context/inventory.csv").write_text("qty\n4\n9\n")
        cfg = {
            "dataset": {"root_path": str(root / "input")},
            "agent": {
                "model": "qwen3.5-35b-a3b",
                "temperature": 0,
                "api_key": "mock",
                "api_base": f"http://127.0.0.1:{server.server_port}/v1",
            },
            "run": {"output_dir": str(root / "out"), "max_workers": 1, "task_timeout_seconds": 45},
        }
        config = root / "test.yaml"
        config.write_text(json.dumps(cfg))
        Thread(target=server.serve_forever, daemon=True).start()
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-X",
                "utf8",
                str(project / "dabench.py"),
                "run-task",
                "task_1",
                "--config",
                str(config),
            ],
            env={**os.environ, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"},
            cwd=tmp,
            check=True,
            timeout=65,
        )
        server.shutdown()
        (csv,) = (root / "out").glob("*/task_1/prediction.csv")
        if Mock.count != 2 or csv.read_text().splitlines() != ["total", "13"]:
            raise RuntimeError("Unexpected prediction")
        print("PASS: local mock, 2 requests, total = 13")


if __name__ == "__main__":
    main()
