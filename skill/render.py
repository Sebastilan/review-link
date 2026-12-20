"""把文件做成手机上可逐段批注的网页
支持 .html .htm .md .txt .csv .docx .pptx,只用 Python 标准库(Windows、macOS、Linux 都能跑)。
每个可批的块带 data-slot(如「第3段」「表1第2行」「第2页」),批注回来时助手靠它和原文定位。
Word/PPT 只取文字、表格和图片,不还原版式;要看版式请让助手另出一份 .html 再审。
"""
import base64
import csv
import html
import io
import mimetypes
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

HERE = Path(__file__).resolve().parent
KINDS = (".html", ".htm", ".md", ".markdown", ".txt", ".csv", ".docx", ".pptx")
esc = html.escape

PAGE_CSS = """
:root{color-scheme:light}
body{margin:0;background:#f6f7f9;color:#1f2328;font:17px/1.75 system-ui,-apple-system,"PingFang SC","Microsoft YaHei",sans-serif}
.rl-doc{max-width:860px;margin:0 auto;background:#fff;padding:18px 18px 40px;min-height:100vh;box-sizing:border-box;word-break:break-word}
.rl-doc h1{font-size:1.5em;line-height:1.35}.rl-doc h2{font-size:1.3em}.rl-doc h3{font-size:1.12em}
.rl-doc p,.rl-doc li{margin:.45em 0}
.rl-doc img{max-width:100%;height:auto}
.rl-doc table{border-collapse:collapse;width:100%;margin:.8em 0;font-size:.92em;display:block;overflow-x:auto}
.rl-doc td,.rl-doc th{border:1px solid #d0d7de;padding:6px 8px;vertical-align:top}
.rl-doc pre{background:#f6f8fa;padding:10px 12px;border-radius:8px;overflow-x:auto;font-size:.88em;white-space:pre-wrap}
.rl-doc code{background:#f6f8fa;padding:0 .25em;border-radius:4px}
.rl-doc blockquote{margin:.6em 0;padding:.2em 1em;border-left:4px solid #d0d7de;color:#57606a}
.rl-doc .rl-txt{white-space:pre-wrap}
.rl-doc .rl-slide{border:1px solid #d0d7de;border-radius:10px;padding:10px 14px;margin:14px 0}
.rl-doc .rl-slide-no{color:#8c959f;font-size:.85em;margin:0 0 4px}
.rl-doc .rl-meta{color:#8c959f;font-size:.85em;margin-bottom:12px}
"""


def layer():
    css = (HERE / "annotate.css").read_text(encoding="utf-8")
    js = (HERE / "annotate.js").read_text(encoding="utf-8").replace("</script", "<\\/script")
    return '<style id="rl-css">%s</style>' % css, '<script id="rl-js">%s</script>' % js


def page(title, body):
    css, js = layer()
    return ("<!doctype html><html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            "<meta name=\"robots\" content=\"noindex\"><title>%s</title><style>%s</style>%s</head>"
            "<body><main class=\"rl-doc\"><div class=\"rl-meta\">审阅:%s</div>%s</main>%s</body></html>"
            % (esc(title), PAGE_CSS, css, esc(title), body, js))


def data_uri(name, data):
    mt = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return "data:%s;base64,%s" % (mt, base64.b64encode(data).decode())


# ---------------- 网页:原样保留,内联本地资源,注入批注层 ----------------
def from_html(path):
    src = path.read_text(encoding="utf-8", errors="replace")
    base = path.parent

    def local(ref):
        if re.match(r"^(https?:|data:|//|#|mailto:|javascript:)", ref, re.I):
            return None
        p = (base / ref.split("?")[0].split("#")[0]).resolve()
        return p if p.is_file() else None

    def img(m):
        p = local(m.group(2))
        return m.group(1) + data_uri(p.name, p.read_bytes()) + m.group(3) if p else m.group(0)

    def css(m):
        p = local(m.group(1))
        return "<style>%s</style>" % p.read_text(encoding="utf-8", errors="replace") if p else m.group(0)

    def js(m):
        p = local(m.group(1))
        if not p:
            return m.group(0)
        return "<script>%s</script>" % p.read_text(encoding="utf-8", errors="replace").replace("</script", "<\\/script")

    src = re.sub(r'(<img\b[^>]*?\bsrc=["\'])([^"\']+)(["\'])', img, src, flags=re.I)
    src = re.sub(r'<link\b[^>]*?rel=["\']stylesheet["\'][^>]*?href=["\']([^"\']+)["\'][^>]*>', css, src, flags=re.I)
    src = re.sub(r'<script\b[^>]*?src=["\']([^"\']+)["\'][^>]*>\s*</script>', js, src, flags=re.I)
    c, j = layer()
    head = c
    if not re.search(r'<meta[^>]+name=["\']viewport', src, re.I):
        head = '<meta name="viewport" content="width=device-width,initial-scale=1">' + head
    src = re.sub(r"</head>", lambda _: head + "</head>", src, count=1, flags=re.I) if re.search(r"</head>", src, re.I) else head + src
    src = re.sub(r"</body>", lambda _: j + "</body>", src, count=1, flags=re.I) if re.search(r"</body>", src, re.I) else src + j
    return src


