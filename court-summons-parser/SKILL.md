---
name: court-summons-parser
description: 传票智能解析技能。接收PDF或图片格式的传票，自动识别提取时间（精确到秒）、应到处所、被传唤人、案号、纠纷类型、法官姓名、联系电话等信息，并生成日历日程文件（.ics）。用户上传传票后直接调用。
license: Proprietary
---

# 传票智能解析 - 快速开始

## 一键使用

上传传票 PDF 或图片后，直接运行：

```bash
python ~/.claude/skills/court-summons-parser/scripts/summons_parser.py <文件路径>
```

或传入配置好的 LLM API Key（优先使用用户指定的，未指定则读取配置文件）：

```bash
python ~/.claude/skills/court-summons-parser/scripts/summons_parser.py <文件路径> --api-key YOUR_KEY --model gpt-4o
```

## 功能概述

- 支持 PDF 和图片（JPG/PNG/HEIC）格式
- 自动 OCR 识别扫描件
- 精确提取：开庭时间（含秒）、应到处所、被传唤人、案号、纠纷类型、法官姓名、联系电话、法院名称
- 输出结构化 JSON + 日历 .ics 文件

## 传票关键字段说明

| 字段 | 说明 | 示例 |
|------|------|------|
| `court_name` | 法院名称 | 北京市朝阳区人民法院 |
| `case_number` | 案号 | (2024)京0105民初12345号 |
| `litigant_name` | 被传唤人 | 张三 |
| `litigant_id` | 被传唤人身份证号（若有） | 110101199001011234 |
| `dispute_type` | 纠纷类型 | 民间借贷纠纷 / 建设工程合同纠纷 |
| `judge_name` | 法官姓名 | 李四 |
| `court_room` | 审判庭/应到处所 | 第七法庭 / 第3审判庭 |
| `hearing_time` | 开庭时间（ISO8601） | 2024-06-15T09:30:00 |
| `hearing_time_text` | 开庭时间（原始文本） | 2024年6月15日9时30分 |
| `contact_phone` | 联系电话 | 010-12345678 |
| `litigation_amount` | 诉讼金额（若有） | 50000.00元 |

## 工作流程

```
用户上传传票
    │
    ▼
文本提取（PDF → pdfplumber / 图片 → OCR）
    │
    ▼
LLM 结构化提取（JSON 字段）
    │
    ▼
生成 .ics 日历文件（带事件提醒）
    │
    ▼
输出：JSON摘要 + .ics文件路径
```

## 配置文件

配置文件位于 `~/.claude/skills/court-summons-parser/config.json`：

```json
{
  "default_api_provider": "openai",
  "openai": {
    "api_key": "",
    "model": "gpt-4o",
    "base_url": "https://api.openai.com/v1"
  },
  "anthropic": {
    "api_key": "",
    "model": "claude-opus-4-6"
  },
  "zhipu": {
    "api_key": "",
    "model": "glm-4-flash"
  },
  "siliconflow": {
    "api_key": "",
    "model": "Qwen/Qwen2.5-72B-Instruct"
  },
  "calendar": {
    "reminder_minutes": 30,
    "output_dir": "~/Documents/传票日程"
  }
}
```

## 输出示例

解析成功后，会在配置目录生成：

```
~/Documents/传票日程/
├── (2024)京0105民初12345号_张三_20240615.json
└── (2024)京0105民初12345号_张三_20240615.ics
```

.ics 文件包含：
- 事件标题：🔔 传票开庭提醒 - [案号]
- 开始时间：开庭时间（含秒）
- 结束时间：开庭时间 + 2小时
- 地点：审判庭名称
- 描述：被传唤人、纠纷类型、法官、联系电话
- 提醒：开庭前30分钟

## 依赖安装

### 方式一：自动安装（推荐）

```bash
python ~/.claude/skills/court-summons-parser/scripts/setup.py
```

安装脚本会自动：
1. 检查 Python 版本（需要 >= 3.8）
2. 安装 Python 依赖包
3. 检查 Tesseract OCR 引擎
4. 引导配置 LLM API Key

### 方式二：手动安装

#### Python 依赖

```bash
pip install pdfplumber PyMuPDF pytesseract Pillow -i https://pypi.tuna.tsinghua.edu.cn/simple
```

**依赖说明**：
- `pdfplumber` - PDF 文本提取（优先）
- `PyMuPDF` (fitz) - PDF 文本提取（回退）
- `pytesseract` - OCR 引擎 Python 接口
- `Pillow` - 图片处理

#### Tesseract OCR 引擎（必需）

**Windows**:
1. 下载安装包：https://github.com/UB-Mannheim/tesseract/wiki
2. 安装时勾选"中文简体语言包"
3. 添加到 PATH 或在代码中设置路径：
   ```python
   import pytesseract
   pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
   ```

**验证安装**：
```bash
tesseract --version
python -c "import pytesseract; print(pytesseract.get_tesseract_version())"
```

### 可选依赖

如果需要使用特定 LLM API，无需额外安装（脚本使用标准库 `urllib`）。
