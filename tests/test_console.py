from __future__ import annotations

import asyncio
import stat

import pytest
import yaml
from fastapi import HTTPException

from app import config_store as store
from app import main


OLD_CONFIG = "mixed-port: 7890\nsecret: old-secret\nproxies: []\n"


def test_normalize_forces_console_connection_fields():
    text = (
        "mixed-port: 1234\n"
        "external-controller: 127.0.0.1:19090\n"
        "allow-lan: true\n"
        "secret: subscription-secret\n"
        "proxies: []\n"
    )
    data = yaml.safe_load(store.normalize(text, "container-secret"))

    assert data["mixed-port"] == 7890
    assert data["external-controller"] == "0.0.0.0:9090"
    assert data["allow-lan"] is False
    assert data["secret"] == "container-secret"


def test_normalize_rejects_invalid_yaml():
    with pytest.raises(ValueError, match="YAML"):
        store.normalize("mixed-port: [", "secret")


def test_mask_secret_replaces_and_appends():
    masked = store.mask_secret(OLD_CONFIG)
    assert "old-secret" not in masked
    assert yaml.safe_load(masked)["secret"] == "***"

    masked_missing = store.mask_secret("mixed-port: 7890\n")
    assert yaml.safe_load(masked_missing)["secret"] == "***"


def test_yaml_api_does_not_leak_secret(client):
    store.save(OLD_CONFIG)

    resp = client.get("/api/mihomo/yaml")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["secret_masked"] is True
    assert "old-secret" not in resp.text
    assert yaml.safe_load(payload["content"])["secret"] == "***"


def test_yaml_api_masks_generated_template(client):
    resp = client.get("/api/mihomo/yaml")

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["exists"] is False
    assert "test-clash-secret" not in resp.text


def test_save_and_apply_rolls_back_when_apply_fails(monkeypatch):
    store.save(OLD_CONFIG)

    async def boom():
        raise HTTPException(502, "hot reload failed")

    monkeypatch.setattr(main, "_test_mihomo_config", lambda _path: None)
    monkeypatch.setattr(main, "_apply_mihomo_config", boom)

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(main._save_and_apply("mixed-port: 7890\nproxies: []\n"))

    assert "已回滚" in str(excinfo.value.detail)
    assert store.load() == OLD_CONFIG
    assert store.MIHOMO_BACKUP.read_text(encoding="utf-8") == OLD_CONFIG
    assert not list(store.CONSOLE_DIR.glob(".candidate-*"))


def test_save_and_apply_commits_and_backs_up(monkeypatch):
    store.save(OLD_CONFIG)
    called = []

    async def ok():
        called.append(True)

    monkeypatch.setattr(main, "_test_mihomo_config", lambda _path: None)
    monkeypatch.setattr(main, "_apply_mihomo_config", ok)

    asyncio.run(main._save_and_apply("mixed-port: 7890\nproxies:\n  - name: node\n"))

    assert called == [True]
    assert yaml.safe_load(store.load())["proxies"] == [{"name": "node"}]
    assert store.MIHOMO_BACKUP.read_text(encoding="utf-8") == OLD_CONFIG


def test_save_and_apply_does_not_touch_config_when_test_fails(monkeypatch):
    store.save(OLD_CONFIG)

    def reject(_path):
        raise HTTPException(400, "配置测试未通过")

    monkeypatch.setattr(main, "_test_mihomo_config", reject)

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(main._save_and_apply("mixed-port: 7890\nproxies: []\n"))

    assert excinfo.value.status_code == 400
    assert store.load() == OLD_CONFIG
    assert not list(store.CONSOLE_DIR.glob(".candidate-*"))


def test_yaml_endpoint_keeps_old_config_on_failure(client, monkeypatch):
    store.save(OLD_CONFIG)

    async def boom():
        raise HTTPException(502, "hot reload failed")

    monkeypatch.setattr(main, "_test_mihomo_config", lambda _path: None)
    monkeypatch.setattr(main, "_apply_mihomo_config", boom)

    resp = client.post(
        "/api/mihomo/yaml",
        json={"content": "mixed-port: 1234\nproxies: []\n"},
    )

    assert resp.status_code == 502
    assert "已回滚" in resp.json()["detail"]
    assert store.load() == OLD_CONFIG


def test_login_sets_cookie_and_rejects_bad_password(client):
    store.save_credentials("admin", "password123")

    bad = client.post(
        "/login",
        data={"username": "admin", "password": "wrong", "next": "/settings"},
        follow_redirects=False,
    )
    assert bad.status_code == 303
    assert "error=1" in bad.headers["location"]

    ok = client.post(
        "/login",
        data={"username": "admin", "password": "password123", "next": "/settings"},
        follow_redirects=False,
    )
    assert ok.status_code == 303
    assert ok.headers["location"] == "/settings"
    assert main.SESSION_COOKIE in client.cookies

    account = client.get("/api/settings/account")
    assert account.status_code == 200
    assert account.json()["username"] == "admin"


def test_login_blocks_open_redirect(client):
    store.save_credentials("admin", "password123")

    resp = client.post(
        "/login",
        data={"username": "admin", "password": "password123", "next": "//evil.example"},
        follow_redirects=False,
    )

    assert resp.status_code == 303
    assert resp.headers["location"] == "/"


def test_api_requires_login_after_credentials_exist(client):
    store.save_credentials("admin", "password123")

    resp = client.get("/api/status")

    assert resp.status_code == 401
    assert resp.json()["detail"] == "需要登录"


def test_yaml_api_requires_login_after_credentials_exist(client):
    store.save_credentials("admin", "password123")

    resp = client.get("/api/mihomo/yaml")

    assert resp.status_code == 401


def test_config_test_binary_accepts_valid_config(monkeypatch, tmp_path):
    binary = tmp_path / "mihomo"
    binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    candidate = tmp_path / "candidate.yaml"
    candidate.write_text("mixed-port: 7890\n", encoding="utf-8")
    monkeypatch.setenv("CONSOLE_MIHOMO_BIN", str(binary))

    main._test_mihomo_config(candidate)


def test_config_test_binary_reports_failure(monkeypatch, tmp_path):
    binary = tmp_path / "mihomo"
    binary.write_text("#!/bin/sh\necho 'invalid proxy group' >&2\nexit 1\n", encoding="utf-8")
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
    candidate = tmp_path / "candidate.yaml"
    candidate.write_text("mixed-port: 7890\n", encoding="utf-8")
    monkeypatch.setenv("CONSOLE_MIHOMO_BIN", str(binary))

    with pytest.raises(HTTPException) as excinfo:
        main._test_mihomo_config(candidate)

    assert excinfo.value.status_code == 400
    assert "invalid proxy group" in str(excinfo.value.detail)


def test_subscription_endpoint_rejects_non_http_url(client):
    resp = client.post("/api/mihomo/subscription", json={"url": "file:///etc/passwd"})

    assert resp.status_code == 400
    assert resp.json()["detail"].startswith("订阅地址必须")


def test_healthz_is_public(client):
    resp = client.get("/healthz")

    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
