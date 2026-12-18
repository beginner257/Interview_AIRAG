# -*- coding: utf-8 -*-
"""
去标识化模块：面经入库前统一清洗。
处理项：
  1) 联系方式（手机号 / 邮箱 / 微信 / QQ）
  2) 学校名称（XX大学 / XX学院 → 某高校）
  3) 站内昵称（牛客xxxx号、@某人）
  4) 外链（可能携带用户主页 ID）
  5) 时间粒度（精确到月）
"""
import re

PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
WECHAT_RE = re.compile(r"(微信|vx|VX|v信|wechat|WeChat)\s*[:：]?\s*[A-Za-z0-9_-]{4,20}")
QQ_RE = re.compile(r"QQ\s*[:：]?\s*\d{5,12}", re.I)
SCHOOL_RE = re.compile(r"([\u4e00-\u9fa5]{2,8})(大学|学院)(?!生)")
NC_HANDLE_RE = re.compile(r"牛客\s*\d+\s*号")
AT_RE = re.compile(r"@[\w\u4e00-\u9fa5-]{2,20}")
URL_RE = re.compile(r"https?://[^\s<>\"')]+")
IP_RE = re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")


def mask_schools(text):
    return SCHOOL_RE.sub("某高校", text or "")


def deidentify_text(text):
    """返回 (清洗后文本, 命中计数)。"""
    if not text:
        return "", {}
    hits = {}
    for name, pattern, repl in [
        ("phone", PHONE_RE, "某手机号"),
        ("email", EMAIL_RE, "某邮箱"),
        ("wechat", WECHAT_RE, "微信:某"),
        ("qq", QQ_RE, "QQ:某"),
        ("school", SCHOOL_RE, "某高校"),
        ("nc_handle", NC_HANDLE_RE, "某用户"),
        ("at", AT_RE, "@某用户"),
        ("url", URL_RE, "[链接]"),
        ("ip", IP_RE, "某IP"),
    ]:
        text, n = pattern.subn(repl, text)
        if n:
            hits[name] = hits.get(name, 0) + n
    return text, hits


def month_of(ms):
    """毫秒时间戳 → YYYY-MM（只保留到月）。"""
    try:
        from datetime import datetime
        return datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m")
    except Exception:  # noqa: BLE001
        return ""


def deid_audit(text):
    """入库后复检：返回仍命中的敏感模式列表（应为空）。"""
    found = []
    for name, pattern in [("phone", PHONE_RE), ("email", EMAIL_RE), ("school", SCHOOL_RE),
                          ("nc_handle", NC_HANDLE_RE), ("ip", IP_RE)]:
        if pattern.search(text or ""):
            found.append(name)
    return found
