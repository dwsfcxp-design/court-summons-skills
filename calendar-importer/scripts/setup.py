#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""
日历导入技能 - 安装脚本
"""

import sys
import subprocess
from pathlib import Path

SKILL_DIR = Path(__file__).parent.parent


def check_pywin32():
    """检查 pywin32"""
    try:
        import win32com.client
        print("  ✅ pywin32 (Outlook 集成)")
        return True
    except ImportError:
        print("  ❌ pywin32 (Outlook 集成) - 未安装")
        return False


def check_google_api():
    """检查 Google Calendar API"""
    try:
        import google.oauth2.credentials
        from googleapiclient.discovery import build
        print("  ✅ google-api-python-client (Google Calendar)")
        return True
    except ImportError:
        print("  ❌ google-api-python-client (Google Calendar) - 未安装")
        return False


def install_deps():
    """安装依赖"""
    print("\n选择要安装的依赖：")
    print("  1. pywin32 (Windows Outlook 集成)")
    print("  2. google-api-python-client (Google Calendar)")
    print("  3. 全部安装")
    print("  0. 跳过")

    choice = input("\n选择 [0-3]: ").strip()

    packages = []
    if choice == "1":
        packages = ["pywin32"]
    elif choice == "2":
        packages = ["google-api-python-client", "google-auth-oauthlib"]
    elif choice == "3":
        packages = ["pywin32", "google-api-python-client", "google-auth-oauthlib"]
    else:
        return

    if packages:
        cmd = [sys.executable, "-m", "pip", "install"] + packages
        cmd += ["-i", "https://pypi.tuna.tsinghua.edu.cn/simple"]
        print(f"\n安装: {' '.join(packages)}")
        result = subprocess.run(cmd)
        if result.returncode == 0:
            print("  ✅ 安装完成")


def main():
    print("日历导入技能 - 安装脚本")
    print("=" * 50)

    print("\n[1/2] 检查依赖...")
    pywin32_ok = check_pywin32()
    google_ok = check_google_api()

    if not pywin32_ok or not google_ok:
        print("\n[2/2] 安装依赖...")
        install_deps()
    else:
        print("\n✅ 所有依赖已安装")

    print("\n" + "=" * 50)
    print("安装完成！")
    print("=" * 50)
    print(f"\n主脚本: {SKILL_DIR / 'scripts' / 'calendar_importer.py'}")
    print(f"配置文件: {SKILL_DIR / 'config.json'}")
    print(f"\n快速使用:")
    print(f"  python {SKILL_DIR / 'scripts' / 'calendar_importer.py'} --from-json <JSON文件>")


if __name__ == "__main__":
    main()
