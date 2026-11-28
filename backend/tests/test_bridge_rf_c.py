"""骨签 bridge-07-回退后禁铸 · 失败测丙：回退与铸入并发双成功。

硬推理：回退 _写入 与铸入 记账 都用“先 SELECT 检查、后 INSERT/UPDATE、最后 commit”，
且连接是 deferred 事务——SELECT 不持写锁。若铸入做完检查、尚未 INSERT 的窗口里
回退整笔提交，铸入不会复检就照写，于是回退匣与铸入账各落一笔、锁定状态被互盖。

当前代码在线程直撞时只会“偶然”被 SQLite 的写锁等待挡住（OperationalError），
那不是领域正确性。本测试用受控闸确定性撑开 TOCTOU 窗口，在当前代码下必须先红
（匣与铸双行）；修复后写路径 BEGIN IMMEDIATE 串行化，双方只能一成，本测试转绿。
"""
from __future__ import annotations

import threading

import pytest


def _备已证(服务库, 尾号: str, 金额: float = 99.0) -> str:
    lock = 服务库["锁定"].手工装载({
        "走廊编号": "CR-ETH-BSC",
        "源交易哈希": f"0xrfc{尾号}rfcrfcrfcrfcrfcrfcrfcrfc00",
        "金额": 金额,
        "锁定高度": 420000 + int(尾号),
    })
    服务库["证明"].核验({
        "锁定编号": lock["编号"],
        "默克尔根": f"0xrootrfc{尾号}rfcrfcrfcrfcrfcrfcrfc0000",
        "见证摘要": f"witness-rfc-{尾号}-abcdefghijklmnopqrstuvwxyz",
        "通过": True,
    }, "测丙")
    return lock["编号"]


class _闸连接:
    """包一层铸入连接：在“检查已过、铸入账 INSERT 之前”停住，等回退整笔提交后再放行。

    这正是当前实现的 TOCTOU 窗口：三条 SELECT 已做完且未持任何写锁。
    另把 busy_timeout 压短，便于修复后后到事务快速以拒收场，不拖测试。
    """

    def __init__(self, 真连接, 到闸: threading.Event, 放行: threading.Event):
        self._真 = 真连接
        self._到闸 = 到闸
        self._放行 = 放行
        try:
            真连接.execute("PRAGMA busy_timeout=2000")
        except Exception:
            pass

    def execute(self, sql, params=()):
        if isinstance(sql, str) and "INSERT INTO 铸入账" in sql:
            self._到闸.set()
            if not self._放行.wait(timeout=10):
                raise TimeoutError("开闸超时")
        return self._真.execute(sql, params)

    def __getattr__(self, name):
        return getattr(self._真, name)


def test_受控交错下回退与铸入不得双成功(服务库, monkeypatch):
    lk = _备已证(服务库, "01")
    到闸 = threading.Event()
    放行 = threading.Event()
    真连接工厂 = 服务库["db"].连接

    def 带闸连接():
        return _闸连接(真连接工厂(), 到闸, 放行)

    def 短等连接():
        c = 真连接工厂()
        c.execute("PRAGMA busy_timeout=2000")
        return c

    # 只给铸入服务的连接加闸；回退服务用短等待普通连接，修复后抢不到锁即快速收场
    monkeypatch.setattr(服务库["铸入"], "连接", 带闸连接)
    monkeypatch.setattr(服务库["回退"], "连接", 短等连接)

    结局 = {}

    def 铸入线程():
        try:
            服务库["铸入"].记账({
                "锁定编号": lk,
                "目标交易哈希": "0xrfc01mintmintmintmintmintmint01",
                "金额": 99.0,
            })
            结局["铸入"] = "成功"
        except Exception as e:  # noqa: BLE001
            结局["铸入"] = f"{type(e).__name__}: {e}"

    t铸 = threading.Thread(target=铸入线程)
    t铸.start()
    assert 到闸.wait(timeout=10), "铸入未能如期抵达 INSERT 前的闸口"

    # 铸入检查已过且未持写锁：回退此刻整笔提交
    try:
        服务库["回退"].手工入匣(lk, "测丙并发回退")
        结局["回退"] = "成功"
    except Exception as e:  # noqa: BLE001
        结局["回退"] = f"{type(e).__name__}: {e}"

    放行.set()
    t铸.join(timeout=10)

    conn = 真连接工厂()
    try:
        匣行数 = conn.execute("SELECT COUNT(*) AS c FROM 回退匣 WHERE 锁定编号=?", (lk,)).fetchone()["c"]
        铸行数 = conn.execute(
            "SELECT COUNT(*) AS c FROM 铸入账 WHERE 锁定编号=? AND 状态='已铸入'", (lk,)
        ).fetchone()["c"]
        终态 = conn.execute("SELECT 状态 FROM 锁定收据 WHERE 编号=?", (lk,)).fetchone()[0]
    finally:
        conn.close()

    # 核心不变量：同一锁定绝不能匣与铸双行、状态互盖
    assert not (匣行数 and 铸行数), (
        f"回退与铸入双成功：匣 {匣行数} 行、铸 {铸行数} 行；结局={结局}"
    )
    assert 匣行数 + 铸行数 == 1, f"必须恰有一成，实际匣{匣行数}/铸{铸行数}；结局={结局}"
    成功方 = [k for k, v in 结局.items() if v == "成功"]
    assert len(成功方) == 1, f"并发下必须恰有一方成功，实际：{结局}"
    # 回退既已整笔成立，铸入就必须被拒，锁定态停在超时回退
    if 匣行数:
        assert 成功方 == ["回退"]
        assert 铸行数 == 0 and 终态 == "超时回退"
        assert "成功" not in 结局["铸入"]


