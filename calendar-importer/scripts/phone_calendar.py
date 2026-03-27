#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""
手机日历导入器 - 将 ICS 文件导入到 Android/iOS 手机日历
支持多种传输方式：Tailscale、邮件、HTTP服务器+二维码
"""

import os
import sys
import json
import argparse
import subprocess
import socket
import threading
import http.server
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email import encoders
from pathlib import Path
from typing import Optional

try:
    import qrcode
    HAS_QRCODE = True
except ImportError:
    HAS_QRCODE = False


# ============ Tailscale 传输 ============

def send_via_tailscale(ics_path: Path, target_ip: str = "100.83.106.104") -> bool:
    """通过 Tailscale 传输 ICS 文件到手机"""
    if not ics_path.exists():
        print(f"  [error] ICS 文件不存在: {ics_path}", file=sys.stderr)
        return False

    try:
        result = subprocess.run(["tailscale", "status"],
                              capture_output=True, text=True, timeout=5)
        if result.returncode != 0:
            print("  [error] Tailscale 未运行或未安装", file=sys.stderr)
            return False

        cmd = ["tailscale", "file", "cp", str(ics_path), f"{target_ip}:"]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

        if result.returncode == 0:
            print(f"✅ 已通过 Tailscale 传输到手机", file=sys.stderr)
            print(f"   请在手机下载文件夹查看: {ics_path.name}", file=sys.stderr)
            print(f"   点击文件即可导入日历", file=sys.stderr)
            return True
        else:
            print(f"  [error] Tailscale 传输失败: {result.stderr}", file=sys.stderr)
            return False

    except FileNotFoundError:
        print("  [error] 未找到 tailscale 命令", file=sys.stderr)
        return False
    except subprocess.TimeoutExpired:
        print("  [error] Tailscale 传输超时", file=sys.stderr)
        return False
    except Exception as e:
        print(f"  [error] Tailscale 传输异常: {e}", file=sys.stderr)
        return False


# ============ 邮件发送 ============

def send_via_email(ics_path: Path, to_email: str, smtp_config: dict) -> bool:
    """通过邮件发送 ICS 文件"""
    if not ics_path.exists():
        print(f"  [error] ICS 文件不存在: {ics_path}", file=sys.stderr)
        return False

    try:
        msg = MIMEMultipart()
        msg['From'] = smtp_config.get('from_email', to_email)
        msg['To'] = to_email
        msg['Subject'] = f"📅 开庭日历提醒 - {ics_path.stem}"

        body = """
您好！

这是您的开庭日历提醒文件。

请在手机上打开此邮件，点击附件即可导入到日历。

