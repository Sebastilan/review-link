#!/usr/bin/env bash
# 在你的云服务器上一条命令装好审阅服务:Caddy(自动申请 HTTPS 证书)+ review-link 服务(systemd 常驻)
# 适用:Ubuntu 22.04/24.04、Debian 12(有 apt 和 systemd)。
# 用法:
#   sudo bash install.sh <你的域名>       例:sudo bash install.sh review.example.com
#   sudo bash install.sh --uninstall      卸载服务(数据和钥匙留着)
#   bash install.sh --print <你的域名>    只打印要写的配置,不动系统(检查用,不用 sudo)
# 再跑一次 = 升级;钥匙不变。想换新钥匙:sudo rm /etc/review-link/env 再跑一次。
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PORT="${REVIEW_PORT:-8787}"
APP=/opt/review-link
DATA=/var/lib/review-link
ETC=/etc/review-link
UNIT=/etc/systemd/system/review-link.service
CADDYFILE=/etc/caddy/Caddyfile
SITE=/etc/caddy/review-link.caddy

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\n✗ %s\n' "$*" >&2; exit 1; }

unit_text() {
  cat <<UNIT
[Unit]
Description=review-link 审阅链接服务
After=network-online.target
Wants=network-online.target

[Service]
User=reviewlink
EnvironmentFile=$ETC/env
ExecStart=/usr/bin/python3 $APP/review_server.py
Restart=always
RestartSec=3
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
ReadWritePaths=$DATA

[Install]
WantedBy=multi-user.target
UNIT
}

site_text() {
  cat <<SITE
$1 {
	encode gzip
	reverse_proxy 127.0.0.1:$PORT
}
SITE
}

env_text() {
  cat <<ENV
REVIEW_SECRET=$1
REVIEW_HOST=127.0.0.1
REVIEW_PORT=$PORT
REVIEW_DATA_DIR=$DATA
REVIEW_TTL_DAYS=7
ENV
}

clean_domain() {
  local d="${1#http://}"
  d="${d#https://}"
  d="${d%%/*}"
  d="$(printf '%s' "$d" | tr 'A-Z' 'a-z')"
  [[ "$d" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$ ]] \
    || die "「$1」不像域名。要写成 review.example.com 这样(换成你自己的)。"
  printf '%s' "$d"
}

uninstall() {
  [ "$(id -u)" = 0 ] || die "要用 sudo 跑:sudo bash install.sh --uninstall"
  systemctl disable --now review-link 2>/dev/null || true
  rm -f "$UNIT" "$SITE"
  rm -rf "$APP"
  [ -f "$CADDYFILE" ] && sed -i '/^import review-link\.caddy$/d' "$CADDYFILE"
  systemctl daemon-reload
  systemctl reload caddy 2>/dev/null || true
  say "已卸载。数据在 $DATA,钥匙在 $ETC/env;都不要了就:sudo rm -r $DATA $ETC"
}

case "${1:-}" in
  --uninstall) uninstall; exit 0 ;;
  --print)
    D="$(clean_domain "${2:-}")"
    printf '# %s\n' "$UNIT"; unit_text
    printf '\n# %s\n' "$SITE"; site_text "$D"
    printf '\n# %s(钥匙装的时候随机生成)\n' "$ETC/env"; env_text '<随机钥匙>'
    exit 0 ;;
  ""|-h|--help) sed -n '2,9p' "$0"; exit 0 ;;
esac

D="$(clean_domain "$1")"
[ "$(id -u)" = 0 ] || die "要用 sudo 跑:sudo bash install.sh $D"
command -v apt-get >/dev/null && command -v systemctl >/dev/null \
  || die "这台服务器没有 apt 或 systemd。本脚本只支持 Ubuntu 22.04/24.04、Debian 12;重装系统时选 Ubuntu 最省事。"
[ -f "$HERE/review_server.py" ] || die "找不到 review_server.py:请在 server 文件夹里跑本脚本"

say "1/7 检查域名 $D 指向哪里"
IP="$(getent ahostsv4 "$D" | awk '{print $1; exit}' || true)"
[ -n "$IP" ] || die "域名 $D 还没解析。去买域名的网站,在「解析设置」里加一条 A 记录指向这台服务器的公网 IP;刚加的等 5-10 分钟再跑。"
echo "   $D → $IP(请确认这就是这台服务器的公网 IP)"

