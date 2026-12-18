"""Local stand-ins for Gmail and the SMS gateway, so delivery code is tested for real over sockets."""
import base64
import json
import socketserver
import threading
import urllib.parse
from email import message_from_string
from http.server import BaseHTTPRequestHandler, HTTPServer


class _SmtpHandler(socketserver.StreamRequestHandler):
    def reply(self, text):
        self.wfile.write(text.encode() + b"\r\n")

    def handle(self):
        sink = self.server.sink
        self.reply("220 sink ESMTP")
        mail_from, rcpts = None, []
        while True:
            line = self.rfile.readline().decode(errors="replace").rstrip("\r\n")
            if not line:
                return
            verb = line.split(" ", 1)[0].upper()
            if verb in ("EHLO", "HELO"):
                self.wfile.write(b"250-sink\r\n250-AUTH PLAIN\r\n250 8BITMIME\r\n")
            elif verb == "AUTH":
                _, _, payload = line.split(" ", 2)
                _, user, password = base64.b64decode(payload).decode().split("\0")
                ok = not sink.reject_login and (user, password) == sink.credentials
                sink.logins.append(user)
                self.reply("235 ok" if ok else "535 5.7.8 Username and Password not accepted")
            elif verb == "MAIL":
                mail_from, rcpts = line.split(":", 1)[1].strip(" <>"), []
                self.reply("250 ok")
            elif verb == "RCPT":
                rcpts.append(line.split(":", 1)[1].strip(" <>"))
                self.reply("250 ok")
            elif verb == "DATA":
                self.reply("354 go")
                chunks = []
                while True:
                    data_line = self.rfile.readline().decode(errors="replace")
                    if data_line == ".\r\n":
                        break
                    chunks.append(data_line[1:] if data_line.startswith("..") else data_line)
                sink.messages.append({"from": mail_from, "to": rcpts, "message": message_from_string("".join(chunks))})
                self.reply("250 queued")
            elif verb == "QUIT":
                self.reply("221 bye")
                return
            else:
                self.reply("250 ok")


class SmtpSink:
    """A tiny SMTP server that records every message. Accepts one username and password."""

    def __init__(self, credentials=("sender@example.test", "app-password")):
        self.credentials, self.reject_login = credentials, False
        self.messages, self.logins = [], []
        socketserver.ThreadingTCPServer.allow_reuse_address = True
        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _SmtpHandler)
        self.server.sink = self
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def to(self, address):
        return [m for m in self.messages if address in m["to"]]


class SmsGateway:
    """A fake Twilio endpoint that records the form it receives."""

    def __init__(self, sid="ACtest", token="secret"):
        self.sid, self.token, self.requests, self.fail = sid, token, [], None
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                form = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(length).decode()).items()}
                auth = base64.b64decode(self.headers.get("Authorization", "Basic ")[6:] or b"").decode()
                gateway.requests.append({"path": self.path, "form": form, "auth": auth})
                if auth != f"{gateway.sid}:{gateway.token}":
                    status, payload = 401, {"message": "Authenticate", "code": 20003}
                elif gateway.fail:
                    status, payload = 400, {"message": gateway.fail, "code": 21211}
                else:
                    status, payload = 201, {"sid": "SM123", "status": "queued"}
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
