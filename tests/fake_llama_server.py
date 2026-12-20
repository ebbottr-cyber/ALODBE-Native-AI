#!/usr/bin/env python3
"""llama-server yerine geçen küçük HTTP sunucusu (yalnızca motor yaşam döngüsü testleri için).
Gerçek çıkarım yapmaz; testte bunun sahte olduğu açıkça belirtilir."""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer

if "--help" in sys.argv:
    print("-m -c -t --host --port -np --load-mode --no-webui --reasoning --jinja")
    sys.exit(0)
args = dict(zip(sys.argv[1::2], sys.argv[2::2]))
LOG = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, payload):
        data = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.send(200 if self.path == "/health" else 404, {"status": "ok", "argv": sys.argv[1:]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = "<think>gizli düşünce</think>Merhaba! " + json.dumps(
            {"thinking": body.get("chat_template_kwargs"), "argv": sys.argv[1:]})
        self.send(200, {"choices": [{"message": {"content": text}, "finish_reason": "stop"}],
                        "usage": {"completion_tokens": 4}})


HTTPServer(("127.0.0.1", int(args["--port"])), Handler).serve_forever()
