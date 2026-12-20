#!/usr/bin/env python3
"""出手机可批的审阅链接,把意见取回工作目录
用法(WorkBuddy 等助手在电脑上跑;只用 Python 标准库):
  review_link.py 设置 <https://你的域名> <钥匙>   第一次用:记下服务器地址和钥匙,并马上自测
  review_link.py 自测                            连自己的服务器走一遍:出页→模拟手机提交→取回→作废
  review_link.py 出链接 <文件>                   .html .htm .md .txt .csv .docx .pptx
  review_link.py 等意见 <文件> [秒数]             单次默认 540 秒,同一版累计等满 18 分钟为止;有新意见就写文件并返回
  review_link.py 取意见 <文件>                   不等,有多少取多少
  review_link.py 作废 <文件|全部>                链接页换成「已作废」,之后提交被拒
英文别名:setup / test / link / wait / get / void。
意见落在 <工作目录>/审阅意见.md(每次覆盖);工作目录 = 出链接时的当前目录(文件不在其下时取文件所在目录)。
配置:环境变量 REVIEW_URL、REVIEW_SECRET 优先;没设就读 ~/.review-link/config.env(设置 命令写的)。
状态目录 REVIEW_HOME,默认 ~/.review-link。
"""
import json
import os
import secrets
import shlex
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import render  # noqa: E402  同目录:文件 → 可批注网页

FIXED = "审阅意见.md"
WAIT_ONE = 540      # 单次等待秒数;助手的命令工具多半最长 600 秒
WAIT_TOTAL = 1080   # 同一版累计最多等 18 分钟,到点才让用户「批完说一声」


def home():
    return Path(os.environ.get("REVIEW_HOME") or Path.home() / ".review-link")


def config():
    """回 (网址, 钥匙);环境变量优先,其次 config.env。"""
    cfg = {}
    f = home() / "config.env"
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"):
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    url = os.environ.get("REVIEW_URL") or cfg.get("REVIEW_URL") or ""
    key = os.environ.get("REVIEW_SECRET") or cfg.get("REVIEW_SECRET") or ""
    return url.rstrip("/"), key


def need_config():
    url, key = config()
    if not url or not key:
        sys.exit("失败: 还没设置服务器。先跑:%s 设置 https://你的域名 你的钥匙\n"
                 "(钥匙在服务器上装好时打印过;忘了就在服务器上跑 sudo grep REVIEW_SECRET /etc/review-link/env)" % me())
    return url, key


class ApiError(Exception):
    pass


def call(method, path, body=None, auth=True, timeout=60, ctype="application/json"):
    url, key = config()
    req = urllib.request.Request(url + path, data=body, method=method)
    if body is not None:
        req.add_header("Content-Type", ctype)
    if auth:
        req.add_header("Authorization", "Bearer " + key)
    req.add_header("User-Agent", "review-link-skill/1")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            d = json.loads(e.read().decode("utf-8") or "{}")
        except ValueError:
            d = {}
        return e.code, d
    except (urllib.error.URLError, OSError) as e:
        raise ApiError(explain(e))


def explain(e):
    s = str(getattr(e, "reason", e))
    url = config()[0]
    if "CERTIFICATE" in s.upper():
        return "连 %s 时证书不对(%s)。刚装好的话等 1-2 分钟让 Caddy 拿到证书再试;一直这样就是域名没指到你的服务器。" % (url, s)
    if "SSL" in s.upper():
        return "连 %s 时加密握手失败(%s)。多半是域名没指到你的服务器,或服务器上 Caddy 没在跑(服务器上 sudo systemctl status caddy)。" % (url, s)
    if "Name or service not known" in s or "getaddrinfo" in s or "nodename" in s:
        return "找不到 %s 这个域名(%s)。检查域名解析里有没有加这条记录,刚加的等几分钟。" % (url, s)
    return "连不上 %s(%s)。检查:服务器开着没、云服务器安全组放行 80 和 443 没、服务在跑没(服务器上 sudo systemctl status review-link)。" % (url, s)


# ---------------- 状态:每个文件当前是第几版、哪个口令 ----------------
def state_file():
    return home() / "links.json"


