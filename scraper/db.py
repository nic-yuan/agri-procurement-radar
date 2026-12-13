# -*- coding: utf-8 -*-
"""数据库结构、单位换算规则与连接工具（抓取端与分析端共用）。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = PROJECT_ROOT / "data" / "agri.db"

# 仅保留可换算为「斤」的重量单位；按个/袋/箱等计价的非标品不参与波动分析
UNIT_TO_JIN_FACTOR = {
    "斤": 1.0,
    "公斤": 0.5,   # 1 公斤 = 2 斤 ⇒ 元/斤 = 元/公斤 ÷ 2
    "千克": 0.5,
    "kg": 0.5,
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    id           INTEGER PRIMARY KEY,   -- 源站记录 id，用于幂等写入
    pub_date     TEXT    NOT NULL,      -- 发布日期 YYYY-MM-DD
    prod_name    TEXT    NOT NULL,      -- 品名
    prod_cat     TEXT,                  -- 一级品类：蔬菜/水果/肉禽蛋/水产/粮油
    prod_pcat    TEXT,                  -- 二级品类：叶菜类/茄果类…
    low_price    REAL,                  -- 最低价（元/unit_info）
    high_price   REAL,                  -- 最高价
    avg_price    REAL,                  -- 均价（分析主用）
    place        TEXT,                  -- 产地
    spec_info    TEXT,                  -- 规格
    unit_info    TEXT                   -- 计价单位：斤/公斤
);

CREATE INDEX IF NOT EXISTS idx_prices_name_date ON prices(prod_name, pub_date);
CREATE INDEX IF NOT EXISTS idx_prices_date      ON prices(pub_date);
CREATE INDEX IF NOT EXISTS idx_prices_cat       ON prices(prod_cat);

-- 抓取进度表，用于断点续传
CREATE TABLE IF NOT EXISTS fetch_log (
    pub_date   TEXT PRIMARY KEY,
    fetched_at TEXT NOT NULL,
    row_count  INTEGER NOT NULL
);
"""

# 去重键：只有这 8 个字段完全相同才算同一行。
# 实测：同日同品种同规格但价差一倍的记录（如蚕豆 10.25 vs 5.35）是**不同的货**
# （不同二级品类/不同批次），不能按名字粗暴合并，所以价格与单位必须进键。
DEDUPE_KEY = ("pub_date", "prod_name", "prod_cat", "prod_pcat",
              "place", "spec_info", "avg_price", "unit_info")

UNIQUE_INDEX_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_prices_natural
    ON prices(pub_date, prod_name, prod_cat, prod_pcat,
              place, spec_info, avg_price, unit_info);
"""


def dedupe_exact(conn: sqlite3.Connection) -> int:
    """删除完全重复的行，同组保留 id 最大的一条。返回删除行数。

    只删 8 个字段全等的行；同名但价格不同的记录一律保留。
    """
    key = ", ".join(DEDUPE_KEY)
    cur = conn.execute(
        "DELETE FROM prices WHERE id NOT IN "
        "(SELECT MAX(id) FROM prices GROUP BY %s)" % key
    )
    removed = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
    return removed


def connect(readonly: bool = False) -> sqlite3.Connection:
    """连接数据库；分析端以只读方式打开更安全。"""
    if readonly:
        return sqlite3.connect(f"file:{DEFAULT_DB}?mode=ro", uri=True)
    return sqlite3.connect(DEFAULT_DB)


def init_db(db_path: Path | None = None) -> sqlite3.Connection:
    """确保表结构存在并清理完全重复行，返回可写连接。

    顺序很重要：先建表与普通索引 → 去重 → 再建唯一索引。
    反过来会在已有重复数据的库上直接失败。
    """
    path = Path(db_path) if db_path else DEFAULT_DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    removed = dedupe_exact(conn)
    conn.executescript(UNIQUE_INDEX_SQL)
    conn.commit()
    if removed:
        print("[*] 清理完全重复行: %d 行" % removed)
    return conn
