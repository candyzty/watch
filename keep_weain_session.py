#!/usr/bin/env python3
"""续期 weain.mil.cn 的同一份 unit_token。不读取、不回写新 cookie。"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "config.weain.local.json"
SME_CONFIG = ROOT / "config.json"
LOG_DIR = ROOT / "logs"
PERIOD_URL = "https://www.weain.mil.cn/cg_unit/periodOfToken"
REFERER = "https://www.weain.mil.cn/cggg/jdgg/list.shtml"

HEADERS = {
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Content-Type": "application/json",
    "Referer": REFERER,
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/157.0.0.0 Safari/537.36"
    ),
    "X-Requested-With": "XMLHttpRequest",
    "isEncrypt": "isNotEncrypt",
}


def setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(LOG_DIR / "weain-session.log", encoding="utf-8"),
        ],
    )


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def load_unit_token(path: Path) -> str:
    env = os.environ.get("WEAIN_UNIT_TOKEN", "").strip()
    if env:
        return env
    token = str(load_json(path).get("unit_token") or "").strip()
    if not token or "替换" in token:
        raise FileNotFoundError(
            "缺少 unit_token。请写入 config.weain.local.json，或设置环境变量 WEAIN_UNIT_TOKEN"
        )
    return token


def load_webhook(path: Path) -> str:
    env = os.environ.get("WEBHOOK_URL", "").strip()
    if env:
        return env
    for candidate in (path, SME_CONFIG):
        webhook = str(load_json(candidate).get("webhook_url") or "").strip()
        if webhook:
            return webhook
    return ""


def send_wecom_text(webhook_url: str, content: str) -> None:
    if not webhook_url or "替换" in webhook_url or "可留空" in webhook_url:
        logging.warning("未配置有效 webhook_url，跳过通知")
        return
    payload = {"msgtype": "text", "text": {"content": content[:2000]}}
    try:
        resp = requests.post(webhook_url, json=payload, timeout=20)
        logging.info("企业微信通知状态: %s %s", resp.status_code, resp.text[:200])
    except Exception as e:
        logging.exception("企业微信通知失败: %s", e)


def period_ok(status: int, data: Any) -> bool:
    if status != 200 or not isinstance(data, dict):
        return False
    code = data.get("code")
    return code == 0 or code == "0"


def fetch_period(token: str) -> tuple[int, str]:
    """用 curl 发请求。Python requests 的 TLS 指纹会被 openresty 直接 403。"""
    url = f"{PERIOD_URL}?token={token}&_t={int(time.time() * 1000)}"
    cmd = [
        "curl",
        "-sS",
        "--http1.1",
        "--max-time",
        "30",
        "-w",
        "\n%{http_code}",
        "-H",
        "Accept: application/json, text/javascript, */*; q=0.01",
        "-H",
        "Accept-Language: zh-CN,zh;q=0.9",
        "-H",
        "Content-Type: application/json",
        "-H",
        f"Referer: {REFERER}",
        "-H",
        "User-Agent: " + HEADERS["User-Agent"],
        "-H",
        "X-Requested-With: XMLHttpRequest",
        "-H",
        "isEncrypt: isNotEncrypt",
        "-H",
        f"token: {token}",
        "-b",
        f"unit_token={token}",
        url,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        err = (proc.stderr or "").replace(token, "***")
        raise RuntimeError(err.strip() or f"curl exit {proc.returncode}")
    payload, _, status_text = (proc.stdout or "").rpartition("\n")
    status_text = status_text.strip()
    if not status_text.isdigit():
        raise RuntimeError("curl 未返回 HTTP 状态码")
    return int(status_text), payload.replace(token, "***")


def renew_once(config_path: Path = DEFAULT_CONFIG) -> int:
    setup_logging()
    try:
        token = load_unit_token(config_path)
    except FileNotFoundError as e:
        logging.error("%s", e)
        return 2

    webhook = load_webhook(config_path)
    ts = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    logging.info("开始续期 periodOfToken")

    try:
        status, text = fetch_period(token)
    except RuntimeError as e:
        msg = f"【采购网登录】续期请求失败\n时间：{ts}\n原因：{e}"
        logging.error(msg)
        send_wecom_text(webhook, msg)
        return 3

    try:
        data = json.loads(text)
    except ValueError:
        data = None

    if period_ok(status, data):
        logging.info("续期成功 HTTP=%s code=0", status)
        return 0

    if status == 403:
        msg = (
            "【采购网登录】续期被网关拒绝（HTTP 403）。票据未必失效，"
            "当前出口 IP 打不开该站。\n"
            f"时间：{ts}"
        )
    else:
        msg = (
            "【采购网登录】unit_token 续期失败，请在浏览器重新登录后更新票据\n"
            f"时间：{ts}\nHTTP：{status}"
        )
    logging.error("%s body=%s", msg, (text or "")[:300])
    send_wecom_text(webhook, msg)
    return 3


def main() -> None:
    config_path = Path(os.environ.get("WEAIN_CONFIG", DEFAULT_CONFIG))
    loop = os.environ.get("WEAIN_LOOP", "").lower() in ("1", "true", "yes")
    if not loop:
        raise SystemExit(renew_once(config_path))

    interval = int(os.environ.get("WEAIN_INTERVAL_SEC", "600") or "600")
    logging.getLogger().handlers.clear()
    setup_logging()
    logging.info("循环模式启动，间隔 %s 秒", interval)
    while True:
        code = renew_once(config_path)
        logging.info("本轮结束 exit=%s，休眠 %s 秒", code, interval)
        time.sleep(interval)


if __name__ == "__main__":
    main()
