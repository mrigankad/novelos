"""Upload and decompression caps: oversized uploads get 413, zip bombs are refused,
and generated-image downloads are limited to image types and 15 MB."""

from __future__ import annotations

import io
import zipfile

import httpx
import pytest

from core.llm_client import LLMError  # noqa: F401 - keeps core on sys.path for siblings
from server import imagegen
from server.importer import parse
from server.voice import ingest


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


# --- docx --------------------------------------------------------------------------

def test_docx_declaring_too_much_is_refused(monkeypatch):
    monkeypatch.setattr(ingest, "docx_available", lambda: True)
    monkeypatch.setattr(ingest, "MAX_UNPACKED_BYTES", 1000)
    bomb = _zip({"word/document.xml": b"0" * 5000})
    with pytest.raises(ValueError, match="too large once unpacked"):
        ingest.read_upload("novel.docx", bomb)


def test_docx_that_is_not_a_zip_is_a_clean_error(monkeypatch):
    monkeypatch.setattr(ingest, "docx_available", lambda: True)
    with pytest.raises(ValueError, match="not a valid Word document"):
        ingest.read_upload("novel.docx", b"plainly not a zip")


def test_text_upload_over_cap_is_refused_in_ingest():
    with pytest.raises(ValueError, match="15 MB"):
        ingest.read_upload("notes.txt", b"a" * (ingest.MAX_UPLOAD_BYTES + 1))


# --- epub --------------------------------------------------------------------------

def test_epub_with_huge_declared_unpack_is_refused(monkeypatch):
    monkeypatch.setattr(parse, "MAX_UNPACKED", 1000)
    bomb = _zip({"META-INF/container.xml": b"<x>" + b"0" * 5000 + b"</x>"})
    with pytest.raises(parse.ImportError_, match="too large once unpacked"):
        parse.parse_epub(bomb)


def test_member_read_stops_at_the_limit_even_if_the_size_header_lies():
    buf = io.BytesIO(_zip({"OEBPS/ch1.xhtml": b"x" * 5000}))
    with zipfile.ZipFile(buf) as z:
        with pytest.raises(parse.ImportError_):
            parse._member(z, "OEBPS/ch1.xhtml", 1000)
        assert len(parse._member(z, "OEBPS/ch1.xhtml", 6000)) == 5000


# --- image download ------------------------------------------------------------------

def _serve(monkeypatch, handler):
    monkeypatch.setattr(imagegen.httpx, "Client", _client_factory(handler))


def _client_factory(handler):
    real = httpx.Client

    def make(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    return make


def test_download_accepts_an_image(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, content=b"\x89PNG-data",
                                                   headers={"content-type": "image/png"}))
    assert imagegen._download("https://cdn.example.com/out.png") == b"\x89PNG-data"


def test_download_refuses_non_image_content(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(200, text="<html>",
                                                   headers={"content-type": "text/html"}))
    with pytest.raises(imagegen.ImageGenError, match="did not return an image"):
        imagegen._download("https://cdn.example.com/page")


def test_download_refuses_oversized_body(monkeypatch):
    big = b"\x89PNG" + b"0" * (imagegen.MAX_IMAGE_BYTES + 10)
    _serve(monkeypatch, lambda req: httpx.Response(200, content=big,
                                                   headers={"content-type": "image/png"}))
    with pytest.raises(imagegen.ImageGenError, match="larger than 15 MB"):
        imagegen._download("https://cdn.example.com/huge.png")


def test_download_refuses_declared_oversize_before_reading(monkeypatch):
    _serve(monkeypatch, lambda req: httpx.Response(
        200, content=b"x", headers={"content-type": "image/webp",
                                    "content-length": str(imagegen.MAX_IMAGE_BYTES + 1)}))
    with pytest.raises(imagegen.ImageGenError, match="larger than 15 MB"):
        imagegen._download("https://cdn.example.com/big.webp")


def test_imported_docx_declaring_too_much_is_refused(monkeypatch):
    monkeypatch.setattr(parse, "MAX_UNPACKED", 1000)
    with pytest.raises(parse.ImportError_, match="too large once unpacked"):
        parse.parse_docx(_zip({"word/document.xml": b"0" * 5000}))


def test_epub_spine_repeats_are_read_once(monkeypatch):
    container = b'<container><rootfiles><rootfile full-path="book.opf"/></rootfiles></container>'
    opf = (b'<package><manifest><item id="a" href="a.xhtml"/></manifest><spine>'
           + b'<itemref idref="a"/>' * 50 + b"</spine></package>")
    page = b"<html><body><h1>Chapter 1</h1><p>The orchard was quiet.</p></body></html>"
    reads: list[str] = []
    real = parse._member
    monkeypatch.setattr(parse, "_member", lambda z, name, limit: reads.append(name) or real(z, name, limit))
    book = parse.parse_epub(_zip({"META-INF/container.xml": container, "book.opf": opf, "a.xhtml": page}))
    assert reads.count("a.xhtml") == 1
    assert len(book.chapters) == 1
