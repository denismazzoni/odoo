#!/usr/bin/env python3
"""Wi-Fi Monitor: força do sinal (RSSI) em tempo real + teste de velocidade.

Somente biblioteca padrão do Python (3.8+). Sem dependências.

Uso:
    python3 server.py                      # UI + sinal, em 127.0.0.1:8000
    python3 server.py --host 0.0.0.0       # permite que OUTRO aparelho da rede use este
                                           # servidor como alvo do teste de velocidade

O sinal é lido do sistema operacional da máquina onde o servidor roda, então
rode-o no aparelho que está no Wi-Fi (notebook, por exemplo).
"""

import argparse
import json
import os
import platform
import re
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
CHUNK = os.urandom(64 * 1024)  # dados aleatórios reutilizados (evita compressão)
MAX_MB = 500


# --------------------------------------------------------------------------- sinal
def _run(cmd, timeout=3):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return out.stdout if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _read_linux():
    iface, rssi = None, None
    # /proc/net/wireless: 2 linhas de cabeçalho; coluna 3 = nível do sinal (dBm)
    try:
        for line in Path("/proc/net/wireless").read_text().splitlines()[2:]:
            name, _, rest = line.partition(":")
            parts = rest.split()
            if len(parts) >= 3:
                iface = name.strip()
                rssi = int(float(parts[2].rstrip(".")))
                break
    except (OSError, ValueError):
        pass

    if not iface:
        return {"ok": False, "error": "Nenhuma interface Wi-Fi encontrada (/proc/net/wireless)."}

    info = {"ok": True, "interface": iface, "rssi_dbm": rssi, "source": "linux/iw"}
    link = _run(["iw", "dev", iface, "link"]) or ""
    if "Not connected" in link:
        return {"ok": False, "error": f"{iface} não está conectada."}
    m = re.search(r"signal:\s*(-?\d+)", link)
    if m:
        info["rssi_dbm"] = int(m.group(1))
    m = re.search(r"SSID:\s*(.+)", link)
    info["ssid"] = m.group(1).strip() if m else None
    m = re.search(r"tx bitrate:\s*([\d.]+)", link)
    info["rate_mbps"] = float(m.group(1)) if m else None
    return info


def _read_windows():
    out = _run(["netsh", "wlan", "show", "interfaces"]) or ""
    if not out:
        return {"ok": False, "error": "netsh não retornou dados. Há adaptador Wi-Fi ativo?"}

    def field(pattern):
        m = re.search(pattern, out, re.MULTILINE | re.IGNORECASE)
        return m.group(1).strip() if m else None

    pct = field(r"^\s*(?:Sinal|Signal)\s*:\s*(\d+)\s*%")
    if pct is None:
        return {"ok": False, "error": "Wi-Fi desconectada ou sem dado de sinal."}
    pct = int(pct)
    # Aproximação usada pelo próprio Windows: % -> dBm
    rssi = round(pct / 2 - 100)
    rate = field(r"^\s*(?:Velocidade de recep\w*|Receive rate)[^:]*:\s*([\d.]+)")
    return {
        "ok": True,
        "interface": field(r"^\s*(?:Nome|Name)\s*:\s*(.+)"),
        "ssid": field(r"^\s*SSID\s*:\s*(.+)"),
        "rssi_dbm": rssi,
        "signal_pct": pct,
        "estimated": True,  # dBm derivado de %, não lido direto do chip
        "rate_mbps": float(rate) if rate else None,
        "source": "windows/netsh",
    }


def _read_macos():
    airport = (
        "/System/Library/PrivateFrameworks/Apple80211.framework/"
        "Versions/Current/Resources/airport"
    )
    out = _run([airport, "-I"]) or ""
    m = re.search(r"agrCtlRSSI:\s*(-?\d+)", out)
    if not m:
        return {
            "ok": False,
            "error": (
                "macOS não forneceu o RSSI (o comando 'airport' foi removido em versões "
                "recentes). Alternativa: segure Option e clique no ícone Wi-Fi da barra de menu."
            ),
        }
    ssid = re.search(r"^\s*SSID:\s*(.+)$", out, re.MULTILINE)
    rate = re.search(r"lastTxRate:\s*(\d+)", out)
    return {
        "ok": True,
        "interface": None,
        "ssid": ssid.group(1).strip() if ssid else None,
        "rssi_dbm": int(m.group(1)),
        "rate_mbps": float(rate.group(1)) if rate else None,
        "source": "macos/airport",
    }


def read_signal():
    system = platform.system()
    try:
        if system == "Linux":
            return _read_linux()
        if system == "Windows":
            return _read_windows()
        if system == "Darwin":
            return _read_macos()
    except Exception as exc:  # não derrubar o servidor por causa de leitura
        return {"ok": False, "error": f"Falha ao ler sinal: {exc}"}
    return {"ok": False, "error": f"Sistema não suportado: {system}"}


# --------------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "WifiMonitor/1.0"

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")

    def _send(self, status, body, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self._cors()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status=200):
        self._send(status, json.dumps(obj).encode(), "application/json")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        q = parse_qs(url.query)

        if url.path in ("/", "/index.html"):
            return self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")

        if url.path == "/api/signal":
            return self._json(read_signal())

        if url.path == "/api/ping":
            return self._json({"t": time.time()})

        if url.path == "/api/download":
            try:
                mb = int(q.get("mb", ["25"])[0])
            except ValueError:
                mb = 25
            mb = min(max(mb, 1), MAX_MB)
            total = mb * 1024 * 1024
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(total))
            self._cors()
            self.end_headers()
            remaining = total
            try:
                while remaining > 0:
                    n = min(len(CHUNK), remaining)
                    self.wfile.write(CHUNK[:n])
                    remaining -= n
            except (BrokenPipeError, ConnectionResetError):
                pass  # cliente cancelou o teste
            return

        self._json({"error": "not found"}, 404)

    def do_POST(self):
        if urlparse(self.path).path != "/api/upload":
            return self._json({"error": "not found"}, 404)

        length = int(self.headers.get("Content-Length", 0) or 0)
        if length > MAX_MB * 1024 * 1024:
            return self._json({"error": "payload too large"}, 413)

        received = 0
        try:
            while received < length:
                data = self.rfile.read(min(65536, length - received))
                if not data:
                    break
                received += len(data)  # descarta; só medimos o tempo
        except (ConnectionResetError, BrokenPipeError):
            return
        self._json({"received": received})

    def log_message(self, fmt, *args):  # silencia log a cada requisição
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1", help="use 0.0.0.0 para acesso pela rede local")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    args = parser.parse_args()

    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Wi-Fi Monitor em http://{args.host}:{args.port}  (Ctrl+C para sair)")
    if args.host in ("0.0.0.0", "::"):
        print("ATENÇÃO: sem autenticação. Use só em rede local confiável.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
