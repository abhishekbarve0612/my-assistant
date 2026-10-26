import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from assistant.core.contracts import DomainError
from assistant.research.fetch import PublicFetcher, is_public

PUBLIC = "93.184.216.34"
PAGE = (
    b"<html><head><title>Go channels</title></head>"
    b"<body><h1>Channels</h1><p>Send.</p></body></html>"
)


class Handler(BaseHTTPRequestHandler):
    routes: dict = {}

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        Handler.seen.append((self.path, self.headers.get("Cookie")))
        status, headers, body = Handler.routes[self.path]()
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if body:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass


Handler.seen = []


def slow():
    time.sleep(1.5)
    return 200, {"Content-Type": "text/plain"}, b"late"


Handler.routes = {
    "/page": lambda: (200, {"Content-Type": "text/html; charset=utf-8"}, PAGE),
    "/notes.md": lambda: (200, {"Content-Type": "text/markdown"}, b"# Notes\n\nHi"),
    "/to-page": lambda: (302, {"Location": "/page", "Set-Cookie": "s=1"}, b""),
    "/to-loopback": lambda: (302, {"Location": "http://evil.example/secret"}, b""),
    "/to-literal": lambda: (302, {"Location": "http://127.0.0.1/secret"}, b""),
    "/to-v6": lambda: (302, {"Location": "http://[::1]/secret"}, b""),
    "/to-mapped": lambda: (302, {"Location": "http://mapped.example/secret"}, b""),
    "/to-metadata": lambda: (301, {"Location": "http://169.254.169.254/latest"}, b""),
    "/loop": lambda: (302, {"Location": "/loop"}, b""),
    "/big": lambda: (200, {"Content-Type": "text/plain"}, b"x" * (2 * 1024 * 1024 + 10)),
    "/image": lambda: (200, {"Content-Type": "image/png"}, b"\x89PNG"),
    "/slow": slow,
    "/secret": lambda: (200, {"Content-Type": "text/plain"}, b"internal secret"),
}

NAMES = {
    "public.example": [PUBLIC],
    "evil.example": ["127.0.0.1"],
    "mapped.example": ["::ffff:10.0.0.7"],
    "mixed.example": [PUBLIC, "192.168.1.5"],
}


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd.server_address[1]
    httpd.shutdown()


def fetcher(port: int, names=NAMES, **kw) -> PublicFetcher:
    async def resolver(host, _port):
        if host not in names:
            raise OSError("no such host")
        value = names[host]
        return value() if callable(value) else value

    # Only an address that passed the public check is routed to the local test server.
    return PublicFetcher(resolver, dial=lambda ip, p: ("127.0.0.1", port), **kw)


async def test_a_public_page_becomes_a_source_input(server):
    source = await fetcher(server).fetch("http://public.example/page")
    assert source.kind == "html" and source.name == "Go channels"
    assert source.data == PAGE
    assert source.origin["final_url"] == "http://public.example/page"
    md = await fetcher(server).fetch("http://public.example/notes.md")
    assert md.kind == "markdown"


async def test_redirects_are_followed_without_cookies(server):
    Handler.seen.clear()
    source = await fetcher(server).fetch("http://public.example/to-page")
    assert source.name == "Go channels"
    assert Handler.seen == [("/to-page", None), ("/page", None)]


@pytest.mark.parametrize(
    "path", ["/to-loopback", "/to-literal", "/to-v6", "/to-mapped", "/to-metadata"]
)
async def test_a_redirect_into_a_private_network_is_refused(server, path):
    Handler.seen.clear()
    with pytest.raises(DomainError) as err:
        await fetcher(server).fetch(f"http://public.example{path}")
    assert err.value.code == "url_blocked"
    assert "/secret" not in [p for p, _ in Handler.seen]


async def test_a_dns_answer_that_changes_before_connecting_is_refused(server):
    answers = iter([[PUBLIC], ["10.0.0.9"]])
    names = {"flip.example": lambda: next(answers)}
    Handler.seen.clear()
    with pytest.raises(DomainError) as err:
        await fetcher(server, names).fetch("http://flip.example/secret")
    assert err.value.code == "url_blocked"
    assert Handler.seen == []


@pytest.mark.parametrize(
    "url,code",
    [
        ("http://mixed.example/page", "url_blocked"),
        ("http://localhost/page", "fetch_failed"),
        ("file:///etc/passwd", "url_invalid"),
        ("http://user:pw@public.example/page", "url_invalid"),
        ("http://public.example:8080/page", "url_invalid"),
        ("http://[fe80::1]/page", "url_blocked"),
    ],
)
async def test_unsafe_addresses_are_refused(server, url, code):
    with pytest.raises(DomainError) as err:
        await fetcher(server).fetch(url)
    assert err.value.code == code


