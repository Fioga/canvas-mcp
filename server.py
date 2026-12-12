# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=1.2,<2", "httpx", "pypdfium2", "pillow"]
# ///
"""Read-only Canvas LMS MCP server (it only writes to ~/Downloads/Canvas). Token comes from the macOS Keychain; it is only ever sent to CANVAS_BASE_URL."""
import functools
import io
import logging
import os
import re
import subprocess
import sys
import time
import zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx
import pypdfium2 as pdfium
from mcp.server.fastmcp import FastMCP, Image

BASE = os.environ.get("CANVAS_BASE_URL", "https://canvas.uva.nl").rstrip("/")
MAX_PAGES = 10
KEYCHAIN_SERVICE = "canvas-mcp"
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_SAVE_BYTES = 500 * 1024 * 1024  # saved files never enter Claude's context, so they may be far bigger
SAVE_DIR = os.path.expanduser("~/Downloads/Canvas")
STORAGE_SUFFIX = ".canvas-user-content.com"  # where Canvas redirects file downloads to
HTML_FIELDS = {"body", "message", "description", "syllabus_body"}  # Canvas fields that hold rich-text HTML
BLOCK_TAGS = {"p", "div", "br", "li", "tr", "ul", "ol", "table", "h1", "h2", "h3", "h4", "h5", "h6"}
IMAGE_PAGES = 10  # page images per read_file call; each costs roughly 2k tokens
IMAGE_LONG_SIDE = 1500  # px; keeps handwriting legible and stays under Claude's 1568 px image limit

CACHE_SECONDS = 600  # find_files reuses a course's file list for 10 minutes; a full walk of all courses takes ~45 s

logging.getLogger("httpx").setLevel(logging.WARNING)  # its INFO lines print every URL, signed download tokens included
mcp = FastMCP("canvas")


def check_path(path: str) -> str:
    """Only allow relative Canvas API paths so the token can't be sent to another host."""
    if not path.startswith("/api/v1/") or "://" in path or ".." in path or "\\" in path:
        raise ValueError("path must be a Canvas API path starting with /api/v1/")
    return path


def next_link(header: str | None) -> str | None:
    for part in (header or "").split(","):
        url, _, rel = part.partition(";")
        if 'rel="next"' in rel:
            return url.strip()[1:-1]
    return None


@functools.cache  # read once per server start, so a Keychain access prompt (if enabled) shows at most once
def keychain_token() -> str:
    r = subprocess.run(
        ["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
        capture_output=True, text=True,
    )
    if r.returncode != 0 or not r.stdout.strip():
        raise RuntimeError(f'No Canvas token in Keychain. Add one with: security add-generic-password -U -s {KEYCHAIN_SERVICE} -a canvas -w')
    return r.stdout.strip()


def get(path: str, params: dict | None = None):
    token = keychain_token()
    host = urlparse(BASE).netloc
    with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=30) as client:
        r = client.get(BASE + check_path(path), params={"per_page": 100, **(params or {})})
        r.raise_for_status()
        data = r.json()
        # Canvas paginates lists via the Link header; follow it, but only on the same host.
        for _ in range(MAX_PAGES - 1):
            nxt = next_link(r.headers.get("link"))
            if not isinstance(data, list) or not nxt or urlparse(nxt).netloc != host:
                break
            r = client.get(nxt)
            r.raise_for_status()
            data += r.json()
    return data


def is_canvas_url(url: str) -> bool:
    u = urlparse(url)
    return u.scheme == "https" and u.netloc == urlparse(BASE).netloc


def is_storage_url(url: str) -> bool:
    u = urlparse(url)
    return u.scheme == "https" and u.netloc.endswith(STORAGE_SUFFIX)


