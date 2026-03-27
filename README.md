# 传票智能解析与日历导入工具

两个配套的 Claude Code Skills，用于智能解析法院传票并自动导入日历。

## 包含的 Skills

### 1. court-summons-parser（传票智能解析）
- 支持 PDF 和图片格式传票
- 自动 OCR 识别
- 精确提取开庭时间、地点、案号等信息
- 生成 JSON 和 ICS 日历文件

### 2. calendar-importer（日历导入）
- 支持 Windows Outlook、Google Calendar
- 支持导入到 Android/iOS 手机日历
- 多种传输方式：Tailscale、邮件、HTTP+二维码

## 安装

将 skill 目录复制到 `~/.claude/skills/` 即可。

## 使用

详见各 skill 目录下的 SKILL.md 文档。

## License

Proprietary