# ---------------- Markdown:常见写法够用,锚点 = 源文件行号 ----------------
def inline(s, base=None):
    s = esc(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)

    def image(m):
        alt, url = m.group(1), m.group(2)
        if base is not None and not re.match(r"^(https?:|data:)", url):
            p = (base / url).resolve()
            if p.is_file():
                url = data_uri(p.name, p.read_bytes())
        return '<img alt="%s" src="%s">' % (alt, url)

    s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", image, s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" target="_blank" rel="noreferrer">\1</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: "<b>%s</b>" % (m.group(1) or m.group(2)), s)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<i>\1</i>", s)
    s = re.sub(r"~~(.+?)~~", r"<s>\1</s>", s)
    return s


def lines_slot(a, b):
    return "第%d行" % a if a == b else "第%d-%d行" % (a, b)


def from_md(text, base=None):
    L = text.splitlines()
    out, i = [], 0
    while i < len(L):
        line = L[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        m = re.match(r"^(```|~~~)", s)
        if m:
            j = i + 1
            while j < len(L) and not L[j].strip().startswith(m.group(1)):
                j += 1
            out.append('<pre data-slot="%s">%s</pre>' % (lines_slot(i + 1, min(j + 1, len(L))), esc("\n".join(L[i + 1:j]))))
            i = j + 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*?)\s*#*$", s)
        if m:
            n = len(m.group(1))
            out.append('<h%d data-slot="%s">%s</h%d>' % (n, lines_slot(i + 1, i + 1), inline(m.group(2), base), n))
            i += 1
            continue
        if re.match(r"^(\*\s*\*\s*\*|-\s*-\s*-|_\s*_\s*_)[\s*_-]*$", s):
            out.append("<hr>")
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(L) and re.match(r"^\|?\s*:?-{2,}", L[i + 1].strip()):
            rows, j = [], i
            while j < len(L) and L[j].strip().startswith("|"):
                if j != i + 1:
                    cells = [c.strip() for c in L[j].strip().strip("|").split("|")]
                    tag = "th" if j == i else "td"
                    rows.append('<tr data-slot="%s">%s</tr>' % (lines_slot(j + 1, j + 1),
                                "".join("<%s>%s</%s>" % (tag, inline(c, base), tag) for c in cells)))
                j += 1
            out.append("<table>%s</table>" % "".join(rows))
            i = j
            continue
        if s.startswith(">"):
            j = i
            while j < len(L) and L[j].strip().startswith(">"):
                j += 1
            body = " ".join(x.strip()[1:].strip() for x in L[i:j])
            out.append('<blockquote data-slot="%s">%s</blockquote>' % (lines_slot(i + 1, j), inline(body, base)))
            i = j
            continue
        m = re.match(r"^\s*([-*+]|\d+[.)])\s+(.*)", line)
        if m:
            ordered = m.group(1)[0].isdigit()
            items, j = [], i
            while j < len(L):
                mm = re.match(r"^\s*([-*+]|\d+[.)])\s+(.*)", L[j])
                if not mm:
                    break
                items.append('<li data-slot="%s">%s</li>' % (lines_slot(j + 1, j + 1), inline(mm.group(2), base)))
                j += 1
            out.append("<%s>%s</%s>" % ("ol" if ordered else "ul", "".join(items), "ol" if ordered else "ul"))
            i = j
            continue
        j = i
        while (j < len(L) and L[j].strip() and not re.match(r"^(#{1,6}\s|```|~~~|>|\|)", L[j].strip())
               and not (j > i and re.match(r"^\s*([-*+]|\d+[.)])\s+", L[j]))):
            j += 1
        out.append('<p data-slot="%s">%s</p>' % (lines_slot(i + 1, j), inline(" ".join(x.strip() for x in L[i:j]), base)))
        i = j
    return "\n".join(out)