def download(url: str, limit: int = MAX_FILE_BYTES) -> bytes:
    """Fetch a Canvas download link: the token goes only to Canvas, the signed redirect is fetched without it."""
    if not is_canvas_url(url):
        raise ValueError("download link is not on the Canvas host")
    r = httpx.get(url, headers={"Authorization": f"Bearer {keychain_token()}"}, follow_redirects=False, timeout=30)
    if r.is_redirect:
        loc = r.headers.get("location", "")
        if not is_storage_url(loc):
            raise RuntimeError(f"unexpected download redirect to {urlparse(loc).netloc or loc!r}")
        r = httpx.get(loc, follow_redirects=True, timeout=120)
    r.raise_for_status()
    if len(r.content) > limit:
        raise RuntimeError(f"file is larger than {limit // 2**20} MB")
    return r.content


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.out, self.href, self.skip = [], None, 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag == "li":
            self.out.append("\n• ")
        elif tag in BLOCK_TAGS:
            self.out.append("\n")
        elif tag == "a":
            self.href = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1
        elif tag == "a" and self.href:
            self.out.append(f" ({self.href})")  # keep links: file links carry the id read_file needs
            self.href = None
        elif tag in BLOCK_TAGS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(s: str) -> str:
    p = _HTMLText()
    p.feed(s)
    p.close()
    text = re.sub(r"[ \t\xa0]+", " ", "".join(p.out))
    return re.sub(r"\s*\n\s*\n\s*", "\n\n", text).strip()


def clean_html(data):
    """Turn Canvas rich-text fields into plain text so they cost far less context."""
    if isinstance(data, list):
        return [clean_html(x) for x in data]
    if isinstance(data, dict):
        return {k: html_to_text(v) if k in HTML_FIELDS and isinstance(v, str) else clean_html(v) for k, v in data.items()}
    return data


def course_files(course_id: int):
    """Yield (found_in, name, file_id) for files in a course's modules and discussion/announcement attachments."""
    try:
        modules = get(f"/api/v1/courses/{course_id}/modules", {"include[]": "items"})
    except httpx.HTTPStatusError:
        modules = []
    for m in modules:
        # Canvas leaves out "items" for big modules; fetch them separately then.
        items = m["items"] if "items" in m else get(urlparse(m["items_url"]).path)
        section = ""  # the module's text header above a file, e.g. "Lecture 3: The accounting cycle"
        for it in items:
            if it.get("type") == "SubHeader":
                section = it.get("title", "")
            elif it.get("type") == "File":
                where = f"module: {m.get('name')}" + (f" > {section}" if section else "")
                yield where, it.get("title", ""), it.get("content_id")
    for params in ({}, {"only_announcements": "true"}):
        try:
            topics = get(f"/api/v1/courses/{course_id}/discussion_topics", params)
        except httpx.HTTPStatusError:
            continue
        for t in topics:
            for a in t.get("attachments") or []:
                kind = "announcement" if params else "discussion"
                yield f"{kind}: {t.get('title')}", a.get("display_name", ""), a.get("id")


_file_cache: dict[int, tuple[float, list]] = {}


def cached_course_files(course_id: int) -> list:
    hit = _file_cache.get(course_id)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    files = list(course_files(course_id))
    _file_cache[course_id] = (time.monotonic(), files)
    return files


def file_id_from(file: int | str) -> int:
    """Accept a file id or any Canvas file link (e.g. .../courses/1/files/123?verifier=...&wrap=1)."""
    s = str(file).strip()
    if s.isdigit():
        return int(s)
    m = re.search(r"/files/(\d+)", s)
    if not m:
        raise ValueError("pass a Canvas file id or a link containing /files/<id>")
    return int(m.group(1))


def file_info(file_id: int | str, limit: int) -> tuple[dict, str]:
    """Canvas file metadata and display name, after checking it can be downloaded and is under `limit`."""
    f = get(f"/api/v1/files/{file_id_from(file_id)}")
    name = f.get("display_name") or f.get("filename") or str(file_id)
    if not f.get("url"):
        raise RuntimeError(f"Canvas gives no download link for {name}: it is locked for you (your browser could not open it either).")
    if (f.get("size") or 0) > limit:
        raise RuntimeError(f"{name} is larger than {limit // 2**20} MB")
    return f, name


def safe_name(s: str) -> str:
    """One path component: no separators or leading dots, so a Canvas name can't escape SAVE_DIR."""
    return re.sub(r"[/\\:\x00-\x1f]", "_", str(s)).strip().lstrip(".").strip() or "file"


