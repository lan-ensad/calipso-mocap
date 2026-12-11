#!/usr/bin/env python3
"""Serveur statique de test pour les exports web (Godot, Babylon.js...).

Usage :
  tools/serve_web.py [DOSSIER] [--port 8060] [--bind 0.0.0.0] [--https]
                     [--gzip [NIVEAU]] [--no-isolation] [--quiet]

Comportement :
  - en-têtes Cross-Origin-Opener-Policy: same-origin,
    Cross-Origin-Embedder-Policy: require-corp et
    Cross-Origin-Resource-Policy: cross-origin sur chaque réponse : la page
    est « crossOriginIsolated », condition de SharedArrayBuffer, donc des
    exports Godot avec threads ;
  - types MIME corrects (.wasm en application/wasm, exigé par
    WebAssembly.instantiateStreaming ; .pck, .sog, .spz en octet-stream) ;
  - Cache-Control: no-cache : chaque rechargement revalide les fichiers ;
  - --gzip : compression gzip à la volée des .wasm, .pck, .js, .html, .json,
    .sog... (résultat gardé en mémoire tant que le fichier ne change pas).
    Un fichier voisin « nom.gz » déjà présent est servi en priorité ;
  - --no-isolation : retirer COOP/COEP/CORP pour reproduire GitHub Pages,
    qui ne les envoie pas (vérifier alors que le service worker PWA de
    Godot rétablit l'isolation) ;
  - --https : certificat auto-signé généré par openssl (une fois, dans
    ~/.cache/serve_web/), valable pour localhost et les IP locales.
    Indispensable pour un téléphone ou un casque du réseau local :
    navigator.xr et crossOriginIsolated exigent un contexte sécurisé
    (https, ou http://localhost). Le navigateur affiche un avertissement à
    accepter une fois. Avec un certificat non reconnu, Chromium refuse
    l'enregistrement du service worker PWA (erreur sans gravité ici :
    l'isolation vient des en-têtes envoyés par ce serveur).
  - écoute par défaut sur 0.0.0.0 et affichage des URL du réseau local.

Alternative sans certificat pour Android / Meta Quest branché en USB
(débogage USB activé) :
  adb reverse tcp:8060 tcp:8060    puis ouvrir http://localhost:8060 sur l'appareil.

Exemples :
  tools/serve_web.py godot/build/web
  tools/serve_web.py godot/build/web --gzip --https
  tools/serve_web.py godot/build/web --no-isolation   # comme GitHub Pages
"""
import argparse
import gzip
import http.server
import io
import os
import socket
import ssl
import subprocess
import sys
import threading
from pathlib import Path

MIME = {
    ".wasm": "application/wasm",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".html": "text/html; charset=utf-8",
    ".pck": "application/octet-stream",
    ".sog": "application/octet-stream",
    ".spz": "application/octet-stream",
    ".ply": "application/octet-stream",
    ".glb": "model/gltf-binary",
    ".webp": "image/webp",
    ".ktx2": "image/ktx2",
}
COMPRESSIBLE = {".wasm", ".pck", ".js", ".mjs", ".html", ".json", ".css", ".svg",
                ".sog", ".ply", ".glb", ".txt", ".webmanifest"}
CERT_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "serve_web"


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, **MIME}
    isolation = True
    gzip_level = 0
    quiet = False
    _gz_cache: dict = {}
    _gz_lock = threading.Lock()

    def end_headers(self):
        if self.isolation:
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
            self.send_header("Cross-Origin-Resource-Policy", "cross-origin")
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):
        if not self.quiet:
            super().log_message(fmt, *args)

    def send_head(self):
        """Servir la version gzip si permise, sinon déléguer au parent."""
        path = self.translate_path(self.path)
        ext = os.path.splitext(path)[1].lower()
        accepts = "gzip" in self.headers.get("Accept-Encoding", "")
        if not (accepts and ext in COMPRESSIBLE and os.path.isfile(path)):
            return super().send_head()
        data = None
        sidecar = path + ".gz"
        if os.path.isfile(sidecar) and os.path.getmtime(sidecar) >= os.path.getmtime(path):
            data = Path(sidecar).read_bytes()
        elif self.gzip_level > 0:
            data = self._compressed(path)
        if data is None:
            return super().send_head()
        self.send_response(200)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Vary", "Accept-Encoding")
        self.end_headers()
        return io.BytesIO(data)

    def _compressed(self, path):
        stat = os.stat(path)
        key = (path, stat.st_mtime_ns, stat.st_size)
        with self._gz_lock:
            data = self._gz_cache.get(key)
            if data is None:
                raw = Path(path).read_bytes()
                data = gzip.compress(raw, compresslevel=self.gzip_level, mtime=0)
                # Garder seulement la dernière version de chaque fichier.
                for old in [k for k in self._gz_cache if k[0] == path]:
                    del self._gz_cache[old]
                self._gz_cache[key] = data
                if not self.quiet:
                    sys.stderr.write(f"[gzip] {os.path.basename(path)} : {len(raw) / 1e6:.1f} Mo "
                                     f"-> {len(data) / 1e6:.1f} Mo\n")
        return data


