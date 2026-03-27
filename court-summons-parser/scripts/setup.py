#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""
传票解析技能 - 安装脚本
检查依赖并引导配置
"""

import os
import sys
import json
import subprocess
from pathlib import Path

SKILL_DIR = Path(__file__).parent.parent
CONFIG_FILE = SKILL_DIR / "config.json"


def run(cmd: list, check=True):
    """运行命令"""
    print(f"  运行: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout.strip())
    if result.stderr:
        print(result.stderr.strip(), file=sys.stderr)
    if check and result.returncode != 0:
        print(f"  [失败] 命令返回 {result.returncode}", file=sys.stderr)
    return result.returncode == 0


def check_python():
    """检查 Python 版本"""
    v = sys.version_info
    print(f"Python 版本: {v.major}.{v.minor}.{v.micro}")
    if v.major < 3 or (v.major == 3 and v.minor < 8):
        print("  [警告] 推荐 Python 3.8+")
    return True


def check_dependencies():
    """检查依赖"""
    deps = {
        "pdfplumber": "PDF 文本提取",
        "fitz": "PyMuPDF（PDF OCR 回退）",
        "pytesseract": "图片 OCR",
        "PIL": "Pillow（图片处理）",
    }
    all_ok = True
    for mod, desc in deps.items():
        try:
            __import__(mod)
            print(f"  ✅ {mod} ({desc})")
        except ImportError:
            print(f"  ❌ {mod} ({desc}) - 未安装")
            all_ok = False

    # 检查 tesseract 可执行文件
    try:
        r = subprocess.run(["tesseract", "--version"], capture_output=True, text=True)
        if r.returncode == 0:
            print(f"  ✅ tesseract CLI: {r.stdout.splitlines()[0]}")
        else:
            print(f"  ❌ tesseract CLI 不可用")
            all_ok = False
    except FileNotFoundError:
        print(f"  ❌ tesseract CLI 未安装（需要安装 Tesseract-OCR）")
        print(f"     Windows: https://github.com/UB-Mannheim/tesseract/wiki")
        print(f"     安装后需将安装路径加入 PATH，或设置 pytesseract.pytesseract.tesseract_cmd")
        all_ok = False

    return all_ok


def install_deps():
    """安装缺失的依赖"""
    packages = ["pdfplumber", "PyMuPDF", "pytesseract", "Pillow"]
    cmd = [sys.executable, "-m", "pip", "install"] + packages
    cmd += ["-i", "https://pypi.tuna.tsinghua.edu.cn/simple"]
    print(f"\n安装依赖: {' '.join(packages)}")
    ok = run(cmd)
    if ok:
        print("  ✅ 依赖安装完成")
    return ok


def setup_config():
    """引导配置"""
    print(f"\n{'='*50}")
    print("配置 LLM API")
    print(f"{'='*50}")

    if CONFIG_FILE.exists():
        try:
            existing = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            print(f"已有配置: {CONFIG_FILE}")
        except Exception:
            existing = {}
    else:
        existing = {}

    # 选择 provider
    print("\n支持的 API 提供商:")
    providers = [
        ("openai", "OpenAI (GPT-4o 等)"),
        ("anthropic", "Anthropic (Claude)"),
        ("siliconflow", "SiliconFlow (Qwen/GLM 等)"),
        ("zhipu", "智谱 GLM"),
        ("deepseek", "DeepSeek"),
        ("qwen", "阿里 Qwen"),
    ]
    for i, (key, desc) in enumerate(providers, 1):
        print(f"  {i}. {desc}")

    choice = input(f"\n选择提供商 [1-{len(providers)}]（直接回车跳过）: ").strip()
    if not choice:
        return

    try:
        idx = int(choice) - 1
        if 0 <= idx < len(providers):
            provider_key = providers[idx][0]
        else:
            print("  无效选择")
            return
    except ValueError:
        print("  无效输入")
        return

    api_key = input(f"输入 {providers[idx][1]} API Key: ").strip()
    if not api_key:
        print("  API Key 不能为空")
        return

    model_hint = {
        "openai": "gpt-4o",
        "anthropic": "claude-opus-4-6",
        "siliconflow": "Qwen/Qwen2.5-72B-Instruct",
        "zhipu": "glm-4-flash",
        "deepseek": "deepseek-chat",
        "qwen": "qwen-plus",
    }

    model = input(f"输入模型名称 [默认: {model_hint.get(provider_key, '')}]: ").strip()
    if not model:
        model = model_hint.get(provider_key, "")

    # 保存配置
    config = existing.copy()
    config["default_api_provider"] = provider_key
    if provider_key not in config:
        config[provider_key] = {}
    config[provider_key]["api_key"] = api_key
    config[provider_key]["model"] = model

    config["calendar"] = config.get("calendar", {})
    config["calendar"]["output_dir"] = str(Path.home() / "Documents" / "传票日程")
    config["calendar"]["reminder_minutes"] = 30

    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n✅ 配置已保存到: {CONFIG_FILE}")


def verify():
    """验证安装"""
    print(f"\n{'='*50}")
    print("验证安装")
    print(f"{'='*50}")

    script = SKILL_DIR / "scripts" / "summons_parser.py"
    if not script.exists():
        print(f"  ❌ 主脚本不存在: {script}")
        return False

    # 尝试 import
    try:
        sys.path.insert(0, str(script.parent))
        print("  ✅ 主脚本可导入")
    except Exception as e:
        print(f"  ❌ 导入失败: {e}")
        return False

    print("\n✅ 安装验证通过")
    print(f"\n使用方式:")
    print(f"  python {script} <传票.pdf或图片路径>")
    return True


def main():
    print(f"传票智能解析技能 - 安装脚本")
    print(f"=" * 50)

    if "--verify" in sys.argv:
        check_python()
        check_dependencies()
        verify()
        return

    print("\n[1/5] 检查 Python 版本...")
    check_python()

    print("\n[2/5] 检查依赖...")
    deps_ok = check_dependencies()

    if not deps_ok:
        print("\n[3/5] 安装缺失依赖...")
        if install_deps():
            print("\n重新检查依赖...")
            check_dependencies()
        else:
            print("\n⚠️  依赖安装有问题，但可以尝试继续")

    print("\n[4/5] 引导配置...")
    try:
        setup_config()
    except Exception as e:
        print(f"  配置跳过（可手动编辑）: {e}")

    print("\n[5/5] 验证安装...")
    verify()

    print(f"\n{'='*50}")
    print("安装完成！")
    print(f"{'='*50}")
    print(f"\n配置文件: {CONFIG_FILE}")
    print(f"主脚本: {SKILL_DIR / 'scripts' / 'summons_parser.py'}")
    print(f"\n快速使用:")
    print(f"  python {SKILL_DIR / 'scripts' / 'summons_parser.py'} 传票.pdf")


if __name__ == "__main__":
    main()
