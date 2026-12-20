"""使用随机端口上的模拟控制台，验证旧版 Windows 的兼容路径。"""
import json
import os
import sys
import tempfile
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"resources"))
from host.install import request_pc_restart

sent = []


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/plugins":
            data = dict(plugins=[dict(manifest=dict(id="better_items", signed=True),
                                      config=dict(sha256="test", mode="takeover"), active=True)])
        elif self.path == "/api/status?light=1":
            data = dict(version=self.server.core_version, accounts=[])
        else:
            self.send_error(404)
            return
        self.answer(data)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        sent.append(self.path)
        self.answer(dict(restarting=True))

    def answer(self, data):
        b = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


if __name__ == "__main__":
    with HTTPServer(("127.0.0.1",0),Handler) as server, tempfile.TemporaryDirectory() as tmp:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        root = Path(tmp)
        (root/"config").mkdir()
        (root/"logs").mkdir()
        (root/"app").mkdir()
        (root/"logs/app.pid").write_text(str(os.getppid()))
        (root/"config/plugin.json").write_text(json.dumps(dict(webui_port=server.server_port)))
        for version in ("6.1.0", "6.1.1", "6.1.2"):
            sent.clear()
            (root/"app/main.py").write_text(f'VERSION = "{version}"')
            server.core_version = "6.1.3"
            assert not request_pc_restart(root,"test") and not sent
            server.core_version = version
            assert not request_pc_restart(root,"other") and not sent
            assert request_pc_restart(root,"test") and sent == ["/api/system/restart"], sent
        server.shutdown()
    print("OK legacy restart only on signed active package match")