def local_ips():
    ips = {"127.0.0.1"}
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, check=False).stdout
        ips.update(ip for ip in out.split() if ":" not in ip)
    except OSError:
        pass
    return sorted(ips)


def ensure_cert(ips):
    """Générer (une fois) un certificat auto-signé couvrant localhost et les IP locales."""
    CERT_DIR.mkdir(parents=True, exist_ok=True)
    cert, key = CERT_DIR / "cert.pem", CERT_DIR / "key.pem"
    san = ",".join(["DNS:localhost"] + [f"IP:{ip}" for ip in ips])
    stamp = CERT_DIR / "san.txt"
    if cert.exists() and key.exists() and stamp.exists() and stamp.read_text() == san:
        return cert, key
    subprocess.run([
        "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "365",
        "-keyout", str(key), "-out", str(cert), "-subj", "/CN=serve_web local",
        "-addext", f"subjectAltName={san}",
    ], check=True, capture_output=True)
    stamp.write_text(san)
    return cert, key


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("directory", nargs="?", default=".", help="dossier à servir (défaut : .)")
    parser.add_argument("--port", type=int, default=8060)
    parser.add_argument("--bind", default="0.0.0.0", help="adresse d'écoute (défaut : 0.0.0.0)")
    parser.add_argument("--https", action="store_true", help="HTTPS avec certificat auto-signé")
    parser.add_argument("--gzip", nargs="?", type=int, const=6, default=0, metavar="NIVEAU",
                        help="compression gzip à la volée (niveau 1-9, défaut 6)")
    parser.add_argument("--no-isolation", action="store_true",
                        help="ne pas envoyer COOP/COEP/CORP (comportement de GitHub Pages)")
    parser.add_argument("--quiet", action="store_true", help="ne pas journaliser les requêtes")
    args = parser.parse_args()
    # Afficher les URL immédiatement, même quand la sortie est redirigée.
    sys.stdout.reconfigure(line_buffering=True)

    root = Path(args.directory).resolve()
    if not root.is_dir():
        parser.error(f"dossier introuvable : {root}")
    Handler.isolation = not args.no_isolation
    Handler.gzip_level = max(0, min(9, args.gzip))
    Handler.quiet = args.quiet

    def factory(*a, **kw):
        return Handler(*a, directory=str(root), **kw)

    http.server.ThreadingHTTPServer.allow_reuse_address = True
    server = http.server.ThreadingHTTPServer((args.bind, args.port), factory)
    scheme = "http"
    if args.https:
        cert, key = ensure_cert(local_ips())
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        scheme = "https"

    print(f"Dossier servi : {root}")
    print(f"Isolation COOP/COEP : {'oui' if Handler.isolation else 'non (mode GitHub Pages)'}"
          f" ; gzip : {Handler.gzip_level or 'non'}")
    hosts = local_ips() if args.bind == "0.0.0.0" else [args.bind]
    for ip in hosts:
        host = "localhost" if ip == "127.0.0.1" else ip
        print(f"  {scheme}://{host}:{args.port}/")
    if scheme == "http" and args.bind == "0.0.0.0":
        print("  (IP du réseau local en http : contexte non sécurisé, ni threads ni WebXR ;"
              " utiliser --https ou adb reverse)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
