"""Local web UI server for RotationRenderer.

Uses only the Python standard library + existing Pillow renderer in main.py.
Run directly:
    python web_ui.py
"""

from __future__ import annotations

import argparse
import io
import json
import mimetypes
import os
import re
import socket
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import main as renderer

PROJECT_DIR = Path(__file__).resolve().parent
UI_HTML_PATH = PROJECT_DIR / "index.html"
CATALOG_PATH = PROJECT_DIR / "game_catalog.json"
ABILITY_MAP_PATH = PROJECT_DIR / "ability_map.json"
ICONS_DIR = PROJECT_DIR / "icons"
SPECS_DIR = PROJECT_DIR / "specs"


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._ -]+", "", name.strip()).strip().lower()
    cleaned = re.sub(r"\s+", "_", cleaned)
    if not cleaned:
        cleaned = "spec_profile"
    if not cleaned.endswith(".json"):
        cleaned += ".json"
    return cleaned


def _resolve_under(base_dir: Path, rel_path: str) -> Path | None:
    """Resolve a relative path safely inside base_dir (prevents directory traversal)."""
    try:
        candidate = (base_dir / rel_path).resolve()
        base_resolved = base_dir.resolve()
        if candidate == base_resolved or base_resolved in candidate.parents:
            return candidate
    except OSError:
        return None
    return None


class RotationRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        # Keep console output clean; only log errors
        pass

    def _send_json(self, payload: object, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _send_bytes(
        self,
        data: bytes,
        content_type: str,
        status: int = HTTPStatus.OK,
        cache_control: str = "no-store",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_control)
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path in ("/", "/index.html", "/ui.html"):
            if not UI_HTML_PATH.is_file():
                self._send_json({"error": "index.html not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_bytes(
                UI_HTML_PATH.read_bytes(),
                "text/html; charset=utf-8",
            )
            return

        if path in ("/game_catalog.json", "/ability_map.json", "/tutorial_showcase.js"):
            target = _resolve_under(PROJECT_DIR, path.lstrip("/"))
            if not target or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            ctype = "application/javascript; charset=utf-8" if path.endswith(".js") else "application/json; charset=utf-8"
            self._send_bytes(
                target.read_bytes(),
                ctype,
            )
            return

        if path.startswith("/specs/"):
            rel = path[len("/specs/") :]
            target = _resolve_under(SPECS_DIR, rel)
            if not target or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            self._send_bytes(
                target.read_bytes(),
                "application/json; charset=utf-8",
            )
            return

        if path.startswith("/icons/"):
            rel = path[len("/icons/") :]
            target = _resolve_under(ICONS_DIR, rel)
            if not target or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            mime, _ = mimetypes.guess_type(str(target))
            self._send_bytes(
                target.read_bytes(),
                mime or "image/png",
                cache_control="public, max-age=86400",
            )
            return

        if path == "/api/catalog":
            if not CATALOG_PATH.is_file():
                self._send_json(
                    {"disciplines": [], "all_tacticals": [], "all_implants": []}
                )
                return
            self._send_bytes(
                CATALOG_PATH.read_bytes(),
                "application/json; charset=utf-8",
            )
            return

        if path == "/api/specs":
            SPECS_DIR.mkdir(parents=True, exist_ok=True)
            items = []
            for entry in sorted(SPECS_DIR.glob("*.json")):
                meta = {"filename": entry.name, "spec_name": entry.stem, "faction": "imp"}
                try:
                    data = json.loads(entry.read_text(encoding="utf-8"))
                    meta["spec_name"] = data.get("spec_name") or entry.stem
                    meta["faction"] = data.get("faction") or "imp"
                except Exception:
                    pass
                items.append(meta)
            self._send_json({"specs": items})
            return

        if path.startswith("/api/specs/"):
            fname = path[len("/api/specs/") :]
            target = _resolve_under(SPECS_DIR, fname)
            if not target or not target.is_file():
                self._send_json({"error": "Spec not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_bytes(
                target.read_bytes(),
                "application/json; charset=utf-8",
            )
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"error": f"Invalid JSON: {exc}"}, HTTPStatus.BAD_REQUEST)
            return

        if path == "/api/render":
            spec = body.get("spec") or {}
            layout_mode = body.get("layout_mode", "stacked")
            notes_style = body.get("notes_style", "footer")
            grid_direction = body.get("grid_direction", "horizontal")
            if layout_mode not in ("stacked", "side_by_side"):
                layout_mode = "stacked"
            if notes_style not in ("footer", "fill_shortest"):
                notes_style = "footer"
            if grid_direction not in ("horizontal", "vertical"):
                grid_direction = "horizontal"

            # Ensure relative ICONS_DIR resolves inside project dir
            os.chdir(PROJECT_DIR)
            img = renderer.create_master_spec_image(
                spec,
                layout_mode=layout_mode,
                notes_style=notes_style,
                grid_direction=grid_direction,
            )
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            png_bytes = buf.getvalue()

            download_name = body.get("download_name")
            extra = None
            if download_name:
                safe_dl = re.sub(r"[^a-zA-Z0-9._ -]+", "", str(download_name)).strip()
                if not safe_dl:
                    safe_dl = "rotation_chart"
                if not safe_dl.lower().endswith(".png"):
                    safe_dl += ".png"
                extra = {"Content-Disposition": f'attachment; filename="{safe_dl}"'}

            self._send_bytes(png_bytes, "image/png", extra_headers=extra)
            return

        if path == "/api/mirror":
            spec = body.get("spec") or {}
            if not ABILITY_MAP_PATH.is_file():
                self._send_json(
                    {"error": "ability_map.json not found"}, HTTPStatus.NOT_FOUND
                )
                return
            map_data = json.loads(ABILITY_MAP_PATH.read_text(encoding="utf-8"))
            mirrored = renderer.generate_mirror_spec(spec, map_data)
            self._send_json({"spec": mirrored})
            return

        if path == "/api/specs":
            spec = body.get("spec")
            if not isinstance(spec, dict):
                self._send_json({"error": "Missing spec object"}, HTTPStatus.BAD_REQUEST)
                return
            SPECS_DIR.mkdir(parents=True, exist_ok=True)
            raw_name = body.get("filename") or spec.get("spec_name") or "spec_profile"
            fname = _safe_filename(raw_name)
            target = _resolve_under(SPECS_DIR, fname)
            if not target:
                self._send_json({"error": "Invalid filename"}, HTTPStatus.BAD_REQUEST)
                return
            target.write_text(
                json.dumps(spec, indent=4, ensure_ascii=False), encoding="utf-8"
            )
            self._send_json({"filename": target.name})
            return

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_DELETE(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)

        if path.startswith("/api/specs/"):
            fname = path[len("/api/specs/") :]
            target = _resolve_under(SPECS_DIR, fname)
            if not target or not target.is_file():
                self._send_json({"error": "Spec not found"}, HTTPStatus.NOT_FOUND)
                return
            target.unlink()
            self._send_json({"deleted": target.name})
            return

        self.send_error(HTTPStatus.NOT_FOUND)


def _find_open_port(preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return preferred


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the RotationRenderer local web UI.")
    parser.add_argument("--port", type=int, default=8765, help="Port to listen on (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the browser")
    args = parser.parse_args()

    os.chdir(PROJECT_DIR)
    port = _find_open_port(args.port)
    server = ThreadingHTTPServer(("127.0.0.1", port), RotationRequestHandler)
    url = f"http://127.0.0.1:{port}"
    print(f"RotationRenderer UI running at {url}")
    print("Press Ctrl+C to stop.")

    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