def save_path(folder: str, name: str, size: int | None) -> tuple[str, bool]:
    """Where to save `name`, and whether an identical-size copy is already there. Never picks an existing file."""
    d = os.path.join(SAVE_DIR, safe_name(folder)) if folder.strip() else SAVE_DIR
    stem, ext = os.path.splitext(safe_name(name))
    path, n = os.path.join(d, stem + ext), 2
    while os.path.exists(path):
        if size is not None and os.path.getsize(path) == size:
            return path, True
        path, n = os.path.join(d, f"{stem} ({n}){ext}"), n + 1
    return path, False


def xml_paragraphs(xml: bytes) -> list[str]:
    """Text of each paragraph (<a:p> in slides, <w:p> in Word) in an Office XML part."""
    paras = ("".join(t.text or "" for t in p.iter() if t.tag.endswith("}t")) for p in ET.fromstring(xml).iter() if p.tag.endswith("}p"))
    return [s.strip() for s in paras if s.strip()]


def read_office(name: str, data: bytes) -> str:
    """Text of a .pptx (per slide, in presentation order) or a .docx."""
    z = zipfile.ZipFile(io.BytesIO(data))
    if "word/document.xml" in z.namelist():
        return f"# {name}\n\n" + "\n\n".join(xml_paragraphs(z.read("word/document.xml")))
    # Slide files keep their number when slides are moved, so the order comes from presentation.xml.
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))}
    rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    ids = [s.get(rid) for s in ET.fromstring(z.read("ppt/presentation.xml")).iter() if s.tag.endswith("}sldId")]
    paths = [rels[i].lstrip("/") if rels[i].startswith("/") else "ppt/" + rels[i] for i in ids]
    return f"# {name}\n\n" + "\n\n".join(f"--- slide {n} ---\n" + "\n".join(xml_paragraphs(z.read(p))) for n, p in enumerate(paths, 1))


def read_pdf(name: str, data: bytes, start_page: int, as_images: bool = False) -> list:
    """Text per page; page images instead if asked, or if the PDF has hardly any text (scans, handwriting)."""
    pdf = pdfium.PdfDocument(data)
    texts = [pdf[i].get_textpage().get_text_range().replace("\r\n", "\n") for i in range(len(pdf))]
    # shortcut: decides for the whole PDF, so a mostly-text PDF with a few scanned pages returns text only
    if not as_images and sum(len(t.strip()) for t in texts) >= 20 * len(texts):
        return [f"# {name}\n\n" + "\n\n".join(f"--- page {i} ---\n{t}" for i, t in enumerate(texts, 1))]
    first, n = max(1, start_page), len(pdf)
    last = min(n, first + IMAGE_PAGES - 1)
    if first > n:
        return [f"# {name}\n\nstart_page {first} is past the last page ({n})."]
    more = f" Call read_file again with start_page={last + 1} for the rest." if last < n else ""
    why = "Rendered as requested" if as_images else "Scanned or handwritten PDF with no text layer"
    out = [f"# {name}\n\n{why} ({n} pages). Pages {first}-{last} follow as images.{more}"]
    for i in range(first - 1, last):
        page = pdf[i]
        img = page.render(scale=IMAGE_LONG_SIDE / max(page.get_size())).to_pil().convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=80)
        out += [f"--- page {i + 1} ---", Image(data=buf.getvalue(), format="jpeg")]
    return out


@mcp.tool()
def list_courses() -> list:
    """List the user's active Canvas courses (id, name, course_code)."""
    courses = get("/api/v1/courses", {"enrollment_state": "active"})
    return [{k: c.get(k) for k in ("id", "name", "course_code")} for c in courses if "name" in c]


@mcp.tool()
def canvas_get(path: str, params: dict | None = None):
    """Read-only GET on any Canvas REST API path (https://canvas.instructure.com/doc/api/).

    Useful paths (replace :id with a course id from list_courses):
      /api/v1/courses/:id/assignments          (params: {"bucket": "upcoming"})
      /api/v1/courses/:id/modules              (params: {"include[]": "items"}; File items' content_id is the file id)
      /api/v1/courses/:id                      (params: {"include[]": "syllabus_body"})
      /api/v1/courses/:id/discussion_topics
      /api/v1/announcements                    (params: {"context_codes[]": "course_:id"})
      /api/v1/users/self/enrollments           (current grades per course)
      /api/v1/courses/:id/students/submissions (params: {"student_ids[]": "self"})
      /api/v1/courses/:id/pages/:url           (a single page works; listing pages is blocked)
    At UvA, course files, folder file lists, page lists and quizzes are blocked for students: use find_files instead.
    Quiz questions are never readable through the API for students (403): they only show inside an attempt in the browser.
    HTML fields (body, message, description, syllabus_body) come back as plain text.
    To read a file, use read_file; to save one to the user's Mac, use save_file.
    """
    return clean_html(get(path, params))


