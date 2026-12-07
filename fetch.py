"""Download a file from a public http(s) address."""

import http.client
import ipaddress
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

MAX_SECONDS = 600


class FetchError(Exception):
    pass


def check_address(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if not ip.is_global or ip.is_multicast:
        raise FetchError("Addresses on local or private networks are not allowed.")


def public_connection(address, timeout=None, source_address=None):
    """Like socket.create_connection, but connects only to a checked address."""
    host, port = address
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for info in infos:
        check_address(info[4][0])
    # connect to the address just checked, so DNS cannot change it in between
    return socket.create_connection(infos[0][4][:2], timeout, source_address)


class HTTPConnection(http.client.HTTPConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = public_connection


class HTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._create_connection = public_connection


class HTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(HTTPConnection, req)


class HTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(HTTPSConnection, req, context=self._context)


def build_opener():
    # built by hand: no file:, ftp: or data: handlers, and no proxies
    opener = urllib.request.OpenerDirector()
    for handler in (HTTPHandler(), HTTPSHandler(), urllib.request.HTTPRedirectHandler(),
                    urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor(),
                    urllib.request.UnknownHandler()):
        opener.add_handler(handler)
    return opener


def download(url, destination, max_bytes):
    if urlsplit(url).scheme not in ("http", "https"):
        raise FetchError("Only http and https URLs are supported.")
    request = urllib.request.Request(url, headers={"User-Agent": "video-frame-extractor/1.0"})
    deadline = time.monotonic() + MAX_SECONDS
    try:
        with build_opener().open(request, timeout=60) as response, open(destination, "wb") as out:
            if "text/html" in response.headers.get("Content-Type", ""):
                raise FetchError("The URL returned a web page, not a video file.")
            size = 0
            while chunk := response.read(65536):
                size += len(chunk)
                if size > max_bytes:
                    raise FetchError("Video too large (max 500MB).")
                if time.monotonic() > deadline:
                    raise FetchError("Download took too long.")
                out.write(chunk)
    except FetchError:
        destination.unlink(missing_ok=True)
        raise
    except urllib.error.HTTPError as e:
        raise FetchError(f"The server answered HTTP {e.code}.") from e
    except (OSError, ValueError, http.client.HTTPException) as e:
        destination.unlink(missing_ok=True)
        raise FetchError("Could not download from this URL.") from e
