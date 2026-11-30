#!/usr/bin/env python3
import http.server
import json
import os
import sys

PORT = 5174

class AutonomousHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Cache-Control", "no-cache")
            http.server.SimpleHTTPRequestHandler.end_headers(self)
            self.wfile.write(json.dumps({
                "status": "healthy",
                "app": "HINA AI Chat Experience",
                "port": PORT,
                "verified": True
            }).encode("utf-8"))
            return
        return super().do_GET()

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

def run():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    server_address = ("127.0.0.1", PORT)
    httpd = http.server.ThreadingHTTPServer(server_address, AutonomousHandler)
    httpd.daemon_threads = True
    print(f"HINA Autonomous Server active on http://127.0.0.1:{PORT}")
    sys.stdout.flush()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    run()
