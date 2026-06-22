#!/usr/bin/env python3
"""Small AndroidEdgeBridge-compatible relay for SmartThings Edge drivers."""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import signal
import socket
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote_plus, urlparse

import requests
from zeroconf import ServiceInfo, Zeroconf


APP_VERSION = "lgthinq-aeb-relay-0.1.0"
DEFAULT_ALLOWED_HOSTS = "*.lgthinq.com,lgthinq.com"
HOP_BY_HOP_HEADERS = {
    "connection",
    "content-length",
    "host",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
RESPONSE_HEADERS = {
    "cache-control",
    "content-language",
    "content-type",
    "etag",
    "expires",
    "last-modified",
    "location",
}

LOGGER = logging.getLogger("aeb-relay")
START_TIME_MS = int(time.time() * 1000)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def split_csv(value: str) -> list[str]:
    return [item.strip().lower() for item in value.split(",") if item.strip()]


def default_advertise_ip() -> str:
    override = os.getenv("AEB_ADVERTISE_IP")
    if override:
        return override

    for target in ("8.8.8.8", "1.1.1.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect((target, 80))
                ip = sock.getsockname()[0]
                if ip and not ip.startswith("127."):
                    return ip
        except OSError:
            pass

    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass

    return "127.0.0.1"


def raw_query_tail(path: str, key: str) -> str | None:
    query = urlparse(path).query
    marker = f"{key}="
    start = query.find(marker)
    if start < 0:
        return None
    return unquote_plus(query[start + len(marker) :])


def read_json(raw_body: bytes) -> Any | None:
    if not raw_body:
        return None
    try:
        return json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def first(query: dict[str, list[str]], key: str) -> str | None:
    values = query.get(key)
    if not values:
        return None
    return values[0]


def host_allowed(host: str | None, patterns: list[str]) -> bool:
    if not host:
        return False

    normalized = host.rstrip(".").lower()
    for pattern in patterns:
        pattern = pattern.rstrip(".").lower()
        if pattern.startswith("*."):
            suffix = pattern[1:]
            if normalized.endswith(suffix) and normalized != suffix[1:]:
                return True
        elif normalized == pattern:
            return True
    return False


def json_response(
    payload: dict[str, Any],
    status: int | HTTPStatus = HTTPStatus.OK,
) -> tuple[int, dict[str, str], bytes]:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return int(status), {"Content-Type": "application/json; charset=utf-8"}, body


class RelayHandler(BaseHTTPRequestHandler):
    server_version = APP_VERSION
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self.handle_request()

    def do_POST(self) -> None:
        self.handle_request()

    def do_PUT(self) -> None:
        self.handle_request()

    def do_DELETE(self) -> None:
        self.handle_request()

    def do_PATCH(self) -> None:
        self.handle_request()

    def log_message(self, fmt: str, *args: Any) -> None:
        LOGGER.debug("%s " + fmt, self.client_address[0], *args)

    @property
    def relay(self) -> RelayServer:
        return self.server  # type: ignore[return-value]

    def handle_request(self) -> None:
        content_length = int(self.headers.get("Content-Length", "0") or "0")
        raw_body = self.rfile.read(content_length) if content_length else b""
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query, keep_blank_values=True)

        try:
            status, headers, body = self.route(parsed.path, query, raw_body)
        except Exception:
            LOGGER.exception("request failed: %s %s", self.command, parsed.path)
            status, headers, body = json_response(
                {"ok": False, "error": {"code": "INTERNAL_ERROR"}},
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )

        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def route(
        self,
        path: str,
        query: dict[str, list[str]],
        raw_body: bytes,
    ) -> tuple[int, dict[str, str], bytes]:
        if path in {"/", "/api/ping"}:
            return json_response(self.status_payload())
        if path == "/healthz":
            return HTTPStatus.OK, {"Content-Type": "text/plain; charset=utf-8"}, b"ok\n"
        if path == "/api/forward":
            return self.handle_forward(query, raw_body)

        return json_response(
            {"ok": False, "error": {"code": "NOT_FOUND", "path": path}},
            HTTPStatus.NOT_FOUND,
        )

    def status_payload(self) -> dict[str, Any]:
        return {
            "ok": True,
            "variant": "AndroidEdgeBridge",
            "bridgeDevice": "AndroidEdgeBridge",
            "bridgeVersion": APP_VERSION,
            "serverStartTime": START_TIME_MS,
            "advertised": {
                "serviceType": "_edgebridge._tcp.local.",
                "ip": self.relay.advertise_ip,
                "port": self.relay.advertise_port,
            },
        }

    def handle_forward(
        self,
        query: dict[str, list[str]],
        raw_body: bytes,
    ) -> tuple[int, dict[str, str], bytes]:
        target = raw_query_tail(self.path, "url") or raw_query_tail(self.path, "target")
        target = target or first(query, "url") or first(query, "target")
        if not target:
            body_json = read_json(raw_body)
            if isinstance(body_json, dict):
                target = body_json.get("url") or body_json.get("target")

        if not target:
            LOGGER.warning("blocked forward without target from %s", self.client_address[0])
            return json_response(
                {"ok": False, "error": {"code": "MISSING_TARGET"}},
                HTTPStatus.BAD_REQUEST,
            )

        parsed = urlparse(target)
        if parsed.scheme != "https":
            LOGGER.warning("blocked non-https forward target: %s", target)
            return json_response(
                {"ok": False, "error": {"code": "HTTPS_REQUIRED"}},
                HTTPStatus.BAD_REQUEST,
            )

        if not host_allowed(parsed.hostname, self.relay.allowed_hosts):
            LOGGER.warning("blocked forward target host: %s", parsed.hostname or "")
            return json_response(
                {"ok": False, "error": {"code": "HOST_NOT_ALLOWED"}},
                HTTPStatus.FORBIDDEN,
            )

        return self.forward_to_upstream(target, raw_body)

    def forward_to_upstream(self, target: str, raw_body: bytes) -> tuple[int, dict[str, str], bytes]:
        headers = {
            key: value
            for key, value in self.headers.items()
            if key.lower() not in HOP_BY_HOP_HEADERS
        }

        try:
            upstream = requests.request(
                method=self.command,
                url=target,
                headers=headers,
                data=raw_body if raw_body else None,
                timeout=self.relay.forward_timeout,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            LOGGER.warning("forward failed: %s", exc)
            return json_response(
                {"ok": False, "error": {"code": "FORWARD_FAILED"}},
                HTTPStatus.BAD_GATEWAY,
            )

        response_headers = {}
        for key, value in upstream.headers.items():
            if key.lower() in RESPONSE_HEADERS:
                response_headers[key] = value
        if "Content-Type" not in response_headers and upstream.content:
            response_headers["Content-Type"] = "application/octet-stream"
        return upstream.status_code, response_headers, upstream.content


class RelayServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        advertise_ip: str,
        advertise_port: int,
        allowed_hosts: list[str],
        forward_timeout: float,
    ) -> None:
        super().__init__(server_address, handler_cls)
        self.advertise_ip = advertise_ip
        self.advertise_port = advertise_port
        self.allowed_hosts = allowed_hosts
        self.forward_timeout = forward_timeout


def register_mdns(ip: str, port: int, instance: str) -> tuple[Zeroconf, ServiceInfo]:
    service_type = "_edgebridge._tcp.local."
    name = instance
    if not name.endswith("." + service_type):
        name = f"{name}.{service_type}"

    zeroconf = Zeroconf()
    info = ServiceInfo(
        service_type,
        name,
        addresses=[socket.inet_aton(ip)],
        port=port,
        properties={
            "version": APP_VERSION,
            "variant": "AndroidEdgeBridge",
            "path": "/api/ping",
        },
        server="androidedgebridge.local.",
    )
    zeroconf.register_service(info)
    LOGGER.info("mDNS advertised: %s -> %s:%d", info.name, ip, port)
    return zeroconf, info


def parse_args() -> argparse.Namespace:
    port = int(os.getenv("AEB_PORT", "8080"))
    parser = argparse.ArgumentParser(description="LG ThinQ AEB-compatible relay")
    parser.add_argument("--bind", default=os.getenv("AEB_BIND", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=port)
    parser.add_argument("--advertise-ip", default=default_advertise_ip())
    parser.add_argument(
        "--advertise-port",
        type=int,
        default=int(os.getenv("AEB_ADVERTISE_PORT", str(port))),
    )
    parser.add_argument("--instance", default=os.getenv("AEB_INSTANCE", "AndroidEdgeBridge"))
    parser.add_argument(
        "--allowed-hosts",
        default=os.getenv("AEB_ALLOWED_HOSTS", DEFAULT_ALLOWED_HOSTS),
        help="comma-separated exact hosts or wildcard suffixes such as *.lgthinq.com",
    )
    parser.add_argument(
        "--forward-timeout",
        type=float,
        default=float(os.getenv("AEB_FORWARD_TIMEOUT", "20")),
    )
    parser.add_argument("--no-mdns", action="store_true", default=env_bool("AEB_NO_MDNS"))
    parser.add_argument("--log-level", default=os.getenv("AEB_LOG_LEVEL", "WARNING"))
    return parser.parse_args()


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.WARNING),
        format="%(asctime)s %(levelname)s %(message)s",
    )


def main() -> int:
    args = parse_args()
    configure_logging(args.log_level)

    allowed_hosts = split_csv(args.allowed_hosts)
    server = RelayServer(
        (args.bind, args.port),
        RelayHandler,
        advertise_ip=args.advertise_ip,
        advertise_port=args.advertise_port,
        allowed_hosts=allowed_hosts,
        forward_timeout=args.forward_timeout,
    )

    zeroconf: Zeroconf | None = None
    service_info: ServiceInfo | None = None

    def shutdown(signum: int, _frame: Any) -> None:
        LOGGER.info("received signal %s, stopping", signum)
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    try:
        if not args.no_mdns:
            zeroconf, service_info = register_mdns(
                args.advertise_ip,
                args.advertise_port,
                args.instance,
            )
        LOGGER.info("HTTP listening: %s:%d", args.bind, args.port)
        LOGGER.info("allowed forward hosts: %s", ",".join(allowed_hosts))
        server.serve_forever()
    finally:
        server.server_close()
        if zeroconf and service_info:
            with contextlib.suppress(Exception):
                zeroconf.unregister_service(service_info)
            zeroconf.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
