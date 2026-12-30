#!/usr/bin/env python3
"""Gerador de APK em janela própria; entrega os APKs ao celular pela rede Wi-Fi (QR Code)."""
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGINA = Path(__file__).resolve().parent / "index.html"
PORTA_TELA, PORTA_CELULAR = 8000, 8001
apks = {}  # endereço secreto -> (nome, conteúdo); some ao fechar o programa


def ip_na_rede():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))  # não envia nada; só descobre a placa usada
            return s.getsockname()[0]
        except OSError:
            return None


class Base(BaseHTTPRequestHandler):
    def responder(self, corpo, tipo, extra=()):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        for nome, valor in extra:
            self.send_header(nome, valor)
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, *args):
        pass


class Tela(Base):
    """Só atende este computador."""

    def local(self):
        host = self.headers.get("Host", "")
        ok = (host in (f"127.0.0.1:{PORTA_TELA}", f"localhost:{PORTA_TELA}")
              and self.headers.get("Origin") in (None, f"http://{host}"))
        if not ok:
            self.send_error(403)
        return ok

    def do_GET(self):
        if not self.local():
            return
        if urllib.parse.urlsplit(self.path).path != "/":
            return self.send_error(404)
        self.responder(PAGINA.read_bytes(), "text/html; charset=utf-8")

    def do_POST(self):
        if not self.local():
            return
        url = urllib.parse.urlsplit(self.path)
        tamanho = int(self.headers.get("Content-Length", 0))
        if url.path != "/apk" or not 0 < tamanho <= 5_000_000:
            return self.send_error(400)
        nome = urllib.parse.parse_qs(url.query).get("nome", [""])[0]
        nome = (re.sub(r"[^A-Za-z0-9_-]+", "_", nome).strip("_") or "app") + ".apk"
        conteudo = self.rfile.read(tamanho)
        ip = ip_na_rede()
        if not ip:
            return self.send_error(503)
        caminho = f"/{secrets.token_urlsafe(8)}/{nome}"
        apks[caminho] = (nome, conteudo)
        resposta = {"url": f"http://{ip}:{PORTA_CELULAR}{caminho}"}
        self.responder(json.dumps(resposta).encode(), "application/json")


class Celular(Base):
    """Atende a rede, mas só entrega um APK a quem tem o endereço do QR Code."""

    def do_GET(self):
        if self.path not in apks:
            return self.send_error(404)
        nome, conteudo = apks[self.path]
        self.responder(conteudo, "application/vnd.android.package-archive",
                       [("Content-Disposition", f'attachment; filename="{nome}"')])


def achar_navegador():
    """Edge ou Chrome, que sabem abrir uma página como janela de programa."""
    for nome in ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser"):
        if shutil.which(nome):
            return shutil.which(nome)
    pastas = [os.environ.get(v) for v in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    caminhos = [Path(p) / resto for p in pastas if p for resto in
                ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")]
    caminhos += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                 Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    return next((str(c) for c in caminhos if c.is_file()), None)


def abrir_janela(endereco):
    """Abre o gerador e só volta quando a janela for fechada."""
    navegador = achar_navegador()
    if navegador:
        perfil = Path.home() / ".gerador-apk" / "perfil"  # separado, para a janela ter vida própria
        subprocess.run([navegador, f"--app={endereco}", f"--user-data-dir={perfil}",
                        "--no-first-run", "--no-default-browser-check",
                        "--disable-background-mode", "--window-size=520,860"])
        return
    # sem Edge nem Chrome: navegador padrão, com uma janelinha para encerrar
    import tkinter as tk
    webbrowser.open(endereco)
    raiz = tk.Tk()
    raiz.title("Gerador de APK")
    tk.Label(raiz, text="O gerador está aberto no navegador.", padx=30, pady=15).pack()
    tk.Button(raiz, text="Fechar o gerador", command=raiz.destroy).pack(pady=(0, 15))
    raiz.mainloop()


def avisar(texto):
    try:
        from tkinter import Tk, messagebox
        Tk().withdraw()
        messagebox.showerror("Gerador de APK", texto)
    except Exception:
        print(texto)


def main():
    celular = ThreadingHTTPServer(("0.0.0.0", PORTA_CELULAR), Celular)
    tela = ThreadingHTTPServer(("127.0.0.1", PORTA_TELA), Tela)
    for servidor in (celular, tela):
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
    abrir_janela(f"http://127.0.0.1:{PORTA_TELA}")


if __name__ == "__main__":
    try:
        main()
    except OSError as erro:
        avisar(f"Não consegui abrir o gerador ({erro}). Ele já está aberto?")
