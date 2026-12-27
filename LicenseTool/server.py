#!/usr/bin/env python3
"""iPhone 18 配置助手 · 授权与设备后台（仅 Python 标准库 + openssl）。

启动：
  python3 server.py                                  # 本机 127.0.0.1:8765
  python3 server.py --host 0.0.0.0 --port 8765 --admin-token 你的口令  # 公网部署

管理页面： http://127.0.0.1:8765/
App 上报地址：CBNLicense.m 中 kCBNLicenseDefaultServer（或 NSUserDefaults CBNLicenseServerOverride）
"""
import argparse
import json
import os
import sqlite3
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import generate_license
from generate_license import DEFAULT_KEY, normalize_code, sign_license

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "license_server.db")
ADMIN_TOKEN = ""

PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>iPhone 18 配置助手 · 授权后台</title>
<style>
:root{--ink:#1a2030;--sub:#6a7385;--blue:#0b6ef2;--line:rgba(255,255,255,.75)}
*{box-sizing:border-box}
body{margin:0;font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--ink);
background:linear-gradient(135deg,#e8f2ff 0%,#f3ecff 50%,#e6fbf8 100%);min-height:100vh}
.wrap{max-width:1180px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:24px;margin:0 0 4px}
.sub{color:var(--sub);margin-bottom:22px}
.glass{background:rgba(255,255,255,.55);backdrop-filter:blur(24px) saturate(180%);
-webkit-backdrop-filter:blur(24px) saturate(180%);border:1px solid var(--line);
border-radius:20px;box-shadow:0 10px 30px rgba(30,50,90,.10);padding:20px;margin-bottom:18px}
.row{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
input,select{padding:10px 12px;border:1px solid rgba(120,140,180,.3);border-radius:10px;
background:rgba(255,255,255,.75);font:inherit;color:var(--ink);outline:none}
input:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(11,110,242,.15)}
button{padding:10px 18px;border:0;border-radius:10px;background:var(--blue);color:#fff;
font-weight:600;cursor:pointer}
button:hover{filter:brightness(1.07)}
button.ghost{background:rgba(255,255,255,.7);color:var(--blue);border:1px solid rgba(11,110,242,.3)}
.stats{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:18px}
.stat{flex:1;min-width:150px}
.stat b{display:block;font-size:26px}
.stat span{color:var(--sub);font-size:12px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:10px 8px;border-bottom:1px solid rgba(100,120,160,.15);vertical-align:top;word-break:break-all}
th{color:var(--sub);font-weight:600;white-space:nowrap}
code{font-family:Menlo,Consolas,monospace;font-size:12px;background:rgba(255,255,255,.6);padding:2px 5px;border-radius:5px}
.out{margin-top:12px;padding:12px;border-radius:10px;background:rgba(11,110,242,.08);display:none}
.out.show{display:block}
.err{color:#c0392b}
a{color:var(--blue);text-decoration:none}
</style></head><body><div class="wrap">
<h1>iPhone 18 配置助手 · 授权后台</h1>
<div class="sub">设备上报自动入库；激活码由本机私钥离线签发，服务器停机不影响已激活用户。</div>
<div class="stats">
  <div class="glass stat"><b id="n-devices">0</b><span>上报设备数</span></div>
  <div class="glass stat"><b id="n-imei">0</b><span>已获取 IMEI</span></div>
  <div class="glass stat"><b id="n-licenses">0</b><span>已签发激活码</span></div>
</div>
<div class="glass">
  <div style="font-weight:600;margin-bottom:12px">签发激活码</div>
  <div class="row">
    <input id="dev" placeholder="设备码 XXXX-XXXX-XXXX-XXXX" style="min-width:260px">
    <select id="days"><option value="0">永久有效</option><option value="7">7 天</option>
      <option value="30">30 天</option><option value="90">90 天</option><option value="365">365 天</option></select>
    <button onclick="gen()">生成激活码</button>
    <button class="ghost" onclick="load()">刷新列表</button>
    <a href="/api/devices.csv"><button class="ghost" type="button">导出 CSV</button></a>
  </div>
  <div id="out" class="out"></div>
</div>
<div class="glass">
  <div style="font-weight:600;margin-bottom:12px">设备上报记录</div>
  <div style="overflow-x:auto"><table>
    <thead><tr><th>设备码</th><th>手机型号</th><th>IMEI</th><th>系统</th><th>IDFV</th><th>激活码</th><th>首次 / 最近上报</th></tr></thead>
    <tbody id="tbody"><tr><td colspan="7">加载中…</td></tr></tbody>
  </table></div>
</div>
</div>
<script>
const token = new URLSearchParams(location.search).get('token') || '';
async function api(path, opts={}){
  opts.headers = Object.assign({'Content-Type':'application/json'}, opts.headers||{});
  if(token) opts.headers['X-Admin-Token'] = token;
  const r = await fetch(path, opts);
  return r.json();
}
async function load(){
  const data = await api('/api/devices');
  if(data.error){document.getElementById('tbody').innerHTML='<tr><td colspan="7" class="err">'+data.error+'</td></tr>';return;}
  const rows = data.devices||[];
  document.getElementById('n-devices').textContent = rows.length;
  document.getElementById('n-imei').textContent = rows.filter(x=>x.imei).length;
  document.getElementById('n-licenses').textContent = data.license_count||0;
  const tb = document.getElementById('tbody');
  if(!rows.length){tb.innerHTML='<tr><td colspan="7">暂无设备上报</td></tr>';return;}
  tb.innerHTML = rows.map(d=>`<tr>
    <td><code>${d.device_code||''}</code></td>
    <td>${d.model||''} ${d.device_name&&d.device_name!==d.model?'('+d.device_name+')':''}</td>
    <td><code>${d.imei||'<span style="color:#9aa3b2">未获取到</span>'}</code></td>
    <td>${d.system_version||''}</td>
    <td><code>${(d.idfv||'').slice(0,18)}…</code></td>
    <td><code>${(d.license_key||'').slice(0,26)}…</code></td>
    <td>${d.first_seen||''}<br><span style="color:#6a7385">${d.last_seen||''}</span></td>
  </tr>`).join('');
}
async function gen(){
  const dev = document.getElementById('dev').value.trim();
  const days = parseInt(document.getElementById('days').value,10);
  const out = document.getElementById('out');
  if(!dev){out.className='out show err';out.textContent='请填写设备码';return;}
  const r = await api('/api/license/generate',{method:'POST',body:JSON.stringify({device_code:dev,days:days})});
  if(r.error){out.className='out show err';out.textContent=r.error;return;}
  out.className='out show';
  out.innerHTML='<b>激活码（'+(days?'有效 '+days+' 天':'永久')+'）：</b><br><code style="user-select:all">'+r.license+'</code>';
  load();
}
load();
</script></body></html>"""


def init_db():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS devices (
        device_code TEXT PRIMARY KEY, idfv TEXT, model TEXT, device_name TEXT,
        system_version TEXT, imei TEXT, license_key TEXT, app_version TEXT,
        first_seen TEXT, last_seen TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS licenses (
        license_key TEXT PRIMARY KEY, device_code TEXT, days INTEGER,
        expires_at INTEGER, created_at TEXT)""")
    con.commit()
    con.close()


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def check_admin(handler):
    if not ADMIN_TOKEN:
        return True
    return handler.headers.get("X-Admin-Token") == ADMIN_TOKEN


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, code, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False))

    def _read_json(self):
        n = int(self.headers.get("Content-Length", "0") or "0")
        if n <= 0 or n > 1024 * 1024:
            return {}
        return json.loads(self.rfile.read(n).decode("utf-8"))

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if path in ("/api/devices", "/api/devices.csv"):
            if not check_admin(self):
                return self._json(403, {"error": "管理口令不正确"})
            con = sqlite3.connect(DB_PATH)
            rows = con.execute("SELECT * FROM devices ORDER BY last_seen DESC").fetchall()
            cols = [c[1] for c in con.execute("PRAGMA table_info(devices)").fetchall()]
            lic_count = con.execute("SELECT COUNT(*) FROM licenses").fetchone()[0]
            con.close()
            items = [dict(zip(cols, r)) for r in rows]
            if path.endswith(".csv"):
                import csv, io
                s = io.StringIO()
                w = csv.DictWriter(s, fieldnames=cols)
                w.writeheader()
                w.writerows(items)
                return self._send(200, "\ufeff" + s.getvalue(), "text/csv; charset=utf-8")
            return self._json(200, {"devices": items, "license_count": lic_count})
        self._json(404, {"error": "Not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            data = self._read_json()
        except Exception:
            return self._json(400, {"error": "无效的 JSON"})

        if path == "/api/device/report":
            code = data.get("device_code", "")
            if not code or len(code.replace("-", "")) != 16:
                return self._json(400, {"error": "device_code 无效"})
            code = "-".join(code.strip().upper().replace("-", "")[i:i + 4] for i in range(0, 16, 4))
            imei = str(data.get("imei") or "").strip()
            con = sqlite3.connect(DB_PATH)
            prev = con.execute("SELECT imei, first_seen, license_key FROM devices WHERE device_code=?", (code,)).fetchone()
            ts = now_str()
            if prev:
                keep_imei = imei or prev[0] or ""
                keep_license = str(data.get("license_key") or "") or prev[2] or ""
                con.execute("""UPDATE devices SET idfv=?, model=?, device_name=?, system_version=?,
                    imei=?, license_key=?, app_version=?, last_seen=? WHERE device_code=?""",
                    (data.get("idfv", ""), data.get("model", ""), data.get("device_name", ""),
                     data.get("system_version", ""), keep_imei, keep_license,
                     data.get("app_version", ""), ts, code))
            else:
                con.execute("""INSERT INTO devices VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (code, data.get("idfv", ""), data.get("model", ""), data.get("device_name", ""),
                     data.get("system_version", ""), imei, str(data.get("license_key") or ""),
                     data.get("app_version", ""), ts, ts))
            con.commit()
            con.close()
            return self._json(200, {"ok": True})

        if path == "/api/license/generate":
            if not check_admin(self):
                return self._json(403, {"error": "管理口令不正确"})
            try:
                code = normalize_code(data.get("device_code", ""))
                days = int(data.get("days", 0))
                lic = sign_license(code, days)
            except Exception as e:
                return self._json(400, {"error": str(e)})
            exp = 0 if days <= 0 else int(time.time()) + days * 86400
            con = sqlite3.connect(DB_PATH)
            con.execute("INSERT OR REPLACE INTO licenses VALUES (?,?,?,?,?)",
                        (lic, code, days, exp, now_str()))
            con.commit()
            con.close()
            return self._json(200, {"ok": True, "license": lic, "device_code": code, "expires_at": exp})
        self._json(404, {"error": "Not found"})

    def log_message(self, fmt, *args):
        print("[%s] %s" % (now_str(), fmt % args), flush=True)


def main():
    global ADMIN_TOKEN
    ap = argparse.ArgumentParser(description="iPhone 18 配置助手 授权后台")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--admin-token", default="", help="管理接口口令（公网部署务必设置）")
    ap.add_argument("--db", default=DB_PATH)
    ap.add_argument("--key", default=DEFAULT_KEY)
    args = ap.parse_args()
    globals()["DB_PATH"] = args.db
    globals()["ADMIN_TOKEN"] = args.admin_token
    globals()["DEFAULT_KEY"] = args.key
    generate_license.DEFAULT_KEY = args.key
    init_db()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"授权后台已启动：http://{args.host}:{args.port}/")
    print(f"数据库：{DB_PATH}  私钥：{DEFAULT_KEY}")
    if args.admin_token:
        print("管理页面访问：http://%s:%d/?token=%s" % (args.host, args.port, args.admin_token))
    srv.serve_forever()


if __name__ == "__main__":
    main()