Android 和 iOS 系统均支持直接导入 ICS 日历文件。
"""
        msg.attach(MIMEText(body, 'plain', 'utf-8'))

        with open(ics_path, 'rb') as f:
            part = MIMEBase('text', 'calendar')
            part.set_payload(f.read())
            encoders.encode_base64(part)
            part.add_header('Content-Disposition', f'attachment; filename="{ics_path.name}"')
            msg.attach(part)

        smtp_host = smtp_config.get('host', 'smtp.gmail.com')
        smtp_port = smtp_config.get('port', 587)
        smtp_user = smtp_config.get('username', '')
        smtp_pass = smtp_config.get('password', '')

        if not smtp_user or not smtp_pass:
            print("  [error] 未配置 SMTP 用户名或密码", file=sys.stderr)
            return False

        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

        print(f"✅ 已通过邮件发送到: {to_email}", file=sys.stderr)
        print(f"   请在手机邮箱中打开附件导入日历", file=sys.stderr)
        return True

    except Exception as e:
        print(f"  [error] 邮件发送失败: {e}", file=sys.stderr)
        return False


# ============ HTTP 服务器 + 二维码 ============

class SimpleHTTPHandler(http.server.SimpleHTTPRequestHandler):
    """简单的 HTTP 文件服务器"""
    def __init__(self, *args, directory=None, **kwargs):
        self.directory = directory
        super().__init__(*args, directory=directory, **kwargs)

    def log_message(self, format, *args):
        pass  # 禁用日志输出


def start_http_server(ics_path: Path, port: int = 8765) -> Optional[str]:
    """启动 HTTP 服务器并返回访问 URL"""
    if not ics_path.exists():
        print(f"  [error] ICS 文件不存在: {ics_path}", file=sys.stderr)
        return None

    try:
        # 获取本机 IP
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()

        # 启动 HTTP 服务器
        handler = lambda *args, **kwargs: SimpleHTTPHandler(*args, directory=str(ics_path.parent), **kwargs)
        server = http.server.HTTPServer(('0.0.0.0', port), handler)

        url = f"http://{local_ip}:{port}/{ics_path.name}"

        # 在后台线程运行服务器
        def run_server():
            print(f"\n📡 HTTP 服务器已启动", file=sys.stderr)
            print(f"   访问地址: {url}", file=sys.stderr)
            print(f"   按 Ctrl+C 停止服务器\n", file=sys.stderr)
            server.serve_forever()

        thread = threading.Thread(target=run_server, daemon=True)
        thread.start()

        return url

    except Exception as e:
        print(f"  [error] HTTP 服务器启动失败: {e}", file=sys.stderr)
        return None


def generate_qrcode(url: str, output_path: Optional[Path] = None) -> bool:
    """生成二维码"""
    if not HAS_QRCODE:
        print("  [error] 需要安装 qrcode: pip install qrcode[pil]", file=sys.stderr)
        return False

    try:
        qr = qrcode.QRCode(version=1, box_size=10, border=4)
        qr.add_data(url)
        qr.make(fit=True)

        if output_path:
            img = qr.make_image(fill_color="black", back_color="white")
            img.save(output_path)
            print(f"✅ 二维码已保存: {output_path}", file=sys.stderr)
        else:
            # 在终端打印二维码
            qr.print_ascii(invert=True)

        return True

    except Exception as e:
        print(f"  [error] 二维码生成失败: {e}", file=sys.stderr)
        return False


# ============ 主函数 ============

def main():
    parser = argparse.ArgumentParser(
        description="手机日历导入器：将 ICS 文件导入到 Android/iOS 手机日历",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    parser.add_argument("ics_file", help="ICS 日历文件路径")
    parser.add_argument("--method", choices=["tailscale", "email", "http", "auto"],
                       default="auto", help="传输方式（默认：auto 自动选择）")

    # Tailscale 参数
    parser.add_argument("--tailscale-ip", default="100.83.106.104",
                       help="Tailscale 目标设备 IP")

    # 邮件参数
    parser.add_argument("--email", help="接收邮箱地址")
    parser.add_argument("--smtp-host", default="smtp.gmail.com", help="SMTP 服务器")
    parser.add_argument("--smtp-port", type=int, default=587, help="SMTP 端口")
    parser.add_argument("--smtp-user", help="SMTP 用户名")
    parser.add_argument("--smtp-pass", help="SMTP 密码")

    # HTTP 服务器参数
    parser.add_argument("--http-port", type=int, default=8765, help="HTTP 服务器端口")
    parser.add_argument("--qrcode", action="store_true", help="生成二维码")
    parser.add_argument("--qrcode-output", help="二维码输出路径")

    args = parser.parse_args()

    ics_path = Path(args.ics_file)
    if not ics_path.exists():
        print(f"  [error] ICS 文件不存在: {ics_path}", file=sys.stderr)
        sys.exit(1)

    success = False

    if args.method == "tailscale":
        success = send_via_tailscale(ics_path, args.tailscale_ip)

    elif args.method == "email":
        if not args.email:
            print("  [error] 使用邮件方式需要指定 --email", file=sys.stderr)
            sys.exit(1)

        smtp_config = {
            'host': args.smtp_host,
            'port': args.smtp_port,
            'username': args.smtp_user or args.email,
            'password': args.smtp_pass,
            'from_email': args.smtp_user or args.email,
        }
        success = send_via_email(ics_path, args.email, smtp_config)

    elif args.method == "http":
        url = start_http_server(ics_path, args.http_port)
        if url:
            if args.qrcode:
                qr_output = Path(args.qrcode_output) if args.qrcode_output else None
                generate_qrcode(url, qr_output)

            print(f"\n📱 请用手机浏览器访问或扫描二维码下载 ICS 文件", file=sys.stderr)
            print(f"   下载后点击文件即可导入日历\n", file=sys.stderr)

            try:
                input("按 Enter 键停止服务器...")
            except KeyboardInterrupt:
                pass

            success = True

    elif args.method == "auto":
        # 自动选择：优先 Tailscale，其次 HTTP
        print("🔍 自动选择传输方式...", file=sys.stderr)

        success = send_via_tailscale(ics_path, args.tailscale_ip)

        if not success:
            print("\n  [info] Tailscale 不可用，尝试 HTTP 服务器...", file=sys.stderr)
            url = start_http_server(ics_path, args.http_port)
            if url:
                if HAS_QRCODE:
                    print("\n📱 扫描二维码下载 ICS 文件：\n", file=sys.stderr)
                    generate_qrcode(url)

                print(f"\n   或在手机浏览器访问: {url}", file=sys.stderr)
                print(f"   下载后点击文件即可导入日历\n", file=sys.stderr)

                try:
                    input("按 Enter 键停止服务器...")
                except KeyboardInterrupt:
                    pass

                success = True

    if success:
        print(json.dumps({"status": "success", "method": args.method}, ensure_ascii=False))
    else:
        print(json.dumps({"status": "failed"}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
