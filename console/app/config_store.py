from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

DATA_DIR = Path(os.environ.get("CONSOLE_DATA_DIR", "/data"))
# mihomo 以 /data/mihomo 为工作目录（-d），配置必须放在该目录下，
# 这样 PUT /configs 的路径白名单才允许热加载。
CONSOLE_DIR = DATA_DIR / "mihomo"
MIHOMO_YAML = CONSOLE_DIR / "config.yaml"
MIHOMO_BACKUP = CONSOLE_DIR / "config.yaml.bak"
BLOCKED_JSON = CONSOLE_DIR / "blocked_nodes.json"
CREDENTIALS_JSON = CONSOLE_DIR / "credentials.json"
ONBOARDED_JSON = CONSOLE_DIR / "onboarded.json"
SERVICE_JSON = CONSOLE_DIR / "service.json"
SETTINGS_JSON = CONSOLE_DIR / "settings.json"

PBKDF2_ITERATIONS = 200_000

TEMPLATE = """\
mixed-port: {mixed_port}
allow-lan: false
mode: rule
log-level: info
external-controller: 0.0.0.0:{api_port}
secret: {secret}
proxies: []
proxy-groups: []
rules:
  - MATCH,DIRECT
"""


def ensure_dir() -> None:
    CONSOLE_DIR.mkdir(parents=True, exist_ok=True)


def normalize(text: str, secret: str, mixed_port: int = 7890, api_port: int = 9090) -> str:
    """校验 YAML，并强制写入控制台依赖的关键字段。

    mixed-port / external-controller 是配置页与 amane 的固定对接点，订阅里自带的
    值必须覆盖，否则会出现「内核启动正常但控制台/amane 连不上」的隐蔽故障。
    """
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"YAML 解析失败：{exc}") from exc

    if not isinstance(data, dict):
        raise ValueError("配置必须是一个 YAML 映射（键值对）")
    if not data:
        raise ValueError("配置内容为空")

    data["external-controller"] = f"0.0.0.0:{api_port}"
    # 密钥由容器统一生成，订阅里自带的一律覆盖，避免内核与配置页对不上导致 401
    data["secret"] = secret
    data["mixed-port"] = mixed_port
    data["allow-lan"] = False

    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False)


def mask_secret(text: str, placeholder: str = "***") -> str:
    """返回把 secret 替换成占位符的配置文本，供只读接口展示。"""
    line = f"secret: {json.dumps(placeholder)}"
    if re.search(r"(?m)^secret:", text):
        return re.sub(r"(?m)^secret:.*$", line, text, count=1)
    return text.rstrip("\n") + "\n" + line + "\n"


def _write_text(path: Path, text: str, mode: int) -> None:
    ensure_dir()
    fd, tmp = tempfile.mkstemp(dir=CONSOLE_DIR, prefix=f".{path.name}-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def save(text: str) -> None:
    _write_text(MIHOMO_YAML, text, 0o644)


def write_candidate(text: str) -> Path:
    """把待启用配置写到 mihomo 的 home 目录，便于 `mihomo -t` 与热加载校验。"""
    ensure_dir()
    fd, name = tempfile.mkstemp(dir=CONSOLE_DIR, prefix=".candidate-", suffix=".yaml")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.chmod(name, 0o600)
    except Exception:
        os.unlink(name)
        raise
    return Path(name)


def commit_candidate(candidate: Path) -> None:
    os.chmod(candidate, 0o644)
    os.replace(candidate, MIHOMO_YAML)


def backup_config() -> Path | None:
    """保存当前配置副本，供热加载失败时回滚。"""
    try:
        text = MIHOMO_YAML.read_text(encoding="utf-8")
    except OSError:
        return None
    _write_text(MIHOMO_BACKUP, text, 0o644)
    return MIHOMO_BACKUP


def restore_config() -> bool:
    try:
        text = MIHOMO_BACKUP.read_text(encoding="utf-8")
    except OSError:
        return False
    _write_text(MIHOMO_YAML, text, 0o644)
    return True


def load() -> str | None:
    if not MIHOMO_YAML.exists():
        return None
    return MIHOMO_YAML.read_text(encoding="utf-8")


def template(secret: str, mixed_port: int = 7890, api_port: int = 9090) -> str:
    return TEMPLATE.format(secret=secret, mixed_port=mixed_port, api_port=api_port)


def load_blocked() -> list[str]:
    """配置页级的节点屏蔽名单；文件缺失或损坏时视为空。"""
    try:
        data = json.loads(BLOCKED_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = data.get("blocked") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [str(name) for name in items if str(name)]


def save_blocked(names: list[str]) -> list[str]:
    ensure_dir()
    cleaned = sorted({str(name) for name in names if str(name)})
    _write_json(BLOCKED_JSON, {"blocked": cleaned}, ".blocked-", 0o644)
    return cleaned


def service_enabled() -> bool:
    """mihomo 期望的运行状态；文件缺失时默认开启。"""
    try:
        data = json.loads(SERVICE_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if not isinstance(data, dict):
        return True
    return bool(data.get("enabled", True))


def save_service_enabled(enabled: bool) -> None:
    _write_json(SERVICE_JSON, {"enabled": bool(enabled)}, ".service-", 0o644)


def _write_json(path: Path, payload: dict, prefix: str, mode: int) -> None:
    ensure_dir()
    fd, tmp = tempfile.mkstemp(dir=CONSOLE_DIR, prefix=prefix, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def load_settings() -> dict:
    """配置页自身的设置；文件缺失或损坏时视为空。"""
    try:
        data = json.loads(SETTINGS_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(updates: dict) -> dict:
    data = load_settings()
    data.update({k: v for k, v in updates.items() if v is not None})
    _write_json(SETTINGS_JSON, data, ".settings-", 0o644)
    return data


def load_credentials() -> dict | None:
    try:
        data = json.loads(CREDENTIALS_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if not data.get("username") or not data.get("salt") or not data.get("hash"):
        return None
    return data


def save_credentials(username: str, password: str) -> None:
    """只保存 PBKDF2 哈希，不落明文密码。"""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    _write_json(
        CREDENTIALS_JSON,
        {
            "username": username,
            "salt": base64.b64encode(salt).decode(),
            "hash": base64.b64encode(digest).decode(),
            "iterations": PBKDF2_ITERATIONS,
        },
        ".credentials-",
        0o600,
    )


def verify_credentials(username: str, password: str) -> bool:
    data = load_credentials()
    if not data:
        return False
    try:
        salt = base64.b64decode(data["salt"])
        expected = base64.b64decode(data["hash"])
        iterations = int(data.get("iterations") or PBKDF2_ITERATIONS)
    except (ValueError, TypeError):
        return False
    if not hmac.compare_digest(str(data["username"]), username):
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(digest, expected)


def onboarding_done() -> bool:
    try:
        data = json.loads(ONBOARDED_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(isinstance(data, dict) and data.get("done"))


def mark_onboarded(auth_source: str) -> None:
    _write_json(
        ONBOARDED_JSON,
        {
            "done": True,
            "completed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "auth_source": auth_source,
        },
        ".onboarded-",
        0o600,
    )
