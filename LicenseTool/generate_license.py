#!/usr/bin/env python3
"""离线签发 iPhone 18 配置助手的一机一码激活码（仅依赖 openssl 与 Python 标准库）。

用法：
  python3 generate_license.py XXXX-XXXX-XXXX-XXXX           # 永久激活
  python3 generate_license.py XXXX-XXXX-XXXX-XXXX --days 30 # 30 天有效
  python3 generate_license.py                                # 交互输入设备码
"""
import argparse
import base64
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_KEY = os.path.join(HERE, "license_private_key.pem")


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def normalize_code(code: str) -> str:
    code = code.strip().upper().replace(" ", "")
    if len(code.replace("-", "")) != 16:
        raise ValueError("设备码应为 16 位十六进制（XXXX-XXXX-XXXX-XXXX）")
    return "-".join(code.replace("-", "")[i:i + 4] for i in range(0, 16, 4))


def sign_license(device_code: str, days: int = 0, key_path: str = DEFAULT_KEY) -> str:
    device_code = normalize_code(device_code)
    expiry = 0 if days <= 0 else int(time.time()) + int(days) * 86400
    payload = f"CBNL1|{device_code}|{expiry}".encode("utf-8")
    if not os.path.isfile(key_path):
        raise FileNotFoundError(f"未找到私钥：{key_path}")
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", key_path],
        input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False
    )
    if proc.returncode != 0:
        raise RuntimeError("openssl 签名失败：" + proc.stderr.decode("utf-8", "replace").strip())
    return b64url(payload) + "." + b64url(proc.stdout)


def main():
    ap = argparse.ArgumentParser(description="签发一机一码激活码")
    ap.add_argument("device_code", nargs="?", help="App 显示的设备码")
    ap.add_argument("--days", type=int, default=0, help="有效天数，0 表示永久（默认 0）")
    ap.add_argument("--key", default=DEFAULT_KEY, help="私钥路径")
    args = ap.parse_args()
    code = args.device_code or input("请输入设备码：").strip()
    try:
        lic = sign_license(code, args.days, args.key)
    except Exception as e:
        print("错误：", e, file=sys.stderr)
        sys.exit(1)
    print("设备码：" + normalize_code(code))
    print("有效期：" + ("永久" if args.days <= 0 else f"{args.days} 天"))
    print("激活码：" + lic)


if __name__ == "__main__":
    main()
