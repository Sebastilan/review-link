#!/usr/bin/env python3
"""审阅链接服务端:存审阅页、收手机批注、给助手取回
跑在你自己的服务器上,前面由 Caddy 用你的域名加 HTTPS。只用 Python 标准库。

公开(手机浏览器用,不要钥匙):
  GET  /r/<口令>          审阅页
  POST /c/<口令>          提交批注 {"comments":{位置:意见}, "quotes":{位置:原文}}
  GET  /healthz           活着没
管理(电脑上的技能用,请求头 Authorization: Bearer <REVIEW_SECRET>):
  PUT    /api/pages/<口令>           上传或替换审阅页(请求体就是整页 HTML)
  GET    /api/pages/<口令>/comments  取这页收到的全部批注
  DELETE /api/pages/<口令>           作废:页面换成「已作废」,之后的提交被拒
<口令> 是 32 位小写十六进制,由技能随机生成,猜不到。

配置全走环境变量(装机脚本写在 /etc/review-link/env):
  REVIEW_SECRET    必填,至少 16 个字符;技能那边填同一个
  REVIEW_HOST      监听地址,默认 127.0.0.1(只让本机的 Caddy 连)
  REVIEW_PORT      监听端口,默认 8787
  REVIEW_DATA_DIR  数据目录,默认本文件旁边的 data/
  REVIEW_TTL_DAYS  页面与批注保留天数,默认 7
"""
import hmac
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = 1
TOKEN = r"([0-9a-f]{32})"
MAX_PAGE = 40 * 1024 * 1024        # 整页上限(docx 里的图片会内联进页面)
MAX_COMMENT = 64 * 1024            # 一次提交上限:人手打的字,够用
MAX_SUBMITS = 300                  # 每页最多收这么多次提交,防被刷
VOID_HTML = ("<!doctype html><html lang=zh><head><meta charset=utf-8>"
             "<meta name=viewport content='width=device-width,initial-scale=1'><title>链接已作废</title></head>"
             "<body style='font:16px/1.7 system-ui,sans-serif;padding:40px 20px;text-align:center;color:#475569'>"
             "<h2 style='color:#1f2328'>这个审阅链接已作废</h2><p>文件可能已经出了新版本,请用最新的链接。</p></body></html>")


