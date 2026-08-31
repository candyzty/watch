#!/usr/bin/env python3
"""SME fillList watcher: poll list + progress, push summary to WeCom webhook."""

from __future__ import annotations

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
STATE_PATH = DATA_DIR / "state.json"
LOG_DIR = ROOT / "logs"
DEFAULT_CONFIG = ROOT / "config.json"

COMMON_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "Content-Type": "application/json; charset=UTF-8",
    "Origin": "https://sme-dj.miit.gov.cn",
    "Pragma": "no-cache",
    "Referer": "https://sme-dj.miit.gov.cn/index.html",
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/151.0.0.0 Safari/537.36"
    ),
    "sec-ch-ua": '"Not=A?Brand";v="99", "Google Chrome";v="151", "Chromium";v="151"',
    "sec-ch-ua-mobile": "?0",
    "sec-ch-ua-platform": '"macOS"',
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
}


def setup_logging() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(LOG_DIR / "watch.log", encoding="utf-8"),
        ],
    )


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"缺少配置文件: {path}")
    with path.open(encoding="utf-8") as f:
        cfg = json.load(f)

    env_map = {
        "SESSION": ("cookies", "SESSION"),
        "CSS_SESSION_ID": ("cookies", "cssSessionId"),
        "ROUTE": ("cookies", "route"),
        "WEBHOOK_URL": ("webhook_url",),
        "TARGET_ID": ("target_id",),
    }
    cookies = cfg.setdefault("cookies", {})
    for env_key, path_keys in env_map.items():
        val = os.environ.get(env_key, "").strip()
        if not val:
            continue
        if len(path_keys) == 1:
            cfg[path_keys[0]] = val
        else:
            cookies[path_keys[1]] = val

    hm = os.environ.get("HM_LVT", "").strip()
    if hm:
        cookies["Hm_lvt_e903854cdc6e31f2546994cc9d8da1ab"] = hm

    target = cfg.get("target_id") or ""
    progress_body = cfg.setdefault("progress_body", {})
    if target and not progress_body.get("compliantId"):
        progress_body["compliantId"] = target

    return cfg


def load_state() -> dict[str, Any]:
    if not STATE_PATH.exists():
        return {}
    with STATE_PATH.open(encoding="utf-8") as f:
        return json.load(f)