def test_真实双线程同锁请求恰一成(服务库):
    """无闸直撞：无论谁先拿到写锁，绝不允许同票双写（表征测试，锁修复后仍须成立）。"""
    lk = _备已证(服务库, "02")
    barrier = threading.Barrier(2)
    结局 = {}

    def 回退():
        barrier.wait()
        try:
            服务库["回退"].手工入匣(lk, "测丙双线程回退")
            结局["回退"] = "成功"
        except Exception as e:  # noqa: BLE001
            结局["回退"] = f"{type(e).__name__}: {e}"

    def 铸入():
        barrier.wait()
        try:
            服务库["铸入"].记账({
                "锁定编号": lk,
                "目标交易哈希": "0xrfc02mintmintmintmintmintmint02",
                "金额": 99.0,
            })
            结局["铸入"] = "成功"
        except Exception as e:  # noqa: BLE001
            结局["铸入"] = f"{type(e).__name__}: {e}"

    threads = [threading.Thread(target=回退), threading.Thread(target=铸入)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    成功 = [k for k, v in 结局.items() if v == "成功"]
    conn = 服务库["db"].连接()
    try:
        双写 = conn.execute(
            """SELECT COUNT(*) AS c FROM 回退匣 r JOIN 铸入账 m
               ON m.锁定编号 = r.锁定编号 AND m.状态='已铸入'
               WHERE r.锁定编号=?""",
            (lk,),
        ).fetchone()["c"]
    finally:
        conn.close()
    assert 双写 == 0, f"出现同票双写：{结局}"
    assert len(成功) == 1, f"并发下必须恰有一方成功，实际：{结局}"


@pytest.mark.asyncio
async def test_并发双请求脚本打同锁只一成(app_client):
    """第4槽：HTTP 双请求打同一把锁，断言只一成，复跑 pytest 不接受口头绿。"""
    client = await app_client()
    try:
        await client.post("/api/login", json={"账号": "admin", "密码": "123456"})
        r = await client.post("/api/locks/manual", json={
            "走廊编号": "CR-ETH-BSC",
            "源交易哈希": "0xrfc03rfcrfcrfcrfcrfcrfcrfcrfc03",
            "金额": 99.0,
            "锁定高度": 420003,
        })
        lk = (await r.json())["编号"]
        await client.post("/api/proofs/verify", json={
            "锁定编号": lk,
            "默克尔根": "0xrootrfc03rfcrfcrfcrfcrfcrfcrfc0300",
            "见证摘要": "witness-rfc-03-abcdefghijklmnopqrstuvwxyz",
            "通过": True,
        })

        async def 打回退():
            res = await client.post("/api/refunds/manual", json={"锁定编号": lk, "原因": "测丙HTTP"})
            return ("回退", res.status)

        async def 打铸入():
            res = await client.post("/api/mints", json={
                "锁定编号": lk,
                "目标交易哈希": "0xrfc03mintmintmintmintmintmint03",
                "金额": 99.0,
            })
            return ("铸入", res.status)

        import asyncio
        状态 = dict(await asyncio.gather(打回退(), 打铸入()))
        成功方 = [k for k, s in 状态.items() if s == 200]
        assert len(成功方) == 1, f"只允许一成，实际：{状态}"
        # 铸入若成功必为 200；凡回退先成，铸入必被领域规则硬拒为 400
        if 状态["回退"] == 200:
            assert 状态["铸入"] == 400, f"回退已成立后铸入必须被硬拒，实际 {状态}"

        # 落库核验：同票绝不双写，锁定只有单一终态
        refunds = await (await client.get("/api/refunds")).json()
        mints = await (await client.get("/api/mints", )).json()
        匣中 = [x for x in refunds["列表"] if x["锁定编号"] == lk]
        铸中 = [x for x in mints["列表"] if x["锁定编号"] == lk and x["状态"] == "已铸入"]
        assert not (匣中 and 铸中), f"同票双写：匣={匣中} 铸={铸中}"
        locks = await (await client.get("/api/locks")).json()
        row = next(x for x in locks["列表"] if x["编号"] == lk)
        assert row["状态"] in ("超时回退", "已铸")
    finally:
        await client.close()