class Store:
    """页面、作废标记、批注都落在数据目录;一页一组文件,删页即删目录项。"""

    def __init__(self, root, ttl_days):
        self.root = Path(root)
        self.ttl = ttl_days * 86400
        self.lock = threading.Lock()
        for d in ("pages", "meta", "comments"):
            (self.root / d).mkdir(parents=True, exist_ok=True)

    def _p(self, kind, token, ext):
        return self.root / kind / (token + ext)

    def meta(self, token):
        try:
            return json.loads(self._p("meta", token, ".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _write(self, path, data):
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)

    def put(self, token, html):
        with self.lock:
            old = self.meta(token) or {}
            if old.get("void"):
                return False
            self._write(self._p("pages", token, ".html"), html)
            m = {"ts": old.get("ts") or time.time(), "updated": time.time(), "void": False, "submits": old.get("submits", 0)}
            self._write(self._p("meta", token, ".json"), json.dumps(m).encode())
            return True

    def page(self, token):
        m = self.meta(token)
        if not m:
            return None
        if m.get("void"):
            return VOID_HTML.encode()
        try:
            return self._p("pages", token, ".html").read_bytes()
        except OSError:
            return None

    def void(self, token):
        with self.lock:
            m = self.meta(token)
            if not m:
                return False
            m["void"] = True
            self._write(self._p("meta", token, ".json"), json.dumps(m).encode())
            try:
                self._p("pages", token, ".html").unlink()
            except OSError:
                pass
            return True

    def submit(self, token, comments, quotes):
        with self.lock:
            m = self.meta(token)
            if not m:
                return 404, "链接不存在或已过期"
            if m.get("void"):
                return 410, "这个链接已作废,请用最新的链接"
            if m.get("submits", 0) >= MAX_SUBMITS:
                return 429, "这一页提交次数太多了"
            entry = {"ts": time.time(), "comments": comments}
            if quotes:
                entry["quotes"] = quotes
            with open(self._p("comments", token, ".jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            m["submits"] = m.get("submits", 0) + 1
            self._write(self._p("meta", token, ".json"), json.dumps(m).encode())
            return 200, ""

    def comments(self, token):
        out = []
        try:
            with open(self._p("comments", token, ".jsonl"), encoding="utf-8") as f:
                for line in f:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
        except OSError:
            pass
        return out

    def cleanup(self):
        """删掉超过保留天数的页面、标记和批注。"""
        now, n = time.time(), 0
        with self.lock:
            for mf in (self.root / "meta").glob("*.json"):
                try:
                    ts = json.loads(mf.read_text(encoding="utf-8")).get("ts", 0)
                except (OSError, ValueError):
                    ts = 0
                if now - ts > self.ttl:
                    t = mf.stem
                    for p in (self._p("pages", t, ".html"), self._p("comments", t, ".jsonl"), mf):
                        try:
                            p.unlink()
                        except OSError:
                            pass
                    n += 1
        return n


def clean_map(d, cap_key=200, cap_val=2000):
    out = {}
    if not isinstance(d, dict):
        return out
    for k, v in list(d.items())[:500]:
        k, v = str(k).strip()[:cap_key], str(v).strip()[:cap_val]
        if k and v:
            out[k] = v
    return out


def make_handler(store, secret, log=True):
    class H(BaseHTTPRequestHandler):
        server_version = "review-link/%d" % VERSION
        protocol_version = "HTTP/1.1"

        # ---- 回包 ----
        def _send(self, code, body, ctype, extra=()):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")       # 口令在网址里,不随外链泄出
            self.send_header("X-Robots-Tag", "noindex, nofollow")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, code, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8",
                       [("Cache-Control", "no-store")])

        def _err(self, code, msg):
            self._json(code, {"ok": False, "error": msg})

        def _authed(self):
            got = self.headers.get("Authorization") or ""
            want = "Bearer " + secret
            return hmac.compare_digest(got.encode(), want.encode())

        def _body(self, cap):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = -1
            if n < 0 or n > cap:
                self._err(413, "内容太大")
                self.close_connection = True
                return None
            return self.rfile.read(n) if n else b""

        def _path(self):
            return self.path.split("?", 1)[0].split("#", 1)[0]

        # ---- 路由 ----
        def do_GET(self):
            p = self._path()
            if p == "/healthz":
                return self._json(200, {"ok": True, "name": "review-link", "version": VERSION})
            m = re.fullmatch("/r/" + TOKEN, p)
            if m:
                page = store.page(m.group(1))
                if page is None:
                    return self._send(404, "链接不存在或已过期".encode(), "text/plain; charset=utf-8")
                return self._send(200, page, "text/html; charset=utf-8", [("Cache-Control", "no-cache")])
            m = re.fullmatch("/api/pages/" + TOKEN + "/comments", p)
            if m:
                if not self._authed():
                    return self._err(401, "钥匙不对")
                if store.meta(m.group(1)) is None:
                    return self._err(404, "没有这一页(可能已过期)")
                return self._json(200, {"ok": True, "void": bool(store.meta(m.group(1)).get("void")),
                                        "items": store.comments(m.group(1))})
            if p == "/api/ping":
                return self._json(200, {"ok": True}) if self._authed() else self._err(401, "钥匙不对")
            self._send(404, b"404", "text/plain; charset=utf-8")

        do_HEAD = do_GET

        def do_POST(self):
            m = re.fullmatch("/c/" + TOKEN, self._path())
            if not m:
                return self._err(404, "地址不对")
            raw = self._body(MAX_COMMENT)
            if raw is None:
                return
            try:
                body = json.loads(raw.decode("utf-8", "replace") or "{}")
            except ValueError:
                return self._err(400, "格式不对")
            comments = clean_map(body.get("comments"))
            if not comments:
                return self._err(400, "没有写意见")
            quotes = {k: v for k, v in clean_map(body.get("quotes"), cap_val=400).items() if k in comments}
            code, msg = store.submit(m.group(1), comments, quotes)
            if code != 200:
                return self._err(code, msg)
            self._json(200, {"ok": True, "n": len(comments)})

        def do_PUT(self):
            m = re.fullmatch("/api/pages/" + TOKEN, self._path())
            if not m:
                return self._err(404, "地址不对")
            if not self._authed():
                self.close_connection = True
                return self._err(401, "钥匙不对")
            raw = self._body(MAX_PAGE)
            if raw is None:
                return
            if not raw:
                return self._err(400, "页面是空的")
            if not store.put(m.group(1), raw):
                return self._err(410, "这个口令已作废,换一个")
            self._json(200, {"ok": True})

        def do_DELETE(self):
            m = re.fullmatch("/api/pages/" + TOKEN, self._path())
            if not m:
                return self._err(404, "地址不对")
            if not self._authed():
                return self._err(401, "钥匙不对")
            self._json(200, {"ok": True, "found": store.void(m.group(1))})

        def log_message(self, fmt, *a):
            # 只记方法与状态,不记网址(网址里有口令)
            if log and len(a) >= 2 and str(a[1]).isdigit():
                sys.stderr.write("%s %s %s\n" % (time.strftime("%m-%d %H:%M:%S"), self.command, a[1]))

    return H


def build(secret, data_dir, ttl_days=7, host="127.0.0.1", port=8787, log=True):
    """造服务(不启动);自测脚本也用它在本机回环上起一份。"""
    if len(secret or "") < 16:
        raise SystemExit("REVIEW_SECRET 没设或太短(至少 16 个字符)")
    store = Store(data_dir, ttl_days)
    srv = ThreadingHTTPServer((host, port), make_handler(store, secret, log))
    srv.daemon_threads = True
    srv.store = store
    return srv


def main():
    env = os.environ
    srv = build(env.get("REVIEW_SECRET", ""), env.get("REVIEW_DATA_DIR") or Path(__file__).resolve().parent / "data",
                float(env.get("REVIEW_TTL_DAYS") or 7), env.get("REVIEW_HOST") or "127.0.0.1",
                int(env.get("REVIEW_PORT") or 8787))

    def sweep():
        while True:
            try:
                srv.store.cleanup()
            except Exception as e:  # 清理失败不影响服务
                sys.stderr.write("清理失败:%s\n" % type(e).__name__)
            time.sleep(3600)

    threading.Thread(target=sweep, daemon=True).start()
    h, p = srv.server_address[:2]
    print("review-link 服务已启动:%s:%d,数据在 %s" % (h, p, srv.store.root), flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