def save_state(state: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with STATE_PATH.open("w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def post_json(url: str, cookies: dict[str, str], body: dict[str, Any], timeout: int = 60) -> tuple[int, Any, str]:
    resp = requests.post(url, headers=COMMON_HEADERS, cookies=cookies, json=body, timeout=timeout)
    text = resp.text
    try:
        data = resp.json()
    except Exception:
        data = None
    return resp.status_code, data, text


def looks_like_auth_error(status: int, data: Any, text: str) -> bool:
    if status in (401, 403):
        return True
    if data is None:
        lowered = (text or "").lower()
        return any(x in lowered for x in ("login", "未登录", "会话", "session", "超时", "expire"))
    if isinstance(data, dict):
        code = str(data.get("code", ""))
        msg = str(data.get("msg", "") or data.get("message", ""))
        if code not in ("200", "0", "") and any(k in msg for k in ("登录", "会话", "过期", "未授权", "token")):
            return True
        if data.get("isOk") is False and any(k in msg for k in ("登录", "会话", "过期")):
            return True
    return False


def find_target_row(list_data: Any, target_id: str) -> dict[str, Any] | None:
    if not isinstance(list_data, dict):
        return None
    rows = list_data.get("rows") or list_data.get("data") or []
    if not isinstance(rows, list):
        return None
    for row in rows:
        if isinstance(row, dict) and str(row.get("id")) == target_id:
            return row
    return None


def send_wecom_text(webhook_url: str, content: str) -> None:
    if not webhook_url or "替换" in webhook_url or "可留空" in webhook_url:
        logging.warning("未配置有效 webhook_url，跳过通知")
        return
    payload = {"msgtype": "text", "text": {"content": content[:2000]}}
    try:
        r = requests.post(webhook_url, json=payload, timeout=20)
        logging.info("企业微信通知状态: %s %s", r.status_code, r.text[:200])
    except Exception as e:
        logging.exception("企业微信通知失败: %s", e)


def summarize_progress(prog_data: Any) -> str:
    if prog_data is None:
        return "(progress 非 JSON)"
    if not isinstance(prog_data, dict):
        return str(prog_data)[:500]
    # 常见包装：data / rows / 直接字段
    payload = prog_data.get("data", prog_data)
    try:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    except TypeError:
        text = str(payload)
    if len(text) > 900:
        return text[:900] + "...(截断)"
    return text


def build_report(
    *,
    ts: str,
    target_id: str,
    watch_field: str,
    list_status: int,
    prog_status: int,
    row: dict[str, Any] | None,
    current_reason: Any,
    previous: Any,
    changed: bool,
    first_seen: bool,
    prog_data: Any,
) -> str:
    if first_seen:
        tag = "首次监控"
    elif changed:
        tag = "⚠️ returnReason 变更"
    else:
        tag = "定时播报"

    lines = [
        f"【SME监控】{tag}",
        f"时间：{ts}",
        f"id：{target_id}",
        f"HTTP：list={list_status} progress={prog_status}",
    ]
    if row:
        lines.extend(
            [
                f"登记号：{row.get('registrationNumber')}",
                f"债务方：{row.get('debtorEnterpriseName')}",
                f"合同：{row.get('contractName')}",
                f"operateStatus：{row.get('operateStatus')} / {row.get('operateStatuStr')}",
            ]
        )
        if changed:
            lines.append(f"{watch_field}：{previous} → {current_reason}")
        else:
            lines.append(f"{watch_field}：{current_reason}")
    else:
        lines.append("未在 list.rows 中找到目标 id")

    lines.append("progress：" + summarize_progress(prog_data))
    return "\n".join(lines)


def run_once(config_path: Path = DEFAULT_CONFIG) -> int:
    setup_logging()
    cfg = load_config(config_path)
    target_id = cfg["target_id"]
    watch_field = cfg.get("watch_field", "returnReason")
    cookies = {k: v for k, v in (cfg.get("cookies") or {}).items() if v}
    webhook = cfg.get("webhook_url") or ""
    notify_every_run = cfg.get("notify_every_run", True)

    if not cookies.get("SESSION"):
        logging.error("config 中缺少 SESSION")
        return 2

    ts = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    logging.info("开始一轮拉取 target_id=%s", target_id)

    list_status, list_data, list_text = post_json(cfg["list_url"], cookies, cfg.get("list_body") or {})
    progress_body = dict(cfg.get("progress_body") or {})
    progress_body["compliantId"] = progress_body.get("compliantId") or target_id
    prog_status, prog_data, prog_text = post_json(cfg["progress_url"], cookies, progress_body)

    row = find_target_row(list_data, target_id)
    current_reason = None if row is None else row.get(watch_field)
    auth_error = looks_like_auth_error(list_status, list_data, list_text) or looks_like_auth_error(
        prog_status, prog_data, prog_text
    )

    state = load_state()
    previous = state.get("returnReason")
    changed = previous is not None and current_reason is not None and previous != current_reason
    first_seen = previous is None and current_reason is not None

    if auth_error:
        msg = (
            "【SME监控】疑似 SESSION 失效，请更新 GitHub Secrets / 本地 Cookie\n"
            f"时间：{ts}\nlist={list_status} progress={prog_status}"
        )
        logging.error(msg)
        if cfg.get("notify_on_auth_error", True):
            send_wecom_text(webhook, msg)
        return 3

    report = build_report(
        ts=ts,
        target_id=target_id,
        watch_field=watch_field,
        list_status=list_status,
        prog_status=prog_status,
        row=row,
        current_reason=current_reason,
        previous=previous,
        changed=changed,
        first_seen=first_seen,
        prog_data=prog_data,
    )

    if row is None:
        logging.warning("未找到目标行")
        send_wecom_text(webhook, report)
        return 4

    # 仅保留比对所需的最小状态，不落盘业务响应
    state.update(
        {
            "target_id": target_id,
            "returnReason": current_reason,
            "updated_at": ts,
        }
    )
    save_state(state)

    if notify_every_run or changed or first_seen:
        send_wecom_text(webhook, report)

    if changed:
        logging.info("检测到变更: %r -> %r", previous, current_reason)
    elif first_seen:
        logging.info("首次记录 returnReason=%s", current_reason)
    else:
        logging.info("无变更，已推送定时播报 returnReason=%s", current_reason)
    return 0


def main() -> None:
    config_path = Path(os.environ.get("WATCH_CONFIG", DEFAULT_CONFIG))
    loop = os.environ.get("WATCH_LOOP", "").lower() in ("1", "true", "yes")
    interval = int(os.environ.get("WATCH_INTERVAL_SEC", "0") or "0")

    if not loop:
        raise SystemExit(run_once(config_path))

    import time

    cfg = load_config(config_path)
    sec = interval or int(cfg.get("poll_interval_sec") or 1800)
    logging.getLogger().handlers.clear()
    setup_logging()
    logging.info("循环模式启动，间隔 %s 秒", sec)
    while True:
        code = run_once(config_path)
        logging.info("本轮结束 exit=%s，休眠 %s 秒", code, sec)
        time.sleep(sec)


if __name__ == "__main__":
    main()