@mcp.tool()
def find_files(query: str = "", course_id: int | None = None) -> list:
    """Find course files by name in modules and discussion/announcement attachments, across all courses or one.

    query: words that must all appear in the file name or its found_in (module name and section header),
    case-insensitive, so "week 3" or "lecture 5" works; empty lists every file. Each file is listed once.
    Words match independently: "week 3" also finds "Lecture 3" in week 2, so check found_in and keep only the files the
    user meant before reading or saving them.
    Results are cached for 10 minutes. Names vary per course (e.g. "Week 2a.pptx" for a lecture), so try other words if needed.
    Pass a result's file_id to read_file to read it, or to save_file to save it to the user's Mac.
    """
    # each word must start a word in the text, and a number must end there: "3" matches "Week 3" and "3A", not "13" or "2026"
    words = [re.compile(r"\b" + re.escape(w) + (r"(?!\d)" if w[-1].isdigit() else "")) for w in query.lower().split()]
    courses = [c for c in list_courses() if course_id in (None, c["id"])]
    found, seen = [], set()
    with ThreadPoolExecutor(8) as pool:
        for c, files in zip(courses, pool.map(cached_course_files, [c["id"] for c in courses])):
            for where, name, fid in files:
                text = f"{name} {where}".lower().replace("_", " ")  # "Lecture_2_x.pdf" has no word breaks otherwise
                if fid in seen or not all(w.search(text) for w in words):
                    continue
                seen.add(fid)
                found.append({"course": c["name"], "course_id": c["id"], "file_id": fid, "name": name, "found_in": where})
    return found


@mcp.tool()
def upcoming(days: int = 14) -> list:
    """Deadlines and to-dos across all courses from today until `days` days ahead, soonest first."""
    today = date.today()
    items = get("/api/v1/planner/items", {"start_date": today.isoformat(), "end_date": (today + timedelta(days=days)).isoformat()})
    out = []
    for it in items:
        sub = it.get("submissions") or {}
        out.append({
            "course": it.get("context_name"),
            "type": it.get("plannable_type"),
            "title": (it.get("plannable") or {}).get("title"),
            "due": it.get("plannable_date"),
            "submitted": sub.get("submitted"),
            "graded": sub.get("graded"),
            "missing": sub.get("missing"),
        })
    return sorted(out, key=lambda x: x["due"] or "")


@mcp.tool()
def read_file(file_id: int | str, start_page: int = 1, as_images: bool = False):
    """Download a Canvas file and return its contents. Supports PDFs, PowerPoint (.pptx), Word (.docx) and plain-text files.

    Use this for ANY Canvas file, including PDF links found in page, syllabus or announcement text:
    pass the link as-is (e.g. https://canvas.uva.nl/courses/1/files/123?verifier=...&wrap=1) or just the id.
    PDFs with text come back as text per page. Scanned or handwritten PDFs come back as page images
    (10 per call, from start_page) so you can read them visually.
    as_images=True: always return page images. Use it for math, formulas, graphs or tables: text
    extraction loses fractions, exponents and layout (e.g. f(x) = (2x+3)/(3-6x) comes out as "𝑓𝑓(𝑥𝑥) = 2𝑥𝑥 + 3 3 − 6𝑥𝑥").
    """
    f, name = file_info(file_id, MAX_FILE_BYTES)
    data = download(f["url"])
    ctype = f.get("content-type", "")
    if ctype == "application/pdf" or data[:5] == b"%PDF-":
        return read_pdf(name, data, start_page, as_images)
    if ctype.startswith("text/"):
        return f"# {name}\n\n{data.decode('utf-8', 'replace')}"
    if "presentationml" in ctype or "wordprocessingml" in ctype or name.lower().endswith((".pptx", ".docx")):
        return read_office(name, data)
    raise RuntimeError(f"{name} is {ctype or 'an unknown type'}; read_file reads PDF, .pptx, .docx and text files. Use save_file to download it instead.")