def load():
    try:
        return json.loads(state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(st):
    f = state_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def workdir(path):
    cwd = Path.cwd().resolve()
    ok = cwd not in (Path(cwd.anchor), Path.home().resolve()) and cwd in path.parents
    return cwd if ok else path.parent


def q(s):
    s = str(s)
    return '"%s"' % s if os.name == "nt" else shlex.quote(s)


def me():
    return "%s %s" % (q(sys.executable or "python3"), q(Path(__file__).resolve()))


def cmd(verb, path):
    return "%s %s %s" % (me(), verb, q(path))


def wait_step(path):
    return ("用执行命令的工具跑下面这条,超时参数(timeout)必须填 600000 毫秒(它会一直等到用户提交,几分钟没输出是正常的):\n   %s"
            % cmd("等意见", path))


# ---------------- 命令 ----------------
def cmd_setup(url, key):
    url = url.strip().rstrip("/")
    if not url.startswith(("https://", "http://")):
        url = "https://" + url
    if len(key.strip()) < 16:
        sys.exit("失败: 钥匙太短,应该是服务器装好时打印的那一长串")
    home().mkdir(parents=True, exist_ok=True)
    f = home() / "config.env"
    f.write_text("REVIEW_URL=%s\nREVIEW_SECRET=%s\n" % (url, key.strip()), encoding="utf-8")
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass
    print("已记下:%s(钥匙存在 %s)。下面马上自测一遍。\n" % (url, f))
    return cmd_selftest()


def cmd_selftest():
    url, _ = need_config()
    steps = []

    def step(name, ok, why=""):
        steps.append(ok)
        print(("✓ " if ok else "✗ ") + name + ("" if ok else ":" + why))
        if not ok:
            print("\n自测没通过。照上面那句修好再跑:%s 自测" % me())
            sys.exit(1)

    try:
        code, d = call("GET", "/healthz", auth=False, timeout=20)
        step("连上服务器 %s" % url, code == 200 and d.get("name") == "review-link",
             "服务器回了 %s,不是审阅服务。检查 Caddy 配置里的端口是不是 8787" % code)
        code, d = call("GET", "/api/ping", timeout=20)
        step("钥匙对得上", code == 200, "钥匙不对。重新跑 设置,钥匙照服务器上 /etc/review-link/env 里的 REVIEW_SECRET 抄")
        tok = secrets.token_hex(16)
        html = render.page("自测页", '<p data-slot="第1段">这是一页自测用的文字。</p>')
        code, d = call("PUT", "/api/pages/" + tok, html.encode("utf-8"), ctype="text/html; charset=utf-8")
        step("上传审阅页", code == 200, "服务器回 %s %s" % (code, d.get("error", "")))
        try:
            with urllib.request.urlopen(url + "/r/" + tok, timeout=20) as r:
                got = r.read().decode("utf-8")
        except (urllib.error.URLError, OSError) as e:
            got = ""
            print("  (%s)" % explain(e))
        step("手机能打开链接(公开地址)", "rl-js" in got, "页面打不开或内容不对")
        body = json.dumps({"comments": {"第1段": "自测意见"}, "quotes": {"第1段": "这是一页自测用的文字。"}}).encode()
        code, d = call("POST", "/c/" + tok, body, auth=False)
        step("模拟手机提交批注", code == 200 and d.get("ok"), "服务器回 %s %s" % (code, d.get("error", "")))
        code, d = call("GET", "/api/pages/%s/comments" % tok)
        items = d.get("items") or []
        step("取回批注", code == 200 and items and items[-1]["comments"].get("第1段") == "自测意见", "取回的内容不对")
        code, d = call("DELETE", "/api/pages/" + tok)
        code2, _ = call("POST", "/c/" + tok, body, auth=False)
        step("作废后再提交被拒", code == 200 and code2 == 410, "作废没生效(%s/%s)" % (code, code2))
    except ApiError as e:
        step("连上服务器 %s" % url, False, str(e))
    print("\n全部通过:可以在 WorkBuddy 里用了。")
    return 0


def cmd_link(arg):
    need_config()
    path = Path(arg).expanduser().resolve()
    if not path.is_file():
        sys.exit("失败: 文件不存在:%s" % path)
    try:
        html, note = render.render(path)
    except ValueError as e:
        sys.exit("失败: %s" % e)
    except Exception as e:
        sys.exit("失败: 读不了这个文件(%s: %s)。文件可能坏了,或不是标准的新格式" % (type(e).__name__, e))
    st = load()
    prev = st.get(str(path))
    ver = (prev or {}).get("ver", 0) + 1
    tok = secrets.token_hex(16)
    try:
        code, d = call("PUT", "/api/pages/" + tok, html.encode("utf-8"), timeout=180, ctype="text/html; charset=utf-8")
    except ApiError as e:
        sys.exit("失败: " + str(e))
    if code != 200:
        sys.exit("失败: 服务器没收下页面(%s %s)%s" % (code, d.get("error", ""), ",钥匙不对就重新 设置" if code == 401 else ""))
    if prev:
        try:
            call("DELETE", "/api/pages/" + prev["token"], timeout=20)
        except ApiError:
            pass
    url = config()[0] + "/r/" + tok
    wd = workdir(path)
    st[str(path)] = {"name": path.name, "ver": ver, "token": tok, "url": url, "workdir": str(wd),
                     "ts": time.time(), "handed": 0, "waited": 0}
    save(st)
    print("审阅链接(第%d版,手机打开即可点一段或选中文字写意见,写完点底部「提交意见」):\n%s" % (ver, url))
    if prev:
        print("上一版链接已作废。")
    print("说明:%s。意见回来后落在:%s" % (note, wd / FIXED))
    print("""
【这一轮还没完,现在按顺序做两步】
1. 先写一句回复把上面的链接原样发给用户,例如:「链接:…… 手机打开,点一段或选中文字写意见,点底部『提交意见』就行。我在这等着,你提交后我直接改,不用回来跟我说。」
2. 发完不要结束本轮,立刻%s
不要写「批完跟我说一声」:用户不会回来说,等意见这条命令会收到他的提交。""" % wait_step(path))
    return 0


def rec_of(arg):
    path = Path(arg).expanduser().resolve()
    rec = load().get(str(path))
    if not rec:
        sys.exit("失败: 这个文件还没出过审阅链接:%s(先 出链接)" % path)
    return path, rec


def fmt(path, rec, items, new_from):
    L = ["# 审阅意见 · %s" % path.name, "",
         "- 原文件:%s" % path, "- 审阅链接:第%d版" % rec["ver"],
         "- 取到时间:%s" % time.strftime("%Y-%m-%d %H:%M:%S"), "",
         "按「新意见」逐条改原文件;「原文」是手机上点中或选中的那段字,用它在原文件里定位;「位置」只作参考。", ""]

    def block(title, rows, start):
        L.append("## " + title)
        n = start
        for e in rows:
            L.append("<!-- 提交于 %s -->" % time.strftime("%m-%d %H:%M:%S", time.localtime(e["ts"])))
            for k, v in e["comments"].items():
                n += 1
                qt = (e.get("quotes") or {}).get(k) or ""
                L.extend(["%d. 位置:%s" % (n, k)] + (["   原文:%s" % qt] if qt else []) + ["   意见:%s" % v.replace("\n", "\n   ")])
        L.append("")
        return n

    n = block("新意见(请按这些改)", items[new_from:], 0)
    if new_from:
        block("之前已交过的意见(已处理,只作参考)", items[:new_from], n)
    return "\n".join(L)


def take(path, rec, items):
    st = load()
    out = Path(rec.get("workdir") or path.parent) / FIXED
    out.write_text(fmt(path, rec, items, rec.get("handed", 0)), encoding="utf-8")
    st[str(path)].update(handed=len(items), waited=0)
    save(st)
    print(out.read_text(encoding="utf-8"))
    print("""
(以上已写入 %s)
【这一轮还没完,现在接着做,不用问用户要不要改】
1. 照「新意见」逐条改原文件 %s,改完读一遍文件确认真的改到了。
2. 告诉用户每条怎么改的,然后立刻跑 %s
   它会给出下一版链接和接着等的命令,照它说的做。
例外:意见是「可以了」之类表示通过 → 不改,跑 %s 后结束;意见看不出要改什么 → 不改,问用户一句。""" % (
        out, path, cmd("出链接", path), cmd("作废", path)))
    return 0


def fetch(rec):
    code, d = call("GET", "/api/pages/%s/comments" % rec["token"], timeout=30)
    if code == 404:
        return None
    if code != 200:
        raise ApiError("取意见失败(%s %s)" % (code, d.get("error", "")))
    return sorted(d.get("items") or [], key=lambda e: e["ts"])


def cmd_get(arg, wait=0):
    need_config()
    path, rec = rec_of(arg)
    start = time.time()
    end = start + wait
    fails = 0
    while True:
        now = load().get(str(path))
        if not now:
            print("这次审阅已经结束:链接被主动作废了。这是正常情况,不是故障。\n不要排查,不要再出链接,不要再等。跟用户说一句「这次审阅结束了」,然后结束本轮。")
            return 0
        if now["token"] != rec["token"]:
            print("这个文件已经出了新一版链接,旧版的等待到此正常结束。这不是故障。\n不要排查,不要再出链接。")
            return 0
        try:
            items = fetch(rec)
            fails = 0
        except ApiError as e:
            fails += 1
            if not wait or fails >= 20:
                sys.exit("失败: " + str(e))
            items = []
        if items is None:
            print("服务器上已经没有这一版了(超过保留天数被清掉,或被作废)。要继续审就重新出链接:%s" % cmd("出链接", path))
            return 0
        if len(items) > rec.get("handed", 0):
            return take(path, rec, items)
        if time.time() >= end:
            break
        time.sleep(min(3, max(0.1, end - time.time())))
    if not wait:
        print("还没有新意见(第%d版 %s)。" % (rec["ver"], rec["url"]))
        return 3
    waited = rec.get("waited", 0) + int(time.time() - start + 0.5)
    more = waited < WAIT_TOTAL
    st = load()
    if str(path) in st and st[str(path)]["token"] == rec["token"]:
        st[str(path)]["waited"] = waited if more else 0
        save(st)
    if more:
        print("用户还没提交(这一版已等 %d 分钟,最多等 %d 分钟)。\n【这一轮还没完】不用跟用户说话,直接再%s" % (
              waited // 60, WAIT_TOTAL // 60, wait_step(path)))
    else:
        print("等满 %d 分钟用户还没提交,到上限了,不再等。\n现在告诉用户:「我等了 %d 分钟没收到意见,先停了。链接还有效,你批完提交后跟我说一声,我取回来改。」然后结束本轮。\n用户回来说批好了时跑:%s" % (
              WAIT_TOTAL // 60, WAIT_TOTAL // 60, cmd("取意见", path)))
    return 0


def cmd_void(arg):
    need_config()
    st = load()
    if arg in ("全部", "all"):
        n = 0
        for rec in st.values():
            try:
                code, _ = call("DELETE", "/api/pages/" + rec["token"], timeout=20)
                n += code == 200
            except ApiError:
                pass
        save({})
        print("已作废 %d 个链接" % n)
        return 0
    path, rec = rec_of(arg)
    try:
        call("DELETE", "/api/pages/" + rec["token"], timeout=20)
    except ApiError as e:
        print("提示: 服务器上没作废成(%s);本机已不再等这一版" % e)
    st.pop(str(path), None)
    save(st)
    print("已作废:%s 第%d版" % (path.name, rec["ver"]))
    return 0


ALIAS = {"setup": "设置", "test": "自测", "link": "出链接", "wait": "等意见", "get": "取意见", "void": "作废"}


def main(argv):
    a = list(argv)
    if a:
        a[0] = ALIAS.get(a[0], a[0])
    if len(a) == 3 and a[0] == "设置":
        return cmd_setup(a[1], a[2])
    if a == ["自测"]:
        return cmd_selftest()
    if len(a) == 2 and a[0] == "出链接":
        return cmd_link(a[1])
    if len(a) in (2, 3) and a[0] == "等意见":
        return cmd_get(a[1], min(int(a[2]), WAIT_ONE) if len(a) > 2 else WAIT_ONE)
    if len(a) == 2 and a[0] == "取意见":
        return cmd_get(a[1])
    if len(a) == 2 and a[0] == "作废":
        return cmd_void(a[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")   # Windows 控制台默认不是 UTF-8
    except Exception:
        pass
    sys.exit(main(sys.argv[1:]))
