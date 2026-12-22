"""Bounded, server-side HTTP/HTTPS fetching. Never executes downloaded content."""
import http.client
import ipaddress
import socket
import ssl
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from app.errors import AppError

MAX_BYTES = 5_000_000
MAX_TEXT = 50_000

def validate_url(url):
    try:
        p = urlsplit(url)
        port = p.port
        valid = p.scheme in ("http", "https") and p.hostname and not p.username and not p.password
        if not valid or port not in (None, 80 if p.scheme == "http" else 443):
            raise ValueError
        if any(ord(c) <= 32 or ord(c) == 127 for c in url):
            raise ValueError
        return p
    except ValueError:
        raise AppError("Enter a valid public HTTP or HTTPS URL (standard port, no credentials).", 422)

def public_addresses(host, port):
    try:
        addresses = {entry[4][0] for entry in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
    except OSError:
        raise AppError("Could not resolve the website.")
    if not addresses or any(not ipaddress.ip_address(addr).is_global for addr in addresses):
        raise AppError("Private, local, and reserved network destinations are not allowed.", 422)
    return sorted(addresses)

class PageParser(HTMLParser):
    ignored = {"script","style","noscript","nav","footer","header","svg","aside","form","template"}
    blocks = {"p","br","li","h1","h2","h3","h4","section","article","div","tr","blockquote"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = []
        self.parts, self.title_parts = [], []
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.ignored:
            self.skip.append(tag)
        elif tag == "title":
            self.in_title = True
        elif tag in self.blocks and not self.skip:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in self.ignored and tag in self.skip:
            pos = len(self.skip)-1-self.skip[::-1].index(tag)
            del self.skip[pos:]
        elif tag == "title":
            self.in_title = False
        elif tag in self.blocks and not self.skip:
            self.parts.append(" ")

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_title:
            self.title_parts.append(data)
        else:
            self.parts.append(data)

def _download_once(url):
    p = validate_url(url)
    port = p.port or (443 if p.scheme == "https" else 80)
    addresses = public_addresses(p.hostname, port)
    # Connect only to a verified IP, keeping original hostname for TLS SNI and Host.
    conn = (http.client.HTTPSConnection(p.hostname, port, timeout=8, context=ssl.create_default_context())
            if p.scheme == "https" else http.client.HTTPConnection(p.hostname, port, timeout=8))
    def pinned_connection(_target, timeout, source_address=None):
        return socket.create_connection((addresses[0], port), timeout, source_address)
    conn._create_connection = pinned_connection
    target = (p.path or "/") + ("?" + p.query if p.query else "")
    try:
        conn.request("GET", target, headers={"User-Agent": "KnowledgeInbox/1.0", 
                                             "Accept": "text/html,text/plain", 
                                             "Accept-Encoding": "identity"})
        response = conn.getresponse()
        if response.status in (301,302,303,307,308):
            return response.status, response.getheader("Location"), None
        if not 200 <= response.status < 300:
            raise AppError(f"Website returned HTTP {response.status}.")
        content_type = response.getheader("Content-Type","").lower()
        if not (content_type.startswith("text/html") or 
                content_type.startswith("text/plain") or 
                content_type.startswith("application/xhtml+xml")):
            raise AppError("Only HTML and plain-text web pages are supported.")
        if response.getheader("Content-Encoding","identity").lower() not in ("", "identity"):
            raise AppError("The website returned an unsupported content encoding.")
        raw = response.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            raise AppError("Page exceeds the 1 MB download limit.")
        return response.status, content_type, raw
    except (OSError, http.client.HTTPException, UnicodeError):
        raise AppError("Could not fetch the website. It may be unavailable or blocked.")
    finally:
        conn.close()

def fetch_page(url):
    current = url
    for _ in range(4):
        status, header, raw = _download_once(current)
        if status in (301,302,303,307,308):
            if not header:
                raise AppError("Website sent an invalid redirect.")
            current = urljoin(current, header)
            continue
        body = raw.decode("utf-8", errors="replace")
        if header.startswith("text/plain"):
            content, title = body, current
        else:
            parser = PageParser()
            parser.feed(body)
            content = " ".join(parser.parts)
            title = " ".join(parser.title_parts).strip() or current
        content = " ".join(content.split())
        if not content:
            raise AppError("No readable text was found on this page.")
        return content[:MAX_TEXT], title[:160]
    raise AppError("Too many website redirects.")
