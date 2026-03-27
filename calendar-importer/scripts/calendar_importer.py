#!/usr/bin/env python3
# -*- encoding: utf-8 -*-
"""
日历导入器 - 将传票信息写入系统日历
支持 Windows Outlook / Google Calendar / ICS 文件 / 手机日历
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
from email import encoders
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict

# ============ 配置 ============

SKILL_DIR = Path(__file__).parent.parent
CONFIG_FILE = SKILL_DIR / "config.json"

# ============ Outlook 集成（win32com）============

def import_to_outlook(event_data: dict) -> bool:
    """使用 win32com 写入 Outlook 日历"""
    try:
        import win32com.client
        import pythoncom
    except ImportError:
        print("  [error] 需要安装 pywin32: pip install pywin32", file=sys.stderr)
        return False

    try:
        pythoncom.CoInitialize()
        outlook = win32com.client.Dispatch("Outlook.Application")
        namespace = outlook.GetNamespace("MAPI")

        # 获取默认日历文件夹
        calendar_folder = namespace.GetDefaultFolder(9)  # 9 = olFolderCalendar

        # 创建约会项
        appointment = calendar_folder.Items.Add(1)  # 1 = olAppointmentItem

        # 设置基本信息
        appointment.Subject = event_data.get("title", "开庭传票")
        appointment.Location = event_data.get("location", "")
        appointment.Body = event_data.get("description", "")

        # 设置时间
        start_dt = event_data.get("start_datetime")
        if isinstance(start_dt, str):
            start_dt = datetime.fromisoformat(start_dt.replace("Z", "+00:00"))

        # Outlook 需要本地时间（不带时区）
        if start_dt.tzinfo:
            start_dt = start_dt.astimezone().replace(tzinfo=None)

        appointment.Start = start_dt

        # 结束时间（默认+2小时）
        end_dt = event_data.get("end_datetime")
        if end_dt:
            if isinstance(end_dt, str):
                end_dt = datetime.fromisoformat(end_dt.replace("Z", "+00:00"))
            if end_dt.tzinfo:
                end_dt = end_dt.astimezone().replace(tzinfo=None)
        else:
            end_dt = start_dt + timedelta(hours=2)

        appointment.End = end_dt

        # 提醒
        reminder_minutes = event_data.get("reminder_minutes", 30)
        if reminder_minutes:
            appointment.ReminderSet = True
            appointment.ReminderMinutesBeforeStart = reminder_minutes

        # 保存
        appointment.Save()

        print(f"✅ 已写入 Outlook 日历", file=sys.stderr)
        print(f"   标题: {appointment.Subject}", file=sys.stderr)
        print(f"   时间: {appointment.Start}", file=sys.stderr)
        print(f"   地点: {appointment.Location}", file=sys.stderr)

        return True

    except Exception as e:
        print(f"  [error] Outlook 写入失败: {e}", file=sys.stderr)
        return False
    finally:
        pythoncom.CoUninitialize()


# ============ Google Calendar 集成 ============

def import_to_google_calendar(event_data: dict, config: dict) -> bool:
    """使用 Google Calendar API 写入"""
    try:
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
    except ImportError:
        print("  [error] 需要安装 google-api-python-client: pip install google-api-python-client google-auth-oauthlib", file=sys.stderr)
        return False

    SCOPES = ['https://www.googleapis.com/auth/calendar']

    creds_file = config.get("google_calendar", {}).get("credentials_file", "")
    token_file = config.get("google_calendar", {}).get("token_file", "")
    calendar_id = config.get("google_calendar", {}).get("calendar_id", "primary")

    if not creds_file or not Path(creds_file).exists():
        print("  [error] 未配置 Google Calendar credentials_file", file=sys.stderr)
        return False

    creds = None
    if token_file and Path(token_file).exists():
        creds = Credentials.from_authorized_user_file(token_file, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(creds_file, SCOPES)
            creds = flow.run_local_server(port=0)

        if token_file:
            Path(token_file).write_text(creds.to_json())

    try:
        service = build('calendar', 'v3', credentials=creds)

        # 构建事件
        start_dt = event_data.get("start_datetime")
        if isinstance(start_dt, str):
            start_dt = datetime.fromisoformat(start_dt.replace("Z", "+00:00"))

        end_dt = event_data.get("end_datetime")
        if end_dt:
            if isinstance(end_dt, str):
                end_dt = datetime.fromisoformat(end_dt.replace("Z", "+00:00"))
        else:
            end_dt = start_dt + timedelta(hours=2)

        event = {
            'summary': event_data.get("title", "开庭传票"),
            'location': event_data.get("location", ""),
            'description': event_data.get("description", ""),
            'start': {
                'dateTime': start_dt.isoformat(),
                'timeZone': 'Asia/Shanghai',
            },
            'end': {
                'dateTime': end_dt.isoformat(),
                'timeZone': 'Asia/Shanghai',
            },
            'reminders': {
                'useDefault': False,
                'overrides': [
                    {'method': 'popup', 'minutes': event_data.get("reminder_minutes", 30)},
                    {'method': 'popup', 'minutes': 24 * 60},  # 1天前
                ],
            },
        }

        result = service.events().insert(calendarId=calendar_id, body=event).execute()

        print(f"✅ 已写入 Google Calendar", file=sys.stderr)
        print(f"   事件链接: {result.get('htmlLink')}", file=sys.stderr)

        return True

    except Exception as e:
        print(f"  [error] Google Calendar 写入失败: {e}", file=sys.stderr)
        return False


# ============ Windows Calendar URI ============

def import_to_windows_calendar(event_data: dict) -> bool:
    """使用 Windows Calendar URI scheme"""
    try:
        start_dt = event_data.get("start_datetime")
        if isinstance(start_dt, str):
            start_dt = datetime.fromisoformat(start_dt.replace("Z", "+00:00"))

        # Windows Calendar URI 格式
        # ms-calendar:new?subject=xxx&starttime=xxx&location=xxx
        import urllib.parse

        params = {
            "subject": event_data.get("title", "开庭传票"),
            "starttime": start_dt.strftime("%Y-%m-%dT%H:%M:%S"),
            "location": event_data.get("location", ""),
            "details": event_data.get("description", ""),
        }

        uri = "ms-calendar:new?" + urllib.parse.urlencode(params)

        # 打开 URI
        subprocess.run(["cmd.exe", "/c", "start", "", uri], check=True)

        print(f"✅ 已打开 Windows Calendar", file=sys.stderr)
        return True

    except Exception as e:
        print(f"  [error] Windows Calendar 打开失败: {e}", file=sys.stderr)
        return False


# ============ ICS 文件导入 ============

def open_ics_file(ics_path: Path) -> bool:
    """双击打开 ICS 文件"""
    if not ics_path.exists():
        print(f"  [error] ICS 文件不存在: {ics_path}", file=sys.stderr)
        return False

    try:
        # Windows: 使用 start 命令
        subprocess.run(["cmd.exe", "/c", "start", "", str(ics_path)], check=True)
        print(f"✅ 已打开 ICS 文件: {ics_path}", file=sys.stderr)
        return True
    except Exception as e:
        print(f"  [error] 打开 ICS 失败: {e}", file=sys.stderr)
        return False


# ============ JSON 解析 ============

def parse_json_to_event(json_path: Path) -> dict:
    """从 court-summons-parser 的 JSON 解析事件数据"""
    data = json.loads(json_path.read_text(encoding="utf-8"))

    case_number = data.get("case_number", "未知案号")
    court_name = data.get("court_name", "")
    litigant = data.get("litigant_name", "")
    court_room = data.get("court_room", "")
    dispute_type = data.get("dispute_type", "")
    judge_name = data.get("judge_name", "")
    phone = data.get("contact_phone", "")

    # 标题
    title = f"🔔 开庭传票 - {case_number}"
    if court_room:
        title += f" {court_room}"

    # 描述
    desc_parts = []
    if court_name:
        desc_parts.append(f"法院: {court_name}")
    if dispute_type:
        desc_parts.append(f"案由: {dispute_type}")
    if judge_name:
        desc_parts.append(f"审判员: {judge_name}")
    if phone:
        desc_parts.append(f"电话: {phone}")
    if litigant:
        desc_parts.append(f"被传唤人: {litigant}")
    desc_parts.append(f"案号: {case_number}")

    description = "\n".join(desc_parts)

    # 时间
    hearing_dt = data.get("hearing_datetime")
    if not hearing_dt:
        # 尝试从 date + time 合成
        date_str = data.get("hearing_date", "")
        time_str = data.get("hearing_time", "09:00:00")
        if date_str:
            hearing_dt = f"{date_str}T{time_str}+08:00"

    if not hearing_dt:
        raise ValueError("无法解析开庭时间")

    return {
        "title": title,
        "location": court_room or court_name or "",
        "description": description,
        "start_datetime": hearing_dt,
        "reminder_minutes": 30,
    }


# ============ 配置加载 ============

def load_config() -> dict:
    """加载配置"""
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "default_calendar": "outlook",
        "outlook": {"reminder_minutes": 30},
        "google_calendar": {
            "credentials_file": "",
            "token_file": "",
            "calendar_id": "primary"
        },
        "ics_default_open": True,
    }


# ============ 主流程 ============

def main():
    parser = argparse.ArgumentParser(
        description="日历导入器：将传票信息写入系统日历",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # 输入方式
    input_group = parser.add_mutually_exclusive_group()
    input_group.add_argument("--from-json", help="从 JSON 文件读取（court-summons-parser 输出）")
    input_group.add_argument("--from-ics", help="打开 ICS 文件")
    input_group.add_argument("--interactive", action="store_true", help="交互式录入")

    # 手动参数
    parser.add_argument("--title", help="事件标题")
    parser.add_argument("--datetime", help="开始时间（ISO8601）")
    parser.add_argument("--location", help="地点")
    parser.add_argument("--description", help="描述")
    parser.add_argument("--reminder", type=int, default=30, help="提醒分钟数")

    # 日历选择
    parser.add_argument("--calendar", choices=["outlook", "google", "windows", "ics"],
                        help="指定日历类型（默认从配置读取）")

    args = parser.parse_args()

    config = load_config()

    # 确定事件数据
    event_data = None

    if args.from_json:
        json_path = Path(args.from_json)
        if not json_path.exists():
            print(f"  [error] JSON 文件不存在: {json_path}", file=sys.stderr)
            sys.exit(1)
        event_data = parse_json_to_event(json_path)

    elif args.from_ics:
        ics_path = Path(args.from_ics)
        success = open_ics_file(ics_path)
        sys.exit(0 if success else 1)

    elif args.interactive:
        print("交互式录入开庭信息：")
        title = input("事件标题: ").strip() or "开庭传票"
        datetime_str = input("开庭时间（YYYY-MM-DD HH:MM）: ").strip()
        location = input("地点: ").strip()
        description = input("描述: ").strip()

        if not datetime_str:
            print("  [error] 必须提供开庭时间", file=sys.stderr)
            sys.exit(1)

        # 解析时间
        try:
            dt = datetime.strptime(datetime_str, "%Y-%m-%d %H:%M")
            dt = dt.replace(tzinfo=timezone(timedelta(hours=8)))
            datetime_str = dt.isoformat()
        except ValueError:
            print("  [error] 时间格式错误，应为 YYYY-MM-DD HH:MM", file=sys.stderr)
            sys.exit(1)

        event_data = {
            "title": title,
            "location": location,
            "description": description,
            "start_datetime": datetime_str,
            "reminder_minutes": args.reminder,
        }

    elif args.title and args.datetime:
        event_data = {
            "title": args.title,
            "location": args.location or "",
            "description": args.description or "",
            "start_datetime": args.datetime,
            "reminder_minutes": args.reminder,
        }

    else:
        parser.print_help()
        sys.exit(1)

    # 确定日历类型
    calendar_type = args.calendar or config.get("default_calendar", "outlook")

    # 写入日历
    success = False

    if calendar_type == "outlook":
        success = import_to_outlook(event_data)
    elif calendar_type == "google":
        success = import_to_google_calendar(event_data, config)
    elif calendar_type == "windows":
        success = import_to_windows_calendar(event_data)
    elif calendar_type == "ics":
        print("  [info] ICS 模式需要先生成 ICS 文件，请使用 court-summons-parser", file=sys.stderr)
        success = False

    # 回退策略
    if not success and calendar_type != "outlook":
        print("  [info] 尝试回退到 Outlook...", file=sys.stderr)
        success = import_to_outlook(event_data)

    if not success and calendar_type != "windows":
        print("  [info] 尝试回退到 Windows Calendar...", file=sys.stderr)
        success = import_to_windows_calendar(event_data)

    if success:
        print(json.dumps({"status": "success", "calendar": calendar_type}, ensure_ascii=False))
    else:
        print(json.dumps({"status": "failed"}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
