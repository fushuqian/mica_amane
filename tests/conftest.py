from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "console"))

TEST_DATA = Path(tempfile.mkdtemp(prefix="mica-console-test-"))
os.environ["CONSOLE_DATA_DIR"] = str(TEST_DATA)
os.environ["CONSOLE_USER"] = "admin"
os.environ["CONSOLE_PASSWORD"] = ""
os.environ["CLASH_SECRET"] = "test-clash-secret"
os.environ["CONSOLE_AMANE_URL"] = "http://127.0.0.1:1"
os.environ["CONSOLE_MIHOMO_URL"] = "http://127.0.0.1:1"
os.environ["CONSOLE_SUPERVISOR_SOCK"] = str(TEST_DATA / "missing.sock")
# 本地/CI 没有 mihomo 二进制时跳过 -t 语义校验
os.environ["CONSOLE_MIHOMO_BIN"] = str(TEST_DATA / "missing-mihomo")

from fastapi.testclient import TestClient  # noqa: E402

from app import config_store as store  # noqa: E402
from app import main  # noqa: E402


@pytest.fixture(autouse=True)
def clean_storage():
    store.ensure_dir()
    for path in (
        store.MIHOMO_YAML,
        store.MIHOMO_BACKUP,
        store.CREDENTIALS_JSON,
        store.ONBOARDED_JSON,
        store.SERVICE_JSON,
        store.BLOCKED_JSON,
        store.SETTINGS_JSON,
    ):
        path.unlink(missing_ok=True)
    for leftover in store.CONSOLE_DIR.glob(".candidate-*"):
        leftover.unlink(missing_ok=True)
    main.CONSOLE_PASSWORD = ""
    yield


@pytest.fixture()
def client():
    with TestClient(main.app) as test_client:
        yield test_client
