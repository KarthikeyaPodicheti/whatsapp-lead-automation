#!/usr/bin/env python3
"""
WhatsApp Webhook Receiver — Listens for lead messages from the bridge
and runs the Hormozi AI Closer with the event data passed directly.
"""
import json, os, sys, fcntl
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path

HOST = "127.0.0.1"
PORT = 3001
BASE_DIR = Path(__file__).resolve().parent.parent
HOOK_SCRIPT = BASE_DIR / "src" / "hormozi_ai_closer.py"
PENDING_FILE = Path("/tmp/hormozi_pending.jsonl")


class WebhookHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length) if content_length > 0 else self.rfile.read()
        if not body:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"status":"empty"}')
            return
        event = json.loads(body.decode("utf-8"))

        msg_id = event.get("messageId", "?")
        chat_id = event.get("chatId", "")
        sender = event.get("senderName", "?")
        body_text = event.get("body", "") or event.get("conversation", "") or ""

        print(f"[webhook] Lead message from {sender} ({chat_id}): {body_text[:60]}...")

        # Save event to pending file (thread-safe append)
        try:
            PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(PENDING_FILE, "a") as f:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX)
                f.write(json.dumps(event) + "\n")
                f.flush()
        except Exception as e:
            print(f"[webhook] Failed to save pending event: {e}")

        # Run Hormozi closer script (non-blocking fork)
        pid = os.fork()
        if pid == 0:
            # Child process — runs the closer
            os.execvp(sys.executable, [sys.executable, str(HOOK_SCRIPT)])
            os._exit(0)
        # Parent responds immediately

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"status": "queued", "messageId": msg_id}).encode("utf-8"))

    def log_message(self, format, *args):
        pass  # Suppress default HTTP log noise


def main():
    server = HTTPServer((HOST, PORT), WebhookHandler)
    # Clear pending file at startup
    if PENDING_FILE.exists():
        PENDING_FILE.write_text("")
    print(f"[webhook] Listening on http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[webhook] Shutting down")
        server.server_close()


if __name__ == "__main__":
    main()