@mcp.tool()
def save_file(file_id: int | str | list[int | str], folder: str = "") -> str:
    """Save Canvas files of any type (lecture slides, readers, .pptx, .zip) to ~/Downloads/Canvas/<folder>/ on the user's Mac.

    Use when the user asks to download files rather than to read them. file_id: one id from find_files or any
    Canvas file link, or a list of them to save several at once (e.g. "all week 3 slides": find_files, then one
    save_file call with every id from the same course). folder: one subfolder name, normally the course name.
    Files up to 500 MB. A file already saved with the same size is not downloaded again; others are never overwritten.
    """
    if not isinstance(file_id, list):
        return save_one(file_id, folder)
    out = []
    for fid in file_id:
        try:
            out.append(save_one(fid, folder))
        except Exception as e:  # one locked or broken file shouldn't stop the rest
            out.append(f"Failed {fid}: {e}")
    return "\n".join(out)


def save_one(file_id: int | str, folder: str) -> str:
    f, name = file_info(file_id, MAX_SAVE_BYTES)
    path, saved = save_path(folder, name, f.get("size"))
    if saved:
        return f"Already saved: {path}"
    # shortcut: holds the whole file in memory (fine up to 500 MB); stream to disk if bigger files are needed
    data = download(f["url"], MAX_SAVE_BYTES)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "xb") as out:  # "x": fail rather than overwrite a file that appeared meanwhile
        out.write(data)
    return f"Saved {name} ({len(data) / 2**20:.1f} MB) to {path}"


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        assert check_path("/api/v1/courses") == "/api/v1/courses"
        for bad in ("https://evil.example/api/v1/x", "/api/v1/../../x", "/login", "//evil.example/api/v1/"):
            try:
                check_path(bad)
                raise AssertionError(f"accepted {bad}")
            except ValueError:
                pass
        assert next_link('<https://a/api/v1/x?page=2>; rel="next", <https://a/api/v1/x?page=9>; rel="last"') == "https://a/api/v1/x?page=2"
        assert next_link('<https://a/x?page=9>; rel="last"') is None and next_link(None) is None
        assert is_canvas_url(BASE + "/files/1/download?verifier=x")
        assert not is_canvas_url("https://evil.example/files/1") and not is_canvas_url("http://" + urlparse(BASE).netloc + "/x")
        assert is_storage_url("https://a1-2.cluster215.canvas-user-content.com/x")
        for bad in ("https://canvas-user-content.com.evil.example/x", "https://evilcanvas-user-content.com/x", "http://a.canvas-user-content.com/x"):
            assert not is_storage_url(bad), bad
        got = html_to_text('<h2>Week&nbsp;5</h2><p>Read <a href="/courses/1/files/42">slides</a></p><ul><li>a</li><li>b</li></ul><script>x()</script><p></p>')
        assert got == "Week 5\n\nRead slides (/courses/1/files/42)\n\n• a\n\n• b", repr(got)
        assert clean_html([{"body": "<p>x</p>", "title": "<p>keep</p>"}]) == [{"body": "x", "title": "<p>keep</p>"}]
        blank = pdfium.PdfDocument.new()
        for _ in range(12):
            blank.new_page(842, 595)
        buf = io.BytesIO()
        blank.save(buf)
        out = read_pdf("blank.pdf", buf.getvalue(), 1)
        assert sum(isinstance(x, Image) for x in out) == 10 and "start_page=11" in out[0], out[0]
        assert out[2].data[:2] == b"\xff\xd8"  # JPEG
        assert sum(isinstance(x, Image) for x in read_pdf("blank.pdf", buf.getvalue(), 11)) == 2
        assert "past the last page" in read_pdf("blank.pdf", buf.getvalue(), 13)[0]
        assert file_id_from(42) == 42 and file_id_from(" 42 ") == 42
        assert file_id_from("https://canvas.uva.nl/courses/62843/files/16208228?verifier=x&wrap=1") == 16208228
        assert file_id_from("/api/v1/files/7") == 7
        for bad in ("abc", "https://canvas.uva.nl/courses/1"):
            try:
                file_id_from(bad)
                raise AssertionError(f"accepted {bad}")
            except ValueError:
                pass
        for bad in ("../../etc/passwd", "..", "/abs", "a\\b", ".hidden"):
            got = safe_name(bad)
            assert "/" not in got and "\\" not in got and not got.startswith("."), (bad, got)
        assert safe_name("") == "file" and safe_name("Week 1: intro.pdf") == "Week 1_ intro.pdf"
        import tempfile
        SAVE_DIR = tempfile.mkdtemp()
        assert save_path("", "a.pdf", 3) == (os.path.join(SAVE_DIR, "a.pdf"), False)
        assert save_path("../x", "a.pdf", 3)[0].startswith(os.path.join(SAVE_DIR, "_x"))
        with open(os.path.join(SAVE_DIR, "a.pdf"), "wb") as fh:
            fh.write(b"abc")
        assert save_path("", "a.pdf", 3) == (os.path.join(SAVE_DIR, "a.pdf"), True)
        assert save_path("", "a.pdf", 5) == (os.path.join(SAVE_DIR, "a (2).pdf"), False)

        # .pptx: slide2.xml comes first in presentation.xml, so it must come out as slide 1
        A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
        slide = lambda *ps: f'<p:sld xmlns:p="p" {A}>' + "".join(f"<a:p><a:r><a:t>{x}</a:t></a:r><a:r><a:t>!</a:t></a:r></a:p>" for x in ps) + "</p:sld>"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("ppt/presentation.xml", f'<p:presentation xmlns:p="p" {R}><p:sldIdLst><p:sldId r:id="rB"/><p:sldId r:id="rA"/></p:sldIdLst></p:presentation>')
            z.writestr("ppt/_rels/presentation.xml.rels", '<Relationships xmlns="r"><Relationship Id="rA" Target="slides/slide1.xml"/><Relationship Id="rB" Target="/ppt/slides/slide2.xml"/></Relationships>')
            z.writestr("ppt/slides/slide1.xml", slide("Second", "x"))
            z.writestr("ppt/slides/slide2.xml", slide("First"))
        got = read_office("d.pptx", buf.getvalue())
        assert got == "# d.pptx\n\n--- slide 1 ---\nFirst!\n\n--- slide 2 ---\nSecond!\nx!", repr(got)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="w"><w:body><w:p><w:r><w:t>Hi</w:t></w:r></w:p><w:p/><w:p><w:r><w:t>there</w:t></w:r></w:p></w:body></w:document>')
        assert read_office("d.docx", buf.getvalue()) == "# d.docx\n\nHi\n\nthere"

        # course_files tracks the section header; find_files matches it and lists each file once
        fake = {"/api/v1/courses/1/modules": [{"name": "Week 3", "items": [
            {"type": "SubHeader", "title": "Lecture 5: Cash"}, {"type": "File", "title": "sheets.pdf", "content_id": 7},
            {"type": "File", "title": "sheets.pdf", "content_id": 7}, {"type": "File", "title": "other.pdf", "content_id": 8}]}]}
        get = lambda path, params=None: fake.get(path, [])
        list_courses = lambda: [{"id": 1, "name": "C"}]
        assert list(course_files(1))[0] == ("module: Week 3 > Lecture 5: Cash", "sheets.pdf", 7)
        hits = find_files("week 3 lecture 5 sheets")
        assert [h["file_id"] for h in hits] == [7], hits
        assert [h["file_id"] for h in find_files("")] == [7, 8]
        fake["/api/v1/courses/1/modules"].append({"name": "Week 7", "items": [{"type": "File", "title": "Lecture_13 2025.pdf", "content_id": 9}]})
        _file_cache.clear()
        assert [h["file_id"] for h in find_files("week 3 lect")] == [7, 8]
        assert [h["file_id"] for h in find_files("3")] == [7, 8]  # not "13", not "2025"
        assert [h["file_id"] for h in find_files("lecture 13")] == [9]
        assert find_files("2") == [] and [h["file_id"] for h in find_files("2025")] == [9]  # "2" isn't "2025"
        import pyexpat
        assert pyexpat.version_info >= (2, 4, 1), pyexpat.EXPAT_VERSION  # expat blocks billion-laughs XML from 2.4.1
        print("selftest ok", pyexpat.EXPAT_VERSION)
    else:
        mcp.run()