say "2/7 检查 80、443 端口有没有被别的程序占着"
BUSY="$(ss -ltnpH '( sport = :80 or sport = :443 )' 2>/dev/null | grep -v '"caddy"' || true)"
[ -z "$BUSY" ] || die "80 或 443 端口已被别的程序占用(多半是 nginx 或宝塔面板):
$BUSY
这台服务器上已经有网站了。最简单是换一台干净的服务器;会配 nginx 的话,看 AGENTS.md「已有 nginx」一节手动接。"

say "3/7 安装 python3、curl 和 Caddy"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 curl ca-certificates >/dev/null
if ! command -v caddy >/dev/null; then
  if ! apt-get install -y -qq caddy >/dev/null 2>&1; then
    echo "   系统源里没有 Caddy,改用 Caddy 官方源"
    apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https gnupg >/dev/null
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
    curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' -o /etc/apt/sources.list.d/caddy-stable.list
    apt-get update -qq
    apt-get install -y -qq caddy >/dev/null
  fi
fi
command -v caddy >/dev/null || die "Caddy 没装上。把上面的报错截图发给帮你的人。"

say "4/7 放好服务程序,生成钥匙"
id reviewlink >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin reviewlink
install -d -m 755 "$APP"
install -m 644 "$HERE/review_server.py" "$APP/review_server.py"
install -d -m 750 -o reviewlink -g reviewlink "$DATA"
install -d -m 700 "$ETC"
if [ -f "$ETC/env" ] && grep -q '^REVIEW_SECRET=.\{16,\}' "$ETC/env"; then
  KEY="$(sed -n 's/^REVIEW_SECRET=//p' "$ETC/env")"
  echo "   沿用原来的钥匙"
else
  KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
fi
umask 077
env_text "$KEY" > "$ETC/env"
umask 022

say "5/7 启动审阅服务(开机自启)"
unit_text > "$UNIT"
systemctl daemon-reload
systemctl enable review-link >/dev/null 2>&1
systemctl restart review-link
for _ in $(seq 1 20); do
  curl -fsS -m 2 "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1 && break
  sleep 0.5
done
curl -fsS -m 2 "http://127.0.0.1:$PORT/healthz" >/dev/null \
  || die "审阅服务没起来。看原因:sudo journalctl -u review-link -n 30"

say "6/7 配置 Caddy:用 $D 对外,自动申请 HTTPS 证书"
site_text "$D" > "$SITE"
if [ ! -f "$CADDYFILE" ] || grep -q '/usr/share/caddy' "$CADDYFILE"; then
  # 还是装 Caddy 时自带的示例配置:整份换掉(原文件备份)
  [ -f "$CADDYFILE" ] && cp "$CADDYFILE" "$CADDYFILE.bak-review-link"
  echo "import review-link.caddy" > "$CADDYFILE"
elif ! grep -q '^import review-link\.caddy$' "$CADDYFILE"; then
  printf '\nimport review-link.caddy\n' >> "$CADDYFILE"
fi
caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 \
  || die "Caddy 配置检查没过:sudo caddy validate --config $CADDYFILE 看原因"
systemctl enable caddy >/dev/null 2>&1
systemctl reload caddy 2>/dev/null || systemctl restart caddy

say "7/7 从外面走 HTTPS 连一次(第一次要等 Caddy 申请证书,最多 2 分钟)"
OK=""
for _ in $(seq 1 40); do
  if curl -fsS -m 5 "https://$D/healthz" 2>/dev/null | grep -q review-link; then OK=1; break; fi
  sleep 3
done
if [ -n "$OK" ]; then
  echo "   ✓ https://$D 通了"
else
  echo "   ⚠ https://$D 还没通。常见原因:"
  echo "     1) 云服务器「安全组/防火墙」没放行 80 和 443(入方向 TCP)"
  echo "     2) 域名没指到这台服务器(上面第 1 步显示的 IP 不对)"
  echo "     3) 服务器在中国大陆而域名没备案,80/443 会被拦"
  echo "   修好后不用重装,等几分钟 Caddy 会自己重试。看日志:sudo journalctl -u caddy -n 50"
fi

cat <<DONE

==========================================================
 装好了。电脑上装好技能后,在 WorkBuddy 里新建任务,把下面这句整句发给它
 (里面有钥匙,只给自己用):

   用「审阅链接」技能运行:设置 https://$D $KEY

 忘了钥匙:在本服务器跑 sudo grep REVIEW_SECRET $ETC/env
==========================================================
DONE
