---
name: calendar-importer
description: 传票日历导入技能。将 court-summons-parser 生成的 JSON 或 ICS 文件直接写入系统日历（Windows Outlook / Google Calendar / 手机日历），也可手动录入开庭信息创建日程。支持通过 Tailscale、邮件、HTTP服务器+二维码等方式导入到 Android/iOS 手机日历。
license: Proprietary
---

# 日历导入技能

## 功能概述

将传票解析结果（JSON）或 `.ics` 文件导入系统日历，支持：
- **Windows Outlook** — win32com 原生写入（推荐）
- **Windows Calendar** — 通过 URI scheme 创建
- **Google Calendar** — API 写入（需配置）
- **手机日历（Android/iOS）** — 通过 Tailscale、邮件、HTTP服务器+二维码导入
- **.ics 文件** — 双击打开日历 App 导入

## 快速使用

### 方式一：从 JSON 自动读取并写入日历
```bash
python ~/.claude/skills/calendar-importer/scripts/calendar_importer.py --from-json ~/Documents/传票日程/某案号_某人_20240615.json
```

### 方式二：指定参数直接创建（无需解析）
```bash
python ~/.claude/skills/calendar-importer/scripts/calendar_importer.py \
  --title "开庭：民间借贷纠纷" \
  --datetime "2024-06-15T09:30:00" \
  --location "第七法庭" \
  --description "案号:(2024)京0105民初12345号 法院:朝阳区法院"
```

### 方式三：双击 ICS 文件
系统默认日历 App 会自动打开并导入事件。

### 方式四：命令行交互录入
```bash
python ~/.claude/skills/calendar-importer/scripts/calendar_importer.py --interactive
```

### 方式五：导入到手机日历（Android/iOS）

**自动选择传输方式（推荐）**：
```bash
python ~/.claude/skills/calendar-importer/scripts/phone_calendar.py <ICS文件路径>
```

**通过 Tailscale 传输**：
```bash
python ~/.claude/skills/calendar-importer/scripts/phone_calendar.py <ICS文件路径> --method tailscale
```

**通过邮件发送**：
```bash
python ~/.claude/skills/calendar-importer/scripts/phone_calendar.py <ICS文件路径> \
  --method email \
  --email your@email.com \
  --smtp-user your@email.com \
  --smtp-pass "your_password"
```

**通过 HTTP 服务器 + 二维码**：
```bash
python ~/.claude/skills/calendar-importer/scripts/phone_calendar.py <ICS文件路径> \
  --method http \
  --qrcode
```

手机收到 ICS 文件后，点击文件即可自动导入到系统日历（Android 和 iOS 原生支持）。

## JSON 输入格式

court-summons-parser 生成的 JSON 文件可直接传入：

```json
{
  "case_number": "(2024)京0105民初12345号",
  "court_name": "北京市朝阳区人民法院",
  "litigant_name": "张三",
  "dispute_type": "民间借贷纠纷",
  "judge_name": "李四",
  "court_room": "第七法庭",
  "hearing_datetime": "2024-06-15T09:30:00+08:00",
  "contact_phone": "010-65432101"
}
```

## 日历写入优先级

1. **Outlook**（win32com）— 最完整，支持提醒、位置、附件
2. **Google Calendar**（API）— 云端同步，支持多设备
3. **Windows Calendar**（URI）— 系统原生，无需 Outlook

## 依赖安装

### 自动安装（推荐）

```bash
python ~/.claude/skills/calendar-importer/scripts/setup.py
```

安装脚本会自动：
1. 检查并安装 `pywin32`（Outlook 集成）
2. 可选安装 `google-api-python-client`（Google Calendar）
3. 使用清华镜像源加速下载

### 手动安装

```bash
# Outlook 集成（推荐）
pip install pywin32 -i https://pypi.tuna.tsinghua.edu.cn/simple

# Google Calendar（可选）
pip install google-api-python-client google-auth-oauthlib -i https://pypi.tuna.tsinghua.edu.cn/simple
```

**依赖说明**：
- `pywin32` - Windows COM 接口，用于 Outlook 原生集成
- `google-api-python-client` - Google Calendar API 客户端
- `google-auth-oauthlib` - Google OAuth 认证

**验证安装**：
```bash
python -c "import win32com.client; print('pywin32 ok')"
python -c "from googleapiclient.discovery import build; print('google-api ok')"
```

## 配置文件

`~/.claude/skills/calendar-importer/config.json`：

```json
{
  "default_calendar": "outlook",
  "outlook": {
    "reminder_minutes": 30,
    "all_day": false
  },
  "google_calendar": {
    "credentials_file": "",
    "token_file": "",
    "calendar_id": "primary"
  },
  "ics_default_open": true
}
```
