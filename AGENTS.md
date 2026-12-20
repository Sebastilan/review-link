# review-link

给 WorkBuddy(或任何能跑命令的 AI 助手)用的手机审阅链接:助手交付文档后出一个用户自有域名下的链接,手机上逐段或选字批注,提交后意见落回助手的工作目录,助手照着改原文件再出下一版。

> 写给 agent 读,由你在用户的机器上部署。缺资源就问用户,不编造,不换灰色来源。用户能看懂的一步一步说明在 `README.md`;需要用户在网页控制台里点的(域名解析、安全组),按 README 第一部分带他做,做完你这边核实再继续。

## 架构

```
助手电脑  skill/review_link.py ──PUT /api/pages/<口令>(带钥匙)──▶  Caddy :443(用户域名,自动 HTTPS)
          (render.py 把文件转成带批注层的整页 HTML)                     │ reverse_proxy
                     ◀──GET /api/pages/<口令>/comments(带钥匙)──  server/review_server.py 127.0.0.1:8787
手机浏览器 ──GET /r/<口令> 打开页面,POST /c/<口令> 提交批注(无钥匙)──▶  (数据目录,7 天过期)
```

- 口令:技能用 Python 标准库随机生成 32 位十六进制,一版一个;同一文件出新版即作废旧版。
- 钥匙 `REVIEW_SECRET`:只在服务器 `/etc/review-link/env` 与用户电脑 `~/.review-link/config.env`;页面里不带钥匙,也不写死域名(提交地址由页面网址推出)。
- 两端都只用 Python 标准库;服务端另需 Caddy 管证书。

## 入口与参数

| 入口 | 在哪跑 | 作用 |
|---|---|---|
| `sudo bash server/install.sh <域名>` | 服务器 | 装 Caddy + systemd 服务 `review-link`,生成钥匙,最后走 HTTPS 连一次;重跑即升级、钥匙不变 |
| `bash server/install.sh --print <域名>` | 任意 | 只打印要写的 systemd 单元、Caddy 站点、env,不动系统 |
| `sudo bash server/install.sh --uninstall` | 服务器 | 卸载服务与 Caddy 站点,保留数据与钥匙 |
| `python3 server/review_server.py` | 服务器 | 服务本体;读环境变量 |
| `python3 skill/review_link.py 设置 <https://域名> <钥匙>` | 电脑 | 写 `~/.review-link/config.env` 并马上上线自测 |
| `python3 skill/review_link.py 自测` | 电脑 | 连用户服务器:健康→钥匙→上传→公开打开→模拟提交→取回→作废,逐步 ✓/✗ 并给修法 |
| `python3 skill/review_link.py 出链接 <文件>` | 电脑 | 出页上传,打印链接与下一步指令 |
| `python3 skill/review_link.py 等意见 <文件> [秒]` | 电脑 | 阻塞等提交(单次 ≤540 秒,同版累计 18 分钟封顶),到了写 `审阅意见.md` |
| `python3 skill/review_link.py 取意见 <文件>` | 电脑 | 不等,有就取(没有 rc=3) |
| `python3 skill/review_link.py 作废 <文件\|全部>` | 电脑 | 服务器上作废 |

环境变量:服务端 `REVIEW_SECRET`(必填,≥16 字符)、`REVIEW_HOST`(默认 127.0.0.1)、`REVIEW_PORT`(默认 8787)、`REVIEW_DATA_DIR`、`REVIEW_TTL_DAYS`(默认 7);电脑端 `REVIEW_URL`、`REVIEW_SECRET`(设了就优先于 config.env)、`REVIEW_HOME`(默认 ~/.review-link)。服务端 HTTP 接口见 `server/review_server.py` 文件头。

技能命令的输出里写着助手下一步该做什么(实测比只写在 SKILL.md 里可靠),改输出措辞要保留这些指令。

## 依赖与安装

