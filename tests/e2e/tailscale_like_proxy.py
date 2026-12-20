"""`tailscale serve` benzeri HTTPS vekil (yalnızca test). Tailscale'in davranışını taklit eder:
TLS'i sonlandırır, Host'u korur, X-Forwarded-For/Proto/Host ve Tailscale-User-Login ekler, isteği
127.0.0.1:HEDEF'e iletir. Kullanım: python -m tests.e2e.tailscale_like_proxy DİNLEME_PORTU HEDEF_PORT SERTİFİKA ANAHTAR [TS_ADI]

TS_ADI verilirse tarayıcı vekile https://127.0.0.1:PORT ile bağlanır; vekil Host/X-Forwarded-Host/Origin'i
TS_ADI olarak iletir (test ortamındaki tarayıcı adla açılan yerel HTTPS bağlantılarını kestiği için).
Origin denetiminin kendisi birim testlerinde (tests/test_remote.py) ayrıca doğrulanır."""
import http.client
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOP = {"connection", "keep-alive", "transfer-encoding", "upgrade", "proxy-connection"}


def make_handler(target_port, as_host=None):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _forward(self):
            length = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(length) if length else None
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            headers["X-Forwarded-For"] = self.client_address[0]
            headers["X-Forwarded-Proto"] = "https"
            headers["X-Forwarded-Host"] = self.headers.get("host", "")
            if as_host:
                headers["Host"] = headers["X-Forwarded-Host"] = as_host
                for k in list(headers):
                    if k.lower() == "origin":
                        headers[k] = f"https://{as_host}"
                    if k.lower() == "host" and k != "Host":
                        del headers[k]
            headers["Tailscale-User-Login"] = "test@example.com"
            conn = http.client.HTTPConnection("127.0.0.1", target_port, timeout=60)
            conn.request(self.command, self.path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            self.send_response(resp.status)
            for k, v in resp.getheaders():
                if k.lower() not in HOP and k.lower() != "content-length":
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            conn.close()

        do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = _forward

        def log_message(self, *args):
            pass

    return Handler


def main():
    listen, target, cert, key = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]
    as_host = f"{sys.argv[5]}:{listen}" if len(sys.argv) > 5 else None
    server = ThreadingHTTPServer(("127.0.0.1", listen), make_handler(target, as_host))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
