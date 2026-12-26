import http.client
import ipaddress
import os
import socket
import ssl
from contextlib import contextmanager
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener, getproxies, proxy_bypass


class FetchError(Exception):
    def __init__(self, code, message, status=None):
        super().__init__(message)
        self.code = code
        self.status = status


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@contextmanager
def request(url, target, port, ip, headers):
    if getproxies().get(target.scheme) and not proxy_bypass(target.hostname):
        context = ssl.create_default_context()
        if os.getenv("REQUESTS_CA_BUNDLE"):
            context.load_verify_locations(os.environ["REQUESTS_CA_BUNDLE"])
        opener = build_opener(NoRedirect(), HTTPSHandler(context=context))
        try:
            response = opener.open(Request(url, headers=headers), timeout=7)
        except HTTPError as error:
            response = error
        with response:
            yield response
        return

    host = target.hostname.encode("idna").decode()
    connection_type = http.client.HTTPSConnection if port == 443 else http.client.HTTPConnection
    connection = connection_type(host, port, timeout=5)
    connection._create_connection = lambda _, timeout, source_address: socket.create_connection(
        (ip, port), timeout, source_address
    )
    try:
        path = target.path or "/"
        if target.query:
            path += "?" + target.query
        connection.request("GET", path, headers=headers)
        yield connection.getresponse()
    finally:
        connection.close()


def fetch(url, *, headers=None, max_bytes=5_000_000):
    """Fetch public HTTP(S) through the configured proxy or a pinned direct connection."""
    for _ in range(5):
        try:
            target = urlsplit(url)
            port = 443 if target.scheme == "https" else 80
            if (
                target.scheme not in {"http", "https"}
                or not target.hostname
                or target.username is not None
                or target.port not in {None, port}
            ):
                raise FetchError("blocked", "Expected a public HTTP(S) URL on port 80 or 443.")
            addresses = socket.getaddrinfo(target.hostname, port, type=socket.SOCK_STREAM)
            allowed = [
                address[4][0] for address in addresses
                if ipaddress.ip_address(address[4][0]).is_global
                and not ipaddress.ip_address(address[4][0]).is_multicast
            ]
            if not allowed:
                raise FetchError("blocked", "The hostname has no public address.")
            request_headers = {
                "User-Agent": "FastenSearch/1.0 (https://github.com/shaanali821/fasten; search for agents)",
                "Accept-Encoding": "identity",
                **(headers or {}),
            }
            with request(url, target, port, allowed[0], request_headers) as response:
                if response.status in {301, 302, 303, 307, 308} and response.headers.get("Location"):
                    if headers:
                        raise FetchError("blocked", "Provider redirects are disabled.")
                    url = urljoin(url, response.headers["Location"])
                    continue
                if response.status >= 400:
                    code = {401: "blocked", 403: "blocked", 404: "not_found"}.get(response.status, "internal")
                    raise FetchError(code, f"Source returned HTTP {response.status}.", response.status)
                body = response.read(max_bytes + 1)
                if len(body) > max_bytes:
                    raise FetchError("unsupported", "Source is larger than the download limit.")
                return url, response.headers.get_content_type(), body
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise FetchError("internal", "Could not read the source.") from error
    raise FetchError("blocked", "Redirect limit exceeded.")
