import os
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "fixtures"


@pytest.fixture()
def 服务库(tmp_path, monkeypatch):
    """直连服务层的独立库（不走 HTTP），供回退/铸入/贯验测试用。"""
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("数据目录", str(data))
    monkeypatch.setenv("夹具目录", str(FIX))
    import app.db as db
    db.数据目录 = data
    db.夹具目录 = FIX
    db.库路径 = data / "桥索.db"
    from app.seed import 确保种子
    from app.services import 回退 as 回退服
    from app.services import 走廊 as 走廊服
    from app.services import 证明 as 证明服
    from app.services import 贯验 as 贯验服
    from app.services import 锁定 as 锁定服
    from app.services import 铸入 as 铸入服
    确保种子()
    return {
        "db": db,
        "锁定": 锁定服,
        "证明": 证明服,
        "回退": 回退服,
        "铸入": 铸入服,
        "贯验": 贯验服,
        "走廊": 走廊服,
    }


@pytest.fixture()
def app_client(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("数据目录", str(data))
    monkeypatch.setenv("夹具目录", str(FIX))
    # reload db paths
    import app.db as db
    db.数据目录 = data
    db.夹具目录 = FIX
    db.库路径 = data / "桥索.db"
    from app.main import 创建应用
    from aiohttp.test_utils import TestClient, TestServer

    application = 创建应用()

    async def _make():
        server = TestServer(application)
        client = TestClient(server)
        await client.start_server()
        return client

    return _make
