# -*- coding: utf-8 -*-
"""能力 #12 的持仓状态机（2026-11-17 新增）

## 为什么要有它
用户的质疑：「每天推荐的个股都不一样，如果一个股票今天推荐了，明天就不推荐了，那这股票还算好吗」
根因不是「5 日不重复」规则，而是 `build_picks_pool()` 只取 top=5 且**按量比排序** ——
一只票今天涨 1%、只要别的票量比更高就被挤掉。**「它不热了」和「它变差了」是两件事**。

## 做法（参照能力 #15 的 holdings 机制）
- 已推荐的标的写进 `picks_state.json` 的 `holdings`，**每日优先占名额**
- 只要没触发卖出条件，就**一直续推**（不参与新票的量比排名）
- 空出的名额才从当日候选池按原规则补

## 卖出条件（任一触发）
- **S1 止损**：收益 ≤ −8%，或收盘跌破 MA20
- **S2 止盈**：收益 ≥ +10%（用户经验「看着涨了快 10 个点就撤」）
- **S3 时间**：持有 ≥ 5 个交易日（报告口径 3~5 日）
- **S4 板块转弱**：所属板块 5 日动量 < −3%

## 状态文件
`<工作区>/.workbuddy/output/picks_state.json`
"""
from __future__ import annotations

import datetime
import io
import json
import os
from pathlib import Path

HARD_STOP = -8.0       # S1 %
TAKE_PROFIT = 10.0     # S2 %
MAX_DAYS = 5           # S3
SECTOR_M5_SELL = -3.0  # S4 %
WATCH_TAG = "观察档"    # 观察档不进 holdings（观察 ≠ 推荐）


def _path(workspace: str) -> Path:
    return Path(workspace) / ".workbuddy" / "output" / "picks_state.json"


def load(workspace: str) -> dict:
    p = _path(workspace)
    if p.exists():
        try:
            return json.load(io.open(p, encoding="utf-8"))
        except Exception:
            pass
    return {"last_date": None, "holdings": [], "history": []}


def save(workspace: str, st: dict) -> None:
    p = _path(workspace)
    p.parent.mkdir(parents=True, exist_ok=True)
    io.open(p, "w", encoding="utf-8").write(json.dumps(st, ensure_ascii=False, indent=1))


def _rows_after(code: str, start: str) -> list[tuple[datetime.date, float]]:
    """本地前复权日 K（从 start 起）。"""
    import duckdb
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import ths_cli
    # ⚠️ `DATE ?` 不是合法占位符（DuckDB 报 Parser Error）→ 日期用插值（格式已校验）、代码用 ? 绑定
    if not (len(start) == 10 and start[4] == "-" and start[7] == "-"):
        raise ValueError(f"日期格式非法: {start!r}")
    con = duckdb.connect(ths_cli.duckdb_path(), read_only=True)
    try:
        r = con.execute(
            "SELECT date, close FROM v_daily_qfq WHERE thscode = ? "
            f"AND date >= DATE '{start}' ORDER BY date", [code]).fetchall()
    finally:
        con.close()
    return [(x[0], float(x[1])) for x in r if x[1] is not None]


def check_sell(h: dict, date: str, sector_m5: dict | None = None) -> list[str]:
    """返回卖出原因列表；空 = 继续持有。"""
    reasons: list[str] = []
    try:
        rows = _rows_after(h["code"], h["entry_date"])
    except Exception as e:
        # ⚠️ 数据异常**不判卖出**（保守保留）—— 否则一次查询失败就会把持仓全清掉，
        #    而用户看到的是「今天全卖了」这种莫名其妙的结论。
        print(f"      ⚠️ {h.get('name')}({h['code']}) 取行情失败（{e}）→ 本轮保留，不判卖出")
        return []
    if len(rows) < 2:
        return []          # 当日刚买入，无次日数据
    last = rows[-1][1]
    ret = (last / h["entry_price"] - 1) * 100
    h["last"] = round(last, 2)
    h["ret"] = round(ret, 2)
    h["days"] = len(rows) - 1      # 入场日算第 0 天
    closes = [x[1] for x in rows]
    ma20 = sum(closes[-20:]) / min(20, len(closes))

    if ret <= HARD_STOP:
        reasons.append(f"S1 止损 {ret:+.2f}% ≤ {HARD_STOP}%")
    if last < ma20:
        reasons.append(f"S1 跌破 MA20（{last:.2f} < {ma20:.2f}）")
    if ret >= TAKE_PROFIT:
        reasons.append(f"S2 止盈 {ret:+.2f}% ≥ {TAKE_PROFIT}%")
    if h["days"] >= MAX_DAYS:
        reasons.append(f"S3 持有 {h['days']} 个交易日 ≥ {MAX_DAYS}")
    if sector_m5:
        m5 = sector_m5.get(h.get("sector") or "")
        if m5 is not None and m5 < SECTOR_M5_SELL:
            reasons.append(f"S4 板块 5 日 {m5:+.1f}% < {SECTOR_M5_SELL}%")
    return reasons


def promote(workspace: str, date: str, sector_m5: dict | None = None) -> tuple[list, list]:
    """检查现有 holdings：返回 (保留, 已卖出)。已卖出的写入 history。"""
    st = load(workspace)
    keep, sold = [], []
    for h in st.get("holdings") or []:
        rs = check_sell(h, date, sector_m5)
        if rs:
            h["sell_reasons"] = rs
            h["sell_date"] = date
            sold.append(h)
        else:
            keep.append(h)
    if sold:
        st.setdefault("history", []).extend(sold)
    st["holdings"] = keep
    save(workspace, st)
    return keep, sold


def record(workspace: str, date: str, stocks: list[dict], sector_of: dict | None = None) -> dict:
    """渲染完成后，把本期「非观察档」标的写进 holdings。已存在的不重复加。"""
    st = load(workspace)
    existing = {h["code"] for h in st.get("holdings") or []}
    added = []
    for s in stocks:
        tag = str(s.get("tag") or "")
        if WATCH_TAG in tag:
            continue                      # 观察档不进持仓
        code = s.get("code") or ""
        if not code or code in existing:
            continue
        price = float(str(s.get("price") or 0).replace(",", "") or 0)
        if price <= 0:
            continue
        st.setdefault("holdings", []).append({
            "code": code, "name": s.get("name"), "entry_date": date,
            "entry_price": price, "sector": (sector_of or {}).get(code, ""),
            "days": 0, "ret": 0.0, "rank": s.get("rank"),
        })
        added.append(code)
    st["last_date"] = date
    save(workspace, st)
    return {"added": added, "holdings": len(st.get("holdings") or [])}


def summary(workspace: str) -> str:
    st = load(workspace)
    hs = st.get("holdings") or []
    if not hs:
        return "持仓：空"
    parts = []
    for h in hs:
        parts.append(f"{h.get('name')}({h['code']}) 入场 {h['entry_date']}@{h['entry_price']} "
                     f"持 {h.get('days', 0)} 日 {h.get('ret', 0):+.2f}%")
    return "持仓 %d 只：" % len(hs) + " | ".join(parts)
