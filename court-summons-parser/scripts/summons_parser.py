#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""
传票智能解析器 - 主脚本
接收 PDF 或图片，自动提取传票字段，生成日历 .ics 文件
"""

import os
import sys
import json
import argparse
import re
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Optional

# 尝试导入可选依赖
try:
    import pdfplumber
    PDFPLUMBER_OK = True
except ImportError:
    PDFPLUMBER_OK = False

try:
    import fitz  # PyMuPDF
    PYMUPDF_OK = True
except ImportError:
    PYMUPDF_OK = False

try:
    import pytesseract
    from PIL import Image
    OCR_OK = True
except ImportError:
    OCR_OK = False

# ============ 配置 ============

SKILL_DIR = Path(__file__).parent.parent
DEFAULT_CONFIG = SKILL_DIR / "config.json"
OUTPUT_DIR = Path.home() / "Documents" / "传票日程"

# 提取提示词模板
EXTRACT_PROMPT_TEMPLATE = """你是一个专业的法律文书解析助手。请从以下传票文本中提取结构化信息。

## 需要提取的字段（全部精确提取，值不可虚构，无法提取的填 null）：

| 字段名 | 说明 | 示例 |
|--------|------|------|
| court_name | 法院全称 | 北京市朝阳区人民法院 |
| case_number | 案号 | (2024)京0105民初12345号 |
| litigant_name | 被传唤人（原告/被告）姓名 | 张三 |
| litigant_id | 被传唤人身份证号（若有） | 110101199001011234 |
| dispute_type | 纠纷类型/案由 | 民间借贷纠纷 |
| judge_name | 法官/审判员姓名 | 李四 |
| court_room | 应到处所/审判庭 | 第七法庭 |
| hearing_date | 开庭日期（YYYY-MM-DD） | 2024-06-15 |
| hearing_time | 开庭时间（HH:MM:SS，精确到秒） | 09:30:00 |
| hearing_datetime | 开庭完整时间（ISO8601，北京时间） | 2024-06-15T09:30:00+08:00 |
| contact_phone | 联系电话 | 010-12345678 |
| litigation_amount | 诉讼金额（若有，带单位） | 50000元 |
| raw_hearing_time | 原始时间文本 | 2024年6月15日9时30分 |

## 输出格式（严格 JSON，无其他文字）：
{
  "court_name": "...",
  "case_number": "...",
  "litigant_name": "...",
  "litigant_id": null,
  "dispute_type": "...",
  "judge_name": "...",
  "court_room": "...",
  "hearing_date": "...",
  "hearing_time": "...",
  "hearing_datetime": "...",
  "contact_phone": "...",
  "litigation_amount": null,
  "raw_hearing_time": "..."
}

## 传票文本内容：
---
{text}
---

