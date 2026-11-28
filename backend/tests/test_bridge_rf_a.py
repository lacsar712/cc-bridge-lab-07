"""骨签 bridge-07-回退后禁铸 · 失败测甲：已入匣锁定仍被铸入。

正确性口径（形态一 · 切流账册）：
  锁定一旦进入回退匣即从“可铸流”切出，铸入须硬拒（不是软删除标记），
  页面与详情要读得到“已回退·禁铸”的禁因；下游读集合按未入匣锁定分流。

本测试在当前代码下必须先红：
  - 顺序路径虽然状态机会拦，但错误口径不含“回退/禁铸”，页面候选集也未按匣分流；
  - 服务层缺少“未入匣可铸锁定集合”这一正式读口径。
"""
from __future__ import annotations

import pytest


def _备已证锁定(服务库, 尾号: str, 金额: float = 88.0) -> str:
    lock = 服务库["锁定"].手工装载({
        "走廊编号": "CR-ETH-BSC",
        "源交易哈希": f"0xrfa{尾号}rfarfarfarfarfarfarfarfa00",
        "金额": 金额,
        "锁定高度": 400000 + int(尾号),
    })
    服务库["证明"].核验({
        "锁定编号": lock["编号"],
        "默克尔根": f"0xrootrfa{尾号}rfarfarfarfarfarfarfa0000",
        "见证摘要": f"witness-rfa-{尾号}-abcdefghijklmnopqrstuvwxyz",
        "通过": True,
    }, "测甲")
    return lock["编号"]


def test_已入匣锁定铸入须硬拒且口径点名已回退禁铸(服务库):
    lk = _备已证锁定(服务库, "01")
    服务库["回退"].手工入匣(lk, "测甲入匣")

    with pytest.raises(ValueError) as ei:
        服务库["铸入"].记账({
            "锁定编号": lk,
            "目标交易哈希": "0xrfa01mintmintmintmintmintmint00",
            "金额": 88.0,
        })
    消息 = str(ei.value)
    assert "回退" in 消息 and "禁铸" in 消息, f"拒因须点名已回退禁铸，实际：{消息}"

    # 被拒后不得留下任何铸入账行（硬拒，不做软删除/影子行）
    assert 服务库["铸入"].列表(lk) == []
    终态 = 服务库["锁定"].取(lk)["状态"]
    assert 终态 == "超时回退"


def test_未入匣可铸集合须把入匣锁定分流出去(服务库):
    可铸 = _备已证锁定(服务库, "02")
    入匣 = _备已证锁定(服务库, "03")
    服务库["回退"].手工入匣(入匣, "测甲入匣")

    可铸集合 = 服务库["锁定"].可铸锁定集合()
    编号们 = {x["编号"] for x in 可铸集合}
    assert 可铸 in 编号们
    assert 入匣 not in 编号们, "入匣锁定必须从可铸流切出，旧游标不得继续吞两边"
    # 集合里每一行都要带可读禁因（未入匣为空/可铸，入匣为已回退禁铸）
    禁因映射 = {x["编号"]: x["禁铸原因"] for x in 服务库["锁定"].列表_含禁因()}
    assert 禁因映射[入匣] and "回退" in 禁因映射[入匣]
    assert not 禁因映射[可铸]


@pytest.mark.asyncio
async def test_铸入页接口写得出已回退禁铸(app_client):
    client = await app_client()
    try:
        await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
        r = await client.post("/api/locks/manual", json={
            "走廊编号": "CR-ETH-BSC",
            "源交易哈希": "0xrfa04rfarfarfarfarfarfarfarfa04",
            "金额": 66.0,
            "锁定高度": 400004,
        })
        lk = (await r.json())["编号"]
        await client.post("/api/proofs/verify", json={
            "锁定编号": lk,
            "默克尔根": "0xrootrfa04rfarfarfarfarfarfarfa0400",
            "见证摘要": "witness-rfa-04-abcdefghijklmnopqrstuvwxyz",
            "通过": True,
        })
        await client.post("/api/refunds/manual", json={"锁定编号": lk, "原因": "测甲入匣"})

        # 可铸候选接口：入匣锁定不得出现
        ready = await (await client.get("/api/locks/mintable")).json()
        assert lk not in {x["编号"] for x in ready["列表"]}

        # 铸入硬拒，错误文案带“已回退/禁铸”
        r = await client.post("/api/mints", json={
            "锁定编号": lk,
            "目标交易哈希": "0xrfa04mintmintmintmintmintmint04",
            "金额": 66.0,
        })
        assert r.status == 400
        body = await r.json()
        assert "回退" in body["错误"] and "禁铸" in body["错误"]

        # 锁定详情/列表带禁因，页面据此渲染“已回退·禁铸”
        locks = await (await client.get("/api/locks")).json()
        row = next(x for x in locks["列表"] if x["编号"] == lk)
        assert row["状态"] == "超时回退"
        assert "回退" in row["禁铸原因"]
    finally:
        await client.close()