def from_txt(text):
    L = text.splitlines()
    out, i = [], 0
    while i < len(L):
        if not L[i].strip():
            i += 1
            continue
        j = i
        while j < len(L) and L[j].strip():
            j += 1
        out.append('<p class="rl-txt" data-slot="%s">%s</p>' % (lines_slot(i + 1, j), esc("\n".join(L[i:j]))))
        i = j
    return "\n".join(out)


def from_csv(text):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return ""
    out = ["<table>"]
    for i, r in enumerate(rows[:5000]):
        tag = "th" if i == 0 else "td"
        out.append('<tr data-slot="第%d行">%s</tr>' % (i + 1, "".join("<%s>%s</%s>" % (tag, esc(c), tag) for c in r)))
    out.append("</table>")
    return "".join(out)


# ---------------- Word / PPT:解压读 XML ----------------
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
P_ = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def rels(z, part):
    """part 的关系表:rId → 包内路径。"""
    d, f = posixpath.split(part)
    rp = posixpath.join(d, "_rels", f + ".rels")
    out = {}
    if rp in z.namelist():
        for r in ET.fromstring(z.read(rp)).iter(REL + "Relationship"):
            t = r.get("Target", "")
            if r.get("TargetMode") == "External":
                continue
            out[r.get("Id")] = posixpath.normpath(t.lstrip("/") if t.startswith("/") else posixpath.join(d, t))
    return out


def img_tag(z, rmap, rid):
    p = rmap.get(rid)
    if not p or p not in z.namelist() or not re.search(r"\.(png|jpe?g|gif|bmp|webp|svg)$", p, re.I):
        return ""
    return '<img src="%s">' % data_uri(p, z.read(p))


def w_runs(z, rmap, p):
    """一个 w:p 的内容:文字带粗斜体,换行、制表、图片;删除的修订不显示。"""
    out = []
    for r in p.iter():
        if r.tag != W + "r":
            continue
        rpr = r.find(W + "rPr")
        b = rpr is not None and rpr.find(W + "b") is not None and rpr.find(W + "b").get(W + "val") not in ("0", "false")
        it = rpr is not None and rpr.find(W + "i") is not None and rpr.find(W + "i").get(W + "val") not in ("0", "false")
        buf = []
        for c in r:
            if c.tag == W + "t":
                buf.append(esc(c.text or ""))
            elif c.tag == W + "tab":
                buf.append("&emsp;")
            elif c.tag in (W + "br", W + "cr"):
                buf.append("<br>")
            elif c.tag == W + "drawing":
                for bl in c.iter(A + "blip"):
                    buf.append(img_tag(z, rmap, bl.get(R + "embed")))
        s = "".join(buf)
        if s and b:
            s = "<b>%s</b>" % s
        if s and it:
            s = "<i>%s</i>" % s
        out.append(s)
    return "".join(out)


def strip_deleted(el):
    """去掉 w:del(删除修订),保留 w:ins。"""
    for parent in el.iter():
        for c in list(parent):
            if c.tag == W + "del":
                parent.remove(c)


def heading(p):
    ppr = p.find(W + "pPr")
    st = ppr.find(W + "pStyle") if ppr is not None else None
    v = (st.get(W + "val") if st is not None else "") or ""
    m = re.search(r"(?i)(heading|标题)\s*(\d)", v) or re.fullmatch(r"(\d)", v)
    if m:
        return min(int(m.groups()[-1]), 6)
    if re.search(r"(?i)^title$", v):
        return 1
    return 0


