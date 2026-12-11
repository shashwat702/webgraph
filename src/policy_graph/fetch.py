"""Explicitly configured public HTTPS sources only; bounded, no private targets."""
import ipaddress
import json
from pathlib import Path
import socket
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

CONFIG_PATH = Path(__file__).with_name("public_sources.json")


def configured_sources():
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, list) or len({s["id"] for s in data}) != len(data):
        raise ValueError("Public source configuration must contain unique IDs")
    return data


def validate_url(url, allowed_host=None):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443) or not parsed.hostname:
        raise ValueError("Configured public sources require HTTPS on port 443 without credentials")
    if allowed_host and parsed.hostname != allowed_host:
        raise ValueError("Cross-host redirects are unsupported")
    addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError("Only public network addresses are supported")
    return parsed.hostname


def fetch_html(source_id):
    source = next((s for s in configured_sources() if s["id"] == source_id), None)
    if source is None:
        raise ValueError("Unknown configured public source")
    host = validate_url(source["url"])
    class SafeRedirect(HTTPRedirectHandler):
        def redirect_request(self, request, fp, code, message, headers, newurl):
            validate_url(newurl, host)
            return super().redirect_request(request, fp, code, message, headers, newurl)
    request = Request(source["url"], headers={"User-Agent": "LLM-WebToGraph-Local-Research/1.0", "Accept": "text/html"})
    with build_opener(SafeRedirect()).open(request, timeout=15) as response:
        if response.headers.get_content_type() not in {"text/html", "application/xhtml+xml"}:
            raise ValueError("Source did not return HTML")
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("Source exceeds 2 MB prototype limit")
        return source["url"], data.decode(response.headers.get_content_charset() or "utf-8", errors="strict")
