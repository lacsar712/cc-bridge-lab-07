"""目标链铸入记账。"""
from __future__ import annotations

import uuid

from app.db import 连接
from app.services import 走廊 as 走廊服
from app.services import 桥规 as 规
from app.services import 锁定 as 锁定服
from app.services import 校验 as 校
from app.services.时间 import 此刻


def 列表(锁定编号: str | None = None) -> list[dict]:
    conn = 连接()
    try:
        if 锁定编号:
            rows = conn.execute(
                "SELECT * FROM 铸入账 WHERE 锁定编号=? ORDER BY 铸入于 DESC", (锁定编号,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM 铸入账 ORDER BY 铸入于 DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def 取(编号: str) -> dict:
    conn = 连接()
    try:
        row = conn.execute("SELECT * FROM 铸入账 WHERE 编号=?", (编号,)).fetchone()
        if not row:
            raise ValueError(f"铸入账不存在：{编号}")
        return dict(row)
    finally:
        conn.close()


def 记账(payload: dict) -> dict:
    锁定编号 = str(payload.get("锁定编号", "")).strip()
    lock = 锁定服.取(锁定编号)
    目标哈希 = 校.检查哈希(str(payload.get("目标交易哈希", "")), "目标交易哈希")
    金额 = 校.检查金额(payload.get("金额", lock["金额"]))
    if abs(金额 - float(lock["金额"])) > 1e-9:
        raise ValueError("铸入金额必须与锁定金额一致")
    资产 = str(payload.get("资产符号") or lock["资产符号"]).strip()
    if 资产 != lock["资产符号"]:
        raise ValueError("铸入资产必须与锁定一致")
    if 规.是否开启("禁止混走廊铸入", True):
        走廊服.取(lock["走廊编号"])
    备注 = str(payload.get("备注", "")).strip()
    编号 = "MN-" + uuid.uuid4().hex[:8].upper()
    conn = 连接()
    try:
        # 形态一：立即取写锁，与回退入匣互斥；检查与写入同事务，杜绝 TOCTOU 双成功
        conn.execute("BEGIN IMMEDIATE")
        # 回退匣硬闸最优先：入匣即切流，禁因须明确点名“已回退·禁铸”，不被通用状态机盖过
        if conn.execute(
            "SELECT 1 FROM 回退匣 WHERE 锁定编号=? AND 状态 IN ('待回退','已回退')",
            (锁定编号,),
        ).fetchone():
            raise ValueError("该锁定已回退入匣·禁铸，铸入须拒已入匣锁定")
        # 锁内复检状态，拦截并发改态（含已铸/超时回退等）
        当前态 = conn.execute("SELECT 状态 FROM 锁定收据 WHERE 编号=?", (锁定编号,)).fetchone()["状态"]
        if 规.是否开启("铸入须先证明", True):
            if 当前态 != "已证":
                raise ValueError(f"只有已证锁定可铸入，当前是 {当前态}")
        elif 当前态 not in ("已证", "待证"):
            raise ValueError(f"状态 {当前态} 不可铸入")
        if conn.execute("SELECT 1 FROM 铸入账 WHERE 锁定编号=? AND 状态='已铸入'", (锁定编号,)).fetchone():
            raise ValueError("该锁定已铸入，勿重复记账")
        if conn.execute("SELECT 1 FROM 铸入账 WHERE 目标交易哈希=?", (目标哈希,)).fetchone():
            raise ValueError("目标交易哈希已存在")
        conn.execute(
            "INSERT INTO 铸入账(编号, 锁定编号, 目标交易哈希, 金额, 资产符号, 状态, 铸入于, 备注) VALUES (?,?,?,?,?,?,?,?)",
            (编号, 锁定编号, 目标哈希, 金额, 资产, "已铸入", 此刻(), 备注),
        )
        conn.execute("UPDATE 锁定收据 SET 状态='已铸' WHERE 编号=?", (锁定编号,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return 取(编号)


def 作废(编号: str, 原因: str) -> dict:
    row = 取(编号)
    if row["状态"] != "已铸入":
        raise ValueError("只有已铸入记录可作废")
    conn = 连接()
    try:
        conn.execute(
            "UPDATE 铸入账 SET 状态='作废', 备注=? WHERE 编号=?",
            ((原因 or "作废").strip(), 编号),
        )
        # 回滚锁定到已证，允许重新铸或回退
        conn.execute("UPDATE 锁定收据 SET 状态='已证' WHERE 编号=?", (row["锁定编号"],))
        conn.commit()
    finally:
        conn.close()
    return 取(编号)