- 服务器:Ubuntu 22.04/24.04 或 Debian 12,`sudo bash server/install.sh <域名>` 一条装完(apt 装 python3、curl、Caddy;系统源没有 Caddy 时自动加 Caddy 官方源 dl.cloudsmith.io)。
- 电脑:把 `skill/` 整个目录拷成 `~/.workbuddy/skills/review-link/`(Windows 应为 `%USERPROFILE%\.workbuddy\skills\review-link\`,未验证),重启 WorkBuddy;WorkBuddy 自带 Python,不用另装。别的助手:能跑 Python 3.8+ 即可,`skill/SKILL.md` 是给助手的用法。
- `requirements.txt` 无内容:没有第三方 Python 依赖。

### 已有 nginx 的服务器
`install.sh` 发现 80/443 被占会停下。手动接法:用 `--print` 拿到 systemd 单元与 env 照写、起服务,再在 nginx 里给该域名加 `location / { proxy_pass http://127.0.0.1:8787; client_max_body_size 50m; }`,证书用用户现有的方式。此路径未验证。

## 缺资源清单

资源 | 必需/可选 | 去哪拿 | 写进哪个变量 | 缺了的表现
---|---|---|---|---
域名(一条 A 记录指向服务器公网 IP) | 必需 | 用户自己的域名注册商控制台 | install.sh 的参数;电脑端 `REVIEW_URL` | install.sh 第 1 步停下「还没解析」
云服务器(Ubuntu/Debian,公网 IP,放行 TCP 80/443) | 必需 | 用户自己的云厂商;大陆服务器需域名已备案 | 无 | HTTPS 不通,install.sh 末尾 ⚠
钥匙 | 必需(自动生成) | install.sh 生成,存服务器 `/etc/review-link/env` | `REVIEW_SECRET`(两端同值) | 技能报「钥匙不对」(401)

给 agent 的规矩:缺就问用户,不编造域名、IP 或钥匙,不换灰色来源;不替用户买域名、开服务器、提交备案。

## 离线自检

离线自检:`python3 test/selftest.py`(不联网、不花钱:本机回环起一份服务端,html/md/txt/csv/docx/pptx 全流程加拒绝与过期,输出 `selftest OK` 且 rc=0)。

## 验收

1. 离线:`python3 test/selftest.py` 输出 `selftest OK`。
2. 服务器:install.sh 末尾出现「✓ https://<域名> 通了」;`curl https://<域名>/healthz` 回 `{"ok": true, "name": "review-link", ...}`。
3. 电脑:`python3 skill/review_link.py 设置 https://<域名> <钥匙>` 打印 7 个 ✓ 和「全部通过」。
4. 实用:在 WorkBuddy 里让它写一份 Word,它应自己给链接并等待;手机提交后它改原文件并给第 2 版链接。

## 验证状态

- **已验证(2026-12-17,Linux x86_64)**:
  - 离线自检全过(59 项)。
  - 测试域名 `review.localhost` 上走 HTTPS:Caddy 2.11.9 用 `install.sh --print` 生成的同一份站点块(只把证书换成 Caddy 内部 CA、端口换高位)反代服务端;技能 `设置` 的 7 步上线自测全过,技能用的是 WorkBuddy 自带的 Python 3.13。
  - 手机宽度(390×844,触屏)Chromium 经该域名打开 WorkBuddy 真实产出的 docx:点表格一行批一条、选中几个字批一条、提交后自动退回上一页;`取意见` 写出的 `审阅意见.md` 两条位置、原文、意见都对;出第 2 版后旧链接显示已作废、再提交被拒。
- **已验证(2026-12-18,WorkBuddy 5.11 Linux 版,模型 Hy4 flash)**:装本技能后只说一句「写一份三句话的请假条 Word,写完用本技能给我出手机审阅链接」,它自己出链接、发给用户、以 600000 毫秒超时等意见;手机上点一段批一条、选字批一条提交后,它 2 秒内取到、改好原 docx 并复核、出第 2 版又等上(提交到第 2 版共 26 秒);作废后它照输出提示正常结束本轮。这一轮服务端走本机回环 `http://review.localhost:18787`(HTTPS 那段见上一条)。
- **取决于资源**:真实域名的 Let's Encrypt 证书签发(要用户的域名解析、80/443 放行、大陆服务器需备案)。
- **未验证**:install.sh 在全新云服务器上整套执行(apt、Caddy 官方源、systemd、自动签证书);Windows、macOS 版 WorkBuddy 的技能目录位置与命令执行;真手机与微信内打开;已有 nginx 的接法。

## 已知限制

- Word、PPT 只取文字、表格、图片,不还原版式;PDF、.doc、.ppt、.xlsx 不支持(先另存)。
- 「交付文档后自动给链接」靠 SKILL.md 的描述触发,助手多半会给、不保证;用户说一句「给我审阅链接」必给。
- 等意见靠助手单轮里反复跑阻塞命令,同一版累计 18 分钟封顶;之后用户需回来说一声。
- 页面里的外链资源(CDN 字体、脚本)照原样加载;口令在网址里,已设 `Referrer-Policy: no-referrer`。
- 每页最多收 300 次提交、单次 64KB、单页 40MB;无账号体系,拿到链接的人都能批。
