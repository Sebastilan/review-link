#!/usr/bin/env python3
"""离线自检:本机回环起服务端,技能全流程走一遍
不联网、不花钱、不碰你的服务器:临时目录里起一份服务端(127.0.0.1 随机端口),
把 html/md/txt/csv/docx/pptx 各出一次链接 → 模拟手机提交 → 取意见写 审阅意见.md →
出第 2 版旧链接作废 → 钥匙错、口令错、超大请求被拒 → 过期清理。全过打印 selftest OK,rc=0。
用法:python3 test/selftest.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
import review_server  # noqa: E402

TEST_KEY = "selftest-" + "x" * 24
fails = []


def check(name, ok, detail=""):
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok else "  " + str(detail)[:300]))
    if not ok:
        fails.append(name)


def http(method, url, body=None, headers=None):
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


def docx(path):
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    doc = ('<?xml version="1.0" encoding="UTF-8"?><w:document %s><w:body>'
           '<w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>组会通知</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>周五下午三点在 </w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>302 会议室</w:t></w:r><w:r><w:t> 开组会。</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>请</w:t></w:r><w:del><w:r><w:delText>不要</w:delText></w:r></w:del><w:r><w:t>带电脑。</w:t></w:r></w:p>'
           '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>时间</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>主讲</w:t></w:r></w:p></w:tc></w:tr>'
           '<w:tr><w:tc><w:p><w:r><w:t>15:00</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>甲</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
           '</w:body></w:document>') % W
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", doc)


def pptx(path):
    ns = ('xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
    rel = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ppt/presentation.xml", '<p:presentation %s><p:sldIdLst><p:sldId id="256" r:id="rId2"/>'
                   '<p:sldId id="257" r:id="rId1"/></p:sldIdLst></p:presentation>' % ns)
        z.writestr("ppt/_rels/presentation.xml.rels", rel % (
            '<Relationship Id="rId1" Target="slides/slide2.xml" Type="x"/><Relationship Id="rId2" Target="slides/slide1.xml" Type="x"/>'))
        for i, t in ((1, "开场:为什么要做审阅链接"), (2, "第二页:怎么部署")):
            z.writestr("ppt/slides/slide%d.xml" % i, '<p:sld %s><p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>%s</a:t>'
                       '</a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>' % (ns, t))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="review-link-selftest-"))
    srv = review_server.build(TEST_KEY, tmp / "data", ttl_days=7, host="127.0.0.1", port=0, log=False)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith("REVIEW_")}
    env.update(REVIEW_URL=base, REVIEW_SECRET=TEST_KEY, REVIEW_HOME=str(tmp / "home"), PYTHONDONTWRITEBYTECODE="1")
    cli = [sys.executable, str(ROOT / "skill" / "review_link.py")]
    work = tmp / "work"
    work.mkdir()

    def run(*a):
        r = subprocess.run(cli + list(a), cwd=str(work), env=env, capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    print("服务端:" + base)
    check("健康检查", http("GET", base + "/healthz")[0] == 200)

    (work / "稿.html").write_text("<html><head><title>稿</title></head><body><h1>标题</h1><p>第一段。</p></body></html>", encoding="utf-8")
    (work / "稿.md").write_text("# 读书会\n\n时间:周三晚上。\n\n- 带书\n- 带笔\n\n| 项 | 人 |\n|---|---|\n| 主持 | 乙 |\n", encoding="utf-8")
    (work / "稿.txt").write_text("第一行\n第二行\n\n另一段\n", encoding="utf-8")
    (work / "稿.csv").write_text("姓名,组\n丙,一组\n", encoding="utf-8")
    docx(work / "稿.docx")
    pptx(work / "稿.pptx")
    expect = {"稿.html": ("第一段。", None), "稿.md": ("时间:周三晚上。", "第3行"), "稿.txt": ("另一段", "第4行"),
              "稿.csv": ("丙", "第2行"), "稿.docx": ("302 会议室", "第2段"), "稿.pptx": ("怎么部署", "第2页第1段")}
    for name, (text, slot) in expect.items():
        rc, out = run("出链接", str(work / name))
        m = re.search(r"(http://\S+/r/([0-9a-f]{32}))", out)
        check("%s 出链接" % name, rc == 0 and m, out)
        if not m:
            continue
        url, tok = m.group(1), m.group(2)
        code, page = http("GET", url)
        check("%s 页面能打开、带批注层、有原文" % name, code == 200 and 'id="rl-js"' in page and text in page, code)
        check("%s 页面里没有钥匙" % name, TEST_KEY not in page)
        if slot:
            check("%s 锚点 %s" % (name, slot), 'data-slot="%s"' % slot in page, re.findall(r'data-slot="[^"]+"', page)[:8])
        if name == "稿.docx":
            check("docx 删除修订不显示", "不要" not in page and "请带电脑。" in page)
        if name == "稿.pptx":
            check("pptx 按演示顺序", page.index("开场") < page.index("怎么部署"))
        key = slot or "第2块"
        body = json.dumps({"comments": {key: "改成%s(意见)" % name}, "quotes": {key: text}}).encode()
        code, _ = http("POST", base + "/c/" + tok, body, {"Content-Type": "application/json"})
        check("%s 模拟手机提交" % name, code == 200)
        rc, out = run("取意见", str(work / name))
        fixed = (work / "审阅意见.md").read_text(encoding="utf-8")
        check("%s 取意见落 审阅意见.md" % name, rc == 0 and "原文:%s" % text in fixed and "改成%s" % name in fixed, out[-300:])
        check("%s 输出里带下一步(改原文件、出下一版)" % name, "这一轮还没完" in out and "出链接" in out)

    # 第 2 版:旧链接作废,旧意见进「之前已交过」
    f = str(work / "稿.md")
    old = json.loads((tmp / "home" / "links.json").read_text(encoding="utf-8"))[str(Path(f).resolve())]["token"]
    rc, out = run("出链接", f)
    check("第 2 版出链接", rc == 0 and "第2版" in out and "上一版链接已作废" in out and "600000" in out, out)
    code, page = http("GET", base + "/r/" + old)
    check("旧链接页显示已作废", code == 200 and "已作废" in page)
    code, _ = http("POST", base + "/c/" + old, b'{"comments":{"a":"b"}}', {"Content-Type": "application/json"})
    check("旧链接再提交被拒(410)", code == 410, code)
    rc, out = run("取意见", f)
    check("新版没意见时 取意见 rc=3", rc == 3, out)

    # 等意见:后台 1.5 秒后提交,等待应当拿到
    new = json.loads((tmp / "home" / "links.json").read_text(encoding="utf-8"))[str(Path(f).resolve())]["token"]

    def later():
        time.sleep(1.5)
        http("POST", base + "/c/" + new, json.dumps({"comments": {"第1行": "标题改短"}, "quotes": {"第1行": "读书会"}}).encode(),
             {"Content-Type": "application/json"})
    threading.Thread(target=later, daemon=True).start()
    t0 = time.time()
    rc, out = run("等意见", f, "20")
    check("等意见 收到后立刻返回", rc == 0 and "标题改短" in out and time.time() - t0 < 15, out[-300:])
    rc, out = run("等意见", f, "1")
    check("没新意见时让助手接着等", rc == 0 and "这一轮还没完" in out and "等意见" in out, out[-300:])

    # 拒绝:钥匙错、口令形状错、没登记的口令、超大页面
    tok = "a" * 32
    code, _ = http("PUT", base + "/api/pages/" + tok, b"<p>x</p>", {"Authorization": "Bearer wrong-key-wrong-key"})
    check("钥匙错上传被拒(401)", code == 401, code)
    code, _ = http("GET", base + "/api/pages/%s/comments" % old)
    check("没钥匙取批注被拒(401)", code == 401, code)
    check("口令形状不对 404", http("GET", base + "/r/../../etc/passwd")[0] == 404 and http("GET", base + "/r/ABC")[0] == 404)
    code, _ = http("POST", base + "/c/" + "b" * 32, b'{"comments":{"a":"b"}}', {"Content-Type": "application/json"})
    check("没登记的口令提交被拒(404)", code == 404, code)
    code, _ = http("POST", base + "/c/" + new, b"x" * (70 * 1024), {"Content-Type": "application/json"})
    check("超大提交被拒(413)", code == 413, code)
    code, _ = http("POST", base + "/c/" + new, b'{"comments":{}}', {"Content-Type": "application/json"})
    check("空意见被拒(400)", code == 400, code)

    # 作废全部、过期清理
    rc, out = run("作废", "全部")
    check("作废 全部", rc == 0 and "已作废" in out, out)
    srv.store.ttl = 0
    time.sleep(0.05)
    check("过期清理删掉旧页", srv.store.cleanup() >= 1 and http("GET", base + "/r/" + new)[0] == 404)
    rc, out = run("帮助")
    check("乱输参数给用法 rc=2", rc == 2 and "出链接" in out)

    srv.shutdown()
    print("\nselftest %s(%d 项失败)" % ("OK" if not fails else "FAIL", len(fails)))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