def from_docx(path):
    with zipfile.ZipFile(path) as z:
        doc = ET.fromstring(z.read("word/document.xml"))
        rmap = rels(z, "word/document.xml")
        body = doc.find(W + "body")
        strip_deleted(body)
        out, np, nt = [], 0, 0
        for el in body:
            if el.tag == W + "p":
                np += 1
                s = w_runs(z, rmap, el)
                if not re.sub(r"<br>|&emsp;|\s", "", s):
                    continue
                h = heading(el)
                ppr = el.find(W + "pPr")
                bullet = ppr is not None and ppr.find(W + "numPr") is not None
                tag = "h%d" % h if h else "p"
                out.append('<%s data-slot="第%d段">%s%s</%s>' % (tag, np, "• " if bullet and not h else "", s, tag))
            elif el.tag == W + "tbl":
                nt += 1
                rows = []
                for ri, tr in enumerate(el.findall(W + "tr"), 1):
                    cells = []
                    for tc in tr.findall(W + "tc"):
                        tcpr = tc.find(W + "tcPr")
                        span = tcpr.find(W + "gridSpan") if tcpr is not None else None
                        txt = "<br>".join(x for x in (w_runs(z, rmap, p) for p in tc.iter(W + "p")) if x)
                        cs = ' colspan="%s"' % span.get(W + "val") if span is not None else ""
                        cells.append("<td%s>%s</td>" % (cs, txt))
                    rows.append('<tr data-slot="表%d第%d行">%s</tr>' % (nt, ri, "".join(cells)))
                out.append("<table>%s</table>" % "".join(rows))
        return "\n".join(out)


def a_paras(z, rmap, root):
    """一个形状里的各段文字。"""
    out = []
    for p in root.iter(A + "p"):
        t = "".join(esc(x.text or "") for x in p.iter(A + "t"))
        if t.strip():
            out.append(t)
    return out


def from_pptx(path):
    with zipfile.ZipFile(path) as z:
        pres = "ppt/presentation.xml"
        prm = rels(z, pres)
        order = [prm.get(s.get(R + "id")) for s in ET.fromstring(z.read(pres)).iter(P_ + "sldId")]
        out = []
        for n, part in enumerate([o for o in order if o and o in z.namelist()], 1):
            root = ET.fromstring(z.read(part))
            rmap = rels(z, part)
            body, k = [], 0
            for sp in root.iter():
                if sp.tag == P_ + "sp":
                    for t in a_paras(z, rmap, sp):
                        k += 1
                        body.append('<p data-slot="第%d页第%d段">%s</p>' % (n, k, t))
                elif sp.tag == A + "tbl":
                    rows = []
                    for ri, tr in enumerate(sp.iter(A + "tr"), 1):
                        cells = "".join("<td>%s</td>" % "<br>".join(a_paras(z, rmap, tc)) for tc in tr.iter(A + "tc"))
                        rows.append('<tr data-slot="第%d页表格第%d行">%s</tr>' % (n, ri, cells))
                    body.append("<table>%s</table>" % "".join(rows))
                elif sp.tag == P_ + "pic":
                    for bl in sp.iter(A + "blip"):
                        tag = img_tag(z, rmap, bl.get(R + "embed"))
                        if tag:
                            body.append('<div data-slot="第%d页图片">%s</div>' % (n, tag))
            if not body:
                body.append('<p data-slot="第%d页">(这一页没有文字)</p>' % n)
            out.append('<section class="rl-slide"><div class="rl-slide-no">第 %d 页</div>%s</section>' % (n, "".join(body)))
        return "\n".join(out)


def render(path):
    """回 (整页 HTML, 一句说明)。不支持的格式抛 ValueError。"""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".html", ".htm"):
        return from_html(path), "网页原样,点任意段落批"
    if ext in (".md", ".markdown"):
        return page(path.name, from_md(path.read_text(encoding="utf-8", errors="replace"), path.parent)), "按段批,位置是源文件行号"
    if ext == ".txt":
        return page(path.name, from_txt(path.read_text(encoding="utf-8", errors="replace"))), "按段批,位置是行号"
    if ext == ".csv":
        return page(path.name, from_csv(path.read_text(encoding="utf-8-sig", errors="replace"))), "按行批"
    if ext == ".docx":
        return page(path.name, from_docx(path)), "Word 取文字、表格和图片,不还原版式"
    if ext == ".pptx":
        return page(path.name, from_pptx(path)), "PPT 按页取文字、表格和图片,不还原版式"
    raise ValueError("只支持 %s;.pdf/.doc/.ppt/.xlsx 请先让助手另存为 .docx、.html 或 .md" % " ".join(KINDS))
