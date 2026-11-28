"""骨签 bridge-07-回退后禁铸 · 失败测乙：贯验把回退后铸影误标合法绿。

形态一口径下，铸入写入口硬拒回退匣锁定；贯验灯不得粉饰——
任何“同一锁定既在回退匣又有已铸入”的影子双写，哪怕金额算术凑平，
也必须判“落差”并挂警示（影子铸入 N 笔），不得给“对齐”绿。

本测试在当前代码下必须先红：现行贯验只看 lock_sum - mint_sum - refund_sum，
算术为 0 即“对齐”，对同票双写完全无感（已用受控实验复现假绿）。
"""
from __future__ import annotations

import pytest


def _造影子双写(服务库, 走廊编号: str, 金额: float, 尾号: str):
    """绕过服务写入口，直接构造“入匣后又铸入”的影子行（模拟历史脏数据/越界写入）。"""
    db = 服务库["db"]
    lock = 服务库["锁定"].手工装载({
        "走廊编号": 走廊编号,
        "源交易哈希": f"0xrfb{尾号}rfbrfbrfbrfbrfbrfbrfbrfb00",
        "金额": 金额,
        "锁定高度": 410000 + int(尾号),
    })
    服务库["证明"].核验({
        "锁定编号": lock["编号"],
        "默克尔根": f"0xrootrfb{尾号}rfbrfbrfbrfbrfbrfbrfb0000",
        "见证摘要": f"witness-rfb-{尾号}-abcdefghijklmnopqrstuvwxyz",
        "通过": True,
    }, "测乙")
    conn = db.连接()
    try:
        conn.execute(
            "INSERT INTO 回退匣(编号,锁定编号,原因,金额,状态,入匣于,备注) VALUES (?,?,?,?,?,?,?)",
            (f"RF-RFB{尾号}", lock["编号"], "测乙回退", 金额, "待回退", "2026-11-29 10:00:00", ""),
        )
        conn.execute("UPDATE 锁定收据 SET 状态='超时回退' WHERE 编号=?", (lock["编号"],))
        conn.execute(
            "INSERT INTO 铸入账(编号,锁定编号,目标交易哈希,金额,资产符号,状态,铸入于,备注) VALUES (?,?,?,?,?,?,?,?)",
            (f"MN-RFB{尾号}", lock["编号"], f"0xrfb{尾号}mintmintmintmintmintmint00",
             金额, "USDC", "已铸入", "2026-11-29 10:00:01", "影子铸入"),
        )
        conn.commit()
    finally:
        conn.close()
    return lock["编号"]


def test_影子双写即便算术凑平贯验也不得给绿(服务库):
    服务库["走廊"].新增({
        "编号": "CR-RFB", "名称": "测乙廊", "源链": "ChainA", "目标链": "ChainB",
        "资产符号": "USDC", "超时小时": 24,
    })
    # 一笔回退 + 同票影子铸入（各 100），再补一笔同额待证锁定把算术差额凑成 0
    _造影子双写(服务库, "CR-RFB", 100.0, "01")
    服务库["锁定"].手工装载({
        "走廊编号": "CR-RFB",
        "源交易哈希": "0xrfb02rfbrfbrfbrfbrfbrfbrfbrfb02",
        "金额": 100.0,
        "锁定高度": 410002,
    })

    预览 = 服务库["贯验"].预览("CR-RFB")
    assert 预览["影子铸入笔数"] >= 1, "贯验须能数出同票匣+铸的影子边"
    assert 预览["结论"] == "落差", f"有影子双写不得判对齐，实际：{预览['结论']}"
    assert "影子" in 预览["警示"]

    报告 = 服务库["贯验"].执行("CR-RFB")
    assert 报告["结论"] == "落差"
    assert 报告["影子铸入笔数"] >= 1
    assert "影子" in 报告["警示"]


def test_无影子双写时正常双边仍判对齐(服务库):
    服务库["走廊"].新增({
        "编号": "CR-RFC", "名称": "测乙正常廊", "源链": "ChainC", "目标链": "ChainD",
        "资产符号": "USDC", "超时小时": 24,
    })
    # 一笔正常铸入：待证->已证->铸入，全程不入匣
    lock = 服务库["锁定"].手工装载({
        "走廊编号": "CR-RFC",
        "源交易哈希": "0xrfb03rfbrfbrfbrfbrfbrfbrfbrfb03",
        "金额": 50.0,
        "锁定高度": 410003,
    })
    服务库["证明"].核验({
        "锁定编号": lock["编号"],
        "默克尔根": "0xrootrfb03rfbrfbrfbrfbrfbrfbrfb0300",
        "见证摘要": "witness-rfb-03-abcdefghijklmnopqrstuvwxyz",
        "通过": True,
    }, "测乙")
    服务库["铸入"].记账({
        "锁定编号": lock["编号"],
        "目标交易哈希": "0xrfb03mintmintmintmintmintmint03",
        "金额": 50.0,
    })
    预览 = 服务库["贯验"].预览("CR-RFC")
    assert 预览["影子铸入笔数"] == 0
    assert 预览["结论"] == "对齐"
    assert not 预览["警示"]


@pytest.mark.asyncio
async def test_贯验页接口对影子边返回落差与警示(app_client):
    client = await app_client()
    try:
        await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
        r = await client.post("/api/locks/manual", json={
            "走廊编号": "CR-ETH-BSC",
            "源交易哈希": "0xrfb04rfbrfbrfbrfbrfbrfbrfbrfb04",
            "金额": 70.0,
            "锁定高度": 410004,
        })
        lk = (await r.json())["编号"]
        await client.post("/api/proofs/verify", json={
            "锁定编号": lk,
            "默克尔根": "0xrootrfb04rfbrfbrfbrfbrfbrfbrfb0400",
            "见证摘要": "witness-rfb-04-abcdefghijklmnopqrstuvwxyz",
            "通过": True,
        })
        await client.post("/api/refunds/manual", json={"锁定编号": lk, "原因": "测乙"})
        # 直接插影子铸入账，复刻“绕过闸口的历史双写”
        import app.db as dbmod
        conn = dbmod.连接()
        try:
            conn.execute(
                "INSERT INTO 铸入账(编号,锁定编号,目标交易哈希,金额,资产符号,状态,铸入于,备注) VALUES (?,?,?,?,?,?,?,?)",
                ("MN-RFB04", lk, "0xrfb04mintmintmintmintmintmint04",
                 70.0, "USDC", "已铸入", "2026-11-29 10:01:00", "影子"),
            )
            conn.commit()
        finally:
            conn.close()

        r = await client.get("/api/reconcile/preview?走廊编号=CR-ETH-BSC")
        body = await r.json()
        assert body["影子铸入笔数"] >= 1
        assert body["结论"] == "落差"
        assert "影子" in body["警示"]
    finally:
        await client.close()