@pytest.mark.parametrize(
    "path,code",
    [("/big", "fetch_too_large"), ("/image", "fetch_unsupported_type"), ("/loop", "fetch_failed")],
)
async def test_size_type_and_redirect_limits(server, path, code):
    with pytest.raises(DomainError) as err:
        await fetcher(server).fetch(f"http://public.example{path}")
    assert err.value.code == code


async def test_the_time_limit_holds(server):
    with pytest.raises(DomainError) as err:
        await fetcher(server, timeout=0.3).fetch("http://public.example/slow")
    assert err.value.code == "fetch_timeout"


def test_public_address_rules():
    assert is_public(PUBLIC) and is_public("2606:4700::1111")
    for private in (
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",
        "224.0.0.1",
    ):
        assert not is_public(private), private


async def test_a_saved_url_becomes_a_searchable_source(server, db, clock, owner, blobs, tmp_path):
    from assistant.jobs.service import JobService
    from assistant.research.service import ResearchService
    from assistant.retrieval.service import RetrievalService
    from assistant.sources.service import SourceService

    sources = SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")
    research = ResearchService(sources, JobService(db, clock), fetcher(server))
    saved = await research.save_url(owner, "workspace-a", "http://public.example/page", "u1")
    assert saved["name"] == "Go channels" and saved["chunks"] >= 1
    hits = RetrievalService(db, clock).search(owner, "workspace-a", "channels")
    assert [h.source_id for h in hits] == [saved["source_id"]]
    with pytest.raises(DomainError) as err:
        await research.save_url(owner, "workspace-a", "http://public.example/to-loopback", "u2")
    assert err.value.code == "url_blocked"


class StubFetcher:
    """Answers each URL with a canned page, recording what was asked for."""

    def __init__(self, pages: dict) -> None:
        self.pages = pages
        self.asked: list[str] = []

    async def fetch(self, url: str):
        from assistant.sources.models import SourceInput

        self.asked.append(url)
        final_url, data = self.pages[url]
        return SourceInput("html", "Doc", data, {"kind": "url", "url": url, "final_url": final_url})


def stub_research(db, clock, blobs, tmp_path, pages):
    from assistant.jobs.service import JobService
    from assistant.research.service import ResearchService
    from assistant.sources.service import SourceService

    stub = StubFetcher(pages)
    sources = SourceService(db, clock, blobs, data_dir=tmp_path / "appdata")
    return ResearchService(sources, JobService(db, clock), stub), stub


DOC = "https://docs.google.com/document/d/11qUC_UPZdOIxa2Fok6n2z0Sx_WunXoR/edit?tab=t.0"
EXPORT = "https://docs.google.com/document/d/11qUC_UPZdOIxa2Fok6n2z0Sx_WunXoR/export?format=html"
SHELL = (
    b"<html><head><title>Doc</title><script>"
    + b"x" * 30_000
    + b"</script></head><body><p>This browser version is no longer supported.</p></body></html>"
)


async def test_a_google_doc_is_read_through_its_export_link(db, clock, owner, blobs, tmp_path):
    body = b"<html><body><h1>Spring Boot</h1><p>" + b"Beans are managed objects. " * 40 + b"</p>"
    research, stub = stub_research(db, clock, blobs, tmp_path, {EXPORT: (EXPORT, body)})
    saved = await research.save_url(owner, "workspace-a", DOC, "g1")
    assert stub.asked == [EXPORT] and saved["chunks"] >= 1


async def test_a_private_doc_and_a_script_shell_are_refused(db, clock, owner, blobs, tmp_path):
    signin = ("https://accounts.google.com/ServiceLogin?continue=x", b"<html>Sign in</html>")
    research, _ = stub_research(
        db, clock, blobs, tmp_path,
        {EXPORT: signin, "https://app.example/page": ("https://app.example/page", SHELL)},
    )  # fmt: skip
    with pytest.raises(DomainError) as err:
        await research.save_url(owner, "workspace-a", DOC, "g2")
    assert err.value.code == "fetch_private"
    with pytest.raises(DomainError) as err:
        await research.save_url(owner, "workspace-a", "https://app.example/page", "g3")
    assert err.value.code == "fetch_no_text"