请直接输出 JSON，不要有任何其他内容。"""

# ============ 文本提取 ============

def extract_text_from_pdf(file_path: str) -> Optional[str]:
    """从 PDF 提取文本，优先 pdfplumber，回退 pymupdf，再回退 OCR"""
    path = Path(file_path)

    # 方法1: pdfplumber
    if PDFPLUMBER_OK:
        try:
            texts = []
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    t = page.extract_text()
                    if t:
                        texts.append(t)
            result = "\n".join(texts)
            if result and _has_chinese(result):
                return result
        except Exception as e:
            print(f"  [pdfplumber 失败] {e}", file=sys.stderr)

    # 方法2: pymupdf
    if PYMUPDF_OK:
        try:
            doc = fitz.open(path)
            texts = []
            for page in doc:
                t = page.get_text()
                if t:
                    texts.append(t)
            doc.close()
            result = "\n".join(texts)
            if result and _has_chinese(result):
                return result
        except Exception as e:
            print(f"  [pymupdf 失败] {e}", file=sys.stderr)

    # 方法3: OCR（转为图片后）
    if OCR_OK:
        print("  [info] 文本提取质量不足，切换到 OCR 模式...", file=sys.stderr)
        return extract_text_from_image_ocr(path)

    return None


def extract_text_from_image(file_path: str) -> Optional[str]:
    """从图片提取文本"""
    path = Path(file_path)
    if not path.exists():
        return None

    if OCR_OK:
        return extract_text_from_image_ocr(path)
    else:
        print("  [error] 需要安装 pytesseract 和 tesseract OCR 引擎", file=sys.stderr)
        return None


def extract_text_from_image_ocr(path: Path) -> Optional[str]:
    """使用 pytesseract 对图片进行 OCR"""
    if not OCR_OK:
        return None
    try:
        img = Image.open(path)
        # 转为 RGB（去 alpha 通道）
        if img.mode not in ("L", "RGB"):
            img = img.convert("RGB")
        # 识别中文
        text = pytesseract.image_to_string(img, lang="chi_sim+eng")
        if text and _has_chinese(text):
            return text
        # 尝试只英文
        text_en = pytesseract.image_to_string(img, lang="eng")
        return text_en if text_en else None
    except Exception as e:
        print(f"  [OCR 失败] {e}", file=sys.stderr)
        return None


def _has_chinese(text: str) -> bool:
    """判断文本是否包含中文"""
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


# ============ LLM 解析 ============

def call_llm(text: str, api_key: str, model: str, provider: str) -> Optional[dict]:
    """调用 LLM API 提取结构化字段"""
    prompt = EXTRACT_PROMPT_TEMPLATE.format(text=text[:8000])  # 限制 token

    if provider in ("openai", "siliconflow", "zhipu", "deepseek", "qwen"):
        return _call_openai_compatible(prompt, api_key, model, provider)
    elif provider == "anthropic":
        return _call_anthropic(prompt, api_key, model)
    else:
        print(f"  [error] 不支持的 provider: {provider}", file=sys.stderr)
        return None


def _call_openai_compatible(prompt: str, api_key: str, model: str, provider: str) -> Optional[dict]:
    """调用 OpenAI 兼容 API"""
    import urllib.request
    import urllib.error

    base_urls = {
        "openai": "https://api.openai.com/v1",
        "siliconflow": "https://api.siliconflow.cn/v1",
        "zhipu": "https://open.bigmodel.cn/api/paas/v4",
        "deepseek": "https://api.deepseek.com/v1",
        "qwen": "https://dashscope.aliyuncs.com/compatible-mode/v1",
    }
    base_url = base_urls.get(provider, "https://api.openai.com/v1")

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
        "max_tokens": 2048,
    }

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["choices"][0]["message"]["content"]
            # 尝试从 markdown 代码块中提取
            match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
            if match:
                content = match.group(1)
            # 直接找 JSON 对象
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if match:
                result = json.loads(match.group(0))
                return _normalize_result(result)
    except Exception as e:
        print(f"  [LLM API 失败] {e}", file=sys.stderr)

    return None


def _call_anthropic(prompt: str, api_key: str, model: str) -> Optional[dict]:
    """调用 Anthropic Claude API"""
    import urllib.request

    payload = {
        "model": model or "claude-opus-4-6",
        "max_tokens": 2048,
        "messages": [{"role": "user", "content": prompt}],
    }

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["content"][0]["text"]
            match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
            if match:
                content = match.group(1)
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if match:
                result = json.loads(match.group(0))
                return _normalize_result(result)
    except Exception as e:
        print(f"  [Claude API 失败] {e}", file=sys.stderr)

    return None


def _normalize_result(result: dict) -> dict:
    """规范化解析结果"""
    # 尝试从 hearing_date + hearing_time 合成 hearing_datetime
    date = result.get("hearing_date", "")
    time_str = result.get("hearing_time", "")
    if date and time_str and not result.get("hearing_datetime"):
        try:
            dt_str = f"{date}T{time_str}+08:00"
            dt = datetime.fromisoformat(dt_str)
            result["hearing_datetime"] = dt.isoformat()
        except Exception:
            pass

    return result


# ============ 备用正则提取（无 LLM 时）===========

def extract_by_regex(text: str) -> dict:
    """纯正则提取（无 LLM 时的回退方案）"""
    result = {
        "court_name": None,
        "case_number": None,
        "litigant_name": None,
        "litigant_id": None,
        "dispute_type": None,
        "judge_name": None,
        "court_room": None,
        "hearing_date": None,
        "hearing_time": None,
        "hearing_datetime": None,
        "contact_phone": None,
        "litigation_amount": None,
        "raw_hearing_time": None,
    }

    # 案号
    m = re.search(r"[（(]\d{4}[）)]\S+?[\u4e00-\u9fa5]{2}\d+号", text)
    if not m:
        m = re.search(r"\d{4}[年\-]\d{1,2}[月\-]\d{1,2}[日]?\s*\S+?号", text)
    if m:
        result["case_number"] = m.group(0).strip()

    # 法院
    m = re.search(r"([^\n，。]*?法院)", text)
    if m:
        result["court_name"] = m.group(1).strip()

    # 被传唤人
    for pattern in [
        r"被传唤人[：:\s]*([^\n，。]+)",
        r"被告[：:\s]*([^\n，。]+)",
        r"原告[：:\s]*([^\n，。]+)",
        r"当事人[：:\s]*([^\n，。]+)",
    ]:
        m = re.search(pattern, text)
        if m:
            result["litigant_name"] = m.group(1).strip()[:20]
            break

    # 法官/承办人
    for pattern in [
        r"审判员[：:\s]*([^\n，。]+)",
        r"审判长[：:\s]*([^\n，。]+)",
        r"法官[：:\s]*([^\n，。]+)",
        r"承办人[：:\s]*([^\n，。]+)",
    ]:
        m = re.search(pattern, text)
        if m:
            result["judge_name"] = m.group(1).strip()[:10]
            break

    # 联系电话
    m = re.search(r"电话[：:\s]*([1][3-9]\d{9}|0\d{2,3}[-]?\d{7,8})", text)
    if m:
        result["contact_phone"] = m.group(1).strip()

    # 应到处所
    for pattern in [
        r"应到处所[：:\s]*([^\n，。]+)",
        r"应到地点[：:\s]*([^\n，。]+)",
        r"审判庭[：:\s]*([^\n，。]+)",
        r"第([一二三四五六七八九十百零\d]+)审判庭",
    ]:
        m = re.search(pattern, text)
        if m:
            result["court_room"] = m.group(0).split("：", 1)[-1].strip() or m.group(0).strip()
            break

    # 案由
    m = re.search(r"案由[：:\s]*([^\n，。]+)", text)
    if m:
        result["dispute_type"] = m.group(1).strip()

    # 开庭时间（精确到秒）
    time_patterns = [
        r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*(\d{1,2})[时点:：](\d{1,2})[分]?(\d{0,2})[秒]?",
        r"定于\s*(\d{4})[年\-](\d{1,2})[月\-](\d{1,2})日\s*(\d{1,2})[时点:：](\d{1,2})",
    ]
    for tp in time_patterns:
        m = re.search(tp, text)
        if m:
            year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
            hour = int(m.group(4))
            minute = int(m.group(5))
            second = int(m.group(6)) if len(m.groups()) > 5 and m.group(6) else 0

            result["raw_hearing_time"] = f"{year}年{month}月{day}日{hour}时{minute}分"
            result["hearing_date"] = f"{year:04d}-{month:02d}-{day:02d}"
            result["hearing_time"] = f"{hour:02d}:{minute:02d}:{second:02d}"
            result["hearing_datetime"] = (
                f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}+08:00"
            )
            break

    # 诉讼金额
    m = re.search(r"诉讼标的[：:\s]*(\d+[,，]?\d*\.?\d*)\s*元", text)
    if m:
        result["litigation_amount"] = m.group(1) + "元"

    return result


# ============ ICS 日历生成 ============

def generate_ics(info: dict, output_path: Path, reminder_minutes: int = 30) -> Path:
    """生成 ICS 日历文件"""
    # 解析时间
    dt = None
    if info.get("hearing_datetime"):
        try:
            dt = datetime.fromisoformat(info["hearing_datetime"].replace("Z", "+00:00"))
        except Exception:
            pass
    elif info.get("hearing_date"):
        try:
            # 尝试hearing_date + hearing_time
            time_str = info.get("hearing_time", "09:00:00")
            dt_str = f"{info['hearing_date']}T{time_str}"
            dt = datetime.fromisoformat(dt_str).replace(tzinfo=timezone(timedelta(hours=8)))
        except Exception:
            pass

    if dt is None:
        # 默认时间（当前时间+1天）
        dt = datetime.now(timezone(timedelta(hours=8))) + timedelta(days=1)
        dt = dt.replace(hour=9, minute=30, second=0)

    # 结束时间 = 开始时间 + 2小时
    dt_end = dt + timedelta(hours=2)

    case_number = info.get("case_number", "未知案号")
    litigant = info.get("litigant_name", "")
    court_name = info.get("court_name", "")
    court_room = info.get("court_room", "")
    dispute_type = info.get("dispute_type", "")
    judge_name = info.get("judge_name", "")
    phone = info.get("contact_phone", "")

    # 描述
    description_parts = []
    if court_name:
        description_parts.append(f"法院: {court_name}")
    if dispute_type:
        description_parts.append(f"案由: {dispute_type}")
    if judge_name:
        description_parts.append(f"审判员: {judge_name}")
    if phone:
        description_parts.append(f"电话: {phone}")
    if court_room:
        description_parts.append(f"地点: {court_room}")
    if litigant:
        description_parts.append(f"被传唤人: {litigant}")
    description_parts.append(f"案号: {case_number}")

    desc = " | ".join(description_parts)

    # 事件标题
    time_str = dt.strftime("%m/%d %H:%M")
    title = f"🔔 开庭传票 - {case_number}"
    if court_room:
        title += f" {court_room}"

    uid = str(uuid.uuid4())

    # ICS 文件内容
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Court Summons Parser//CN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART;TZID=Asia/Shanghai:{dt.strftime('%Y%m%dT%H%M%S')}",
        f"DTEND;TZID=Asia/Shanghai:{dt_end.strftime('%Y%m%dT%H%M%S')}",
        f"SUMMARY:{title}",
        f"LOCATION:{court_room or court_name or ''}",
        f"DESCRIPTION:{desc}",
        "STATUS:CONFIRMED",
        "BEGIN:VALARM",
        f"TRIGGER:-PT{reminder_minutes}M",
        "ACTION:DISPLAY",
        "DESCRIPTION:开庭提醒",
        "END:VALARM",
        "BEGIN:VALARM",
        "TRIGGER:-P1D",
        "ACTION:DISPLAY",
        "DESCRIPTION:开庭提醒（提前1天）",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
    ]

    ics_content = "\r\n".join(lines)
    output_path.write_text(ics_content, encoding="utf-8")
    return output_path


# ============ 配置文件 ============

def load_config(config_path: Path = None) -> dict:
    """加载配置文件"""
    if config_path is None:
        config_path = DEFAULT_CONFIG
    if config_path.exists():
        try:
            return json.loads(config_path.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"  [warn] 配置文件读取失败: {e}", file=sys.stderr)
    return {}


def get_api_creds(config: dict, args) -> tuple:
    """获取 API 凭证"""
    # 命令行参数优先
    if args.api_key:
        return args.api_key, args.model or config.get("default_model", "gpt-4o"), args.provider or config.get("default_api_provider", "openai")

    # 从配置文件读取
    provider = args.provider or config.get("default_api_provider", "openai")
    provider_config = config.get(provider, {})
    api_key = provider_config.get("api_key", "")
    model = provider_config.get("model", "")

    if not api_key:
        print(f"  [error] 未找到 API Key，请通过 --api-key 参数提供，或在 config.json 中配置", file=sys.stderr)
        return None, None, None

    return api_key, model, provider


# ============ 主流程 ============

def parse_and_generate(file_path: str, args) -> dict:
    """解析传票文件，提取字段，生成日历"""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {file_path}")

    suffix = path.suffix.lower()

    # 1. 提取文本
    print(f"  [1/4] 提取文本中...", file=sys.stderr)
    if suffix == ".pdf":
        raw_text = extract_text_from_pdf(file_path)
    elif suffix in (".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".heic", ".webp"):
        raw_text = extract_text_from_image(file_path)
    else:
        raise ValueError(f"不支持的文件格式: {suffix}")

    if not raw_text:
        raise ValueError("文本提取失败，文件可能为空或无法读取")

    # 打印提取的文本摘要
    preview = raw_text[:300].replace("\n", " ").strip()
    print(f"  [文本摘要] {preview}...", file=sys.stderr)

    # 2. 加载配置和凭证
    config = load_config()
    api_key, model, provider = get_api_creds(config, args)

    # 3. 提取字段
    print(f"  [2/4] 解析字段中（provider={provider}, model={model}）...", file=sys.stderr)
    if api_key and model:
        info = call_llm(raw_text, api_key, model, provider)
        if info is None:
            print("  [warn] LLM 解析失败，回退到正则提取", file=sys.stderr)
            info = extract_by_regex(raw_text)
    else:
        print("  [info] 未配置 LLM，使用正则提取", file=sys.stderr)
        info = extract_by_regex(raw_text)

    info["_raw_text"] = raw_text

    # 4. 生成日历
    print(f"  [3/4] 生成日历文件中...", file=sys.stderr)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    case_number = info.get("case_number", "未知案号")
    litigant = info.get("litigant_name", "未知人员")
    date_str = info.get("hearing_date", "未知日期").replace("-", "")

    safe_case = re.sub(r'[\\/:*?"<>|]', '_', case_number)[:50]
    safe_litigant = re.sub(r'[\\/:*?"<>|]', '_', litigant)[:20]

    base_name = f"{safe_case}_{safe_litigant}_{date_str}"

    ics_path = OUTPUT_DIR / f"{base_name}.ics"
    json_path = OUTPUT_DIR / f"{base_name}.json"

    reminder_minutes = config.get("calendar", {}).get("reminder_minutes", 30)
    generate_ics(info, ics_path, reminder_minutes)

    # 保存 JSON
    save_info = {k: v for k, v in info.items() if not k.startswith("_")}
    json_path.write_text(json.dumps(save_info, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"  [4/4] 完成！", file=sys.stderr)
    print(f"\n✅ 传票解析成功", file=sys.stderr)
    print(f"   案号: {info.get('case_number', '未找到')}", file=sys.stderr)
    print(f"   被传唤人: {info.get('litigant_name', '未找到')}", file=sys.stderr)
    print(f"   法院: {info.get('court_name', '未找到')}", file=sys.stderr)
    print(f"   开庭时间: {info.get('hearing_datetime') or info.get('raw_hearing_time', '未找到')}", file=sys.stderr)
    print(f"   应到处所: {info.get('court_room', '未找到')}", file=sys.stderr)
    print(f"   法官: {info.get('judge_name', '未找到')}", file=sys.stderr)
    print(f"   联系电话: {info.get('contact_phone', '未找到')}", file=sys.stderr)
    print(f"\n📅 日历文件: {ics_path}", file=sys.stderr)
    print(f"📄 JSON摘要: {json_path}", file=sys.stderr)

    return {"info": info, "ics_path": str(ics_path), "json_path": str(json_path)}


# ============ CLI ============

def main():
    parser = argparse.ArgumentParser(
        description="传票智能解析：从 PDF 或图片中提取传票字段，生成日历日程",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("file", help="传票 PDF 或图片文件路径")
    parser.add_argument("--api-key", help="LLM API Key（优先于配置文件）")
    parser.add_argument("--model", help="使用的模型名称")
    parser.add_argument("--provider", choices=["openai", "anthropic", "siliconflow", "zhipu", "deepseek", "qwen"],
                        help="API 提供商")
    parser.add_argument("--no-llm", action="store_true", help="强制使用正则提取（不使用 LLM）")
    parser.add_argument("--output", help="输出目录（默认 ~/Documents/传票日程）")
    parser.add_argument("--reminder", type=int, default=30, help="提醒时间（分钟，默认30）")
    args = parser.parse_args()

    if args.output:
        global OUTPUT_DIR
        OUTPUT_DIR = Path(args.output)

    try:
        result = parse_and_generate(args.file, args)
        # 打印结构化结果供其他程序调用
        print(json.dumps(result, ensure_ascii=False))
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
