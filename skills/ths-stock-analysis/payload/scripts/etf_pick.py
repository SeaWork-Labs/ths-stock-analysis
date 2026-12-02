# -*- coding: utf-8 -*-
"""【能力 #15】板块轮动 → ETF 精选（带持仓状态机，保证推荐的连续性）

设计要点
--------
用户要求：① 基于板块轮动等指标 ② 推荐 ≤2 支 ③ 无满足可 0 支
         ④ **必须有连续性** —— 不能今天推、明天撤

第 ④ 条决定了它不能"每天重算一遍"。本脚本用**持仓状态文件**实现：
  · `holdings` 里的 ETF，只要**未触发卖出条件**，就**继续推荐**（哪怕板块动量今天排名掉了）
  · 只有触发卖出条件才移出，并记入 `history`（含持有天数与收益）
  · 每天最多新增到 2 支，空出的名额才补新标的

卖出条件（任一触发）
  S1 硬止损：收盘价 ≤ 入场净值 × (1 - 8%)
  S2 趋势破位：收盘价 < MA20
  S3 板块转弱：所属板块 5 日动量 < -3%
  S4 时间到期：持有 ≥ 20 个交易日

买入条件（全部满足）
  B1 板块 5 日动量 > 0
  B2 板块 20 日动量排名进前 20%（90 个板块）
  B3 ETF 收盘 > MA20，且 MA20 > MA60（趋势向上）
  B4 ETF 乖离 MA20 < +8%（不追高）
  B5 基金规模 ≥ 10 亿（流动性）

用法
----
    python etf_pick.py --date 2026-11-12 [--workspace W] [--reset] [--show-history]

    --reset        清空持仓状态（重新开始）
    --show-history 额外打印历史推荐记录
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ths_cli  # noqa: E402

MAX_HOLD = 2                 # 最多同时推荐 2 支
MIN_SCALE_YI = 10.0          # 规模下限（亿）
HARD_STOP = -8.0             # S1 硬止损（%）
SECTOR_M5_MIN = 0.0          # B1 板块 5 日动量下限
SECTOR_TOP_PCT = 0.20        # B2 排名前 20%
SECTOR_M5_SELL = -3.0        # S3 板块转弱阈值
MAX_BIAS = 8.0               # B4 乖离上限
MAX_DAYS = 20                # S4 时间止损


def _items(j):
    d = (j or {}).get("data")
    if isinstance(d, list):
        return d
    if isinstance(d, dict):
        for k in ("item", "stock_items", "items"):
            if isinstance(d.get(k), list):
                return d[k]
    return []


def _ms(d: str) -> str:
    return str(int(datetime.datetime.strptime(d, "%Y-%m-%d").timestamp() * 1000))


# ---------------------------------------------------------------- 数据
def load_pool(workspace: str) -> list:
    p = Path(workspace) / ".workbuddy" / "output" / "etf_pool.json"
    if not p.exists():
        raise SystemExit("缺少 etf_pool.json —— 请先运行建池脚本（见 SKILL.md 能力 #15）")
    return json.load(open(p, encoding="utf-8"))


def load_rotation(workspace: str, date: str) -> dict:
    """找当日轮动数据：优先 <output>/reco_MMDD/rotation_YYYYMMDD.json，再 <output>/。"""
    mmdd = date.replace("-", "")[4:]
    out = Path(workspace) / ".workbuddy" / "output"
    cands = [out / f"reco_{mmdd}" / f"rotation_{date.replace('-', '')}.json",
             out / f"rotation_{date.replace('-', '')}.json"]
    for c in cands:
        if c.exists():
            return json.load(open(c, encoding="utf-8"))
    raise SystemExit(f"缺少 {date} 的轮动数据（rotation_*.json）—— 请先跑 daily_prep")


def etf_tech(code: str, date: str) -> dict:
    """拉 ETF 近 120 日行情，算 MA20/MA60/乖离/近 5 日量比。"""
    st = _ms((datetime.date.fromisoformat(date) - datetime.timedelta(days=200)).isoformat())
    j = ths_cli.run(["fund", "history", "--thscode", code, "--start-ms", st,
                     "--end-ms", _ms(date), "--source", "remote", "--format", "json"])
    rows = []
    for it in _items(j):
        ms = it.get("date_ms")
        if not ms:
            continue
        d = (datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC)
             + datetime.timedelta(hours=8)).date()
        c = it.get("close_price") or it.get("unit_nav") or it.get("nav")
        if c:
            rows.append((d, float(c), float(it.get("turnover") or 0)))
    rows.sort()
    if len(rows) < 65:
        return {"ok": False, "why": f"K线仅 {len(rows)} 根"}
    cl = [r[1] for r in rows]
    last = cl[-1]
    ma20 = sum(cl[-20:]) / 20
    ma60 = sum(cl[-60:]) / 60
    vols = [r[2] for r in rows[-6:-1] if r[2]]
    vr = (rows[-1][2] / (sum(vols) / len(vols))) if vols and rows[-1][2] else None
    return {"ok": True, "last": last, "last_date": rows[-1][0].isoformat(),
            "ma20": ma20, "ma60": ma60,
            "bias20": (last / ma20 - 1) * 100,
            "above_ma20": last > ma20, "ma20_up": ma20 > ma60,
            "r5": (last / cl[-6] - 1) * 100, "r20": (last / cl[-21] - 1) * 100,
            "vr": vr}


# ---------------------------------------------------------------- 板块
def sector_stats(rot: dict) -> dict:
    """把 90 个板块按 m20 排名，返回 name → {m5, m20, m60, rank_pct}。"""
    rows = rot.get("rows") or []
    # 字段：name / code / m1 / m5 / m20 / m60 / vr / amt / last_c（m* 为区间涨跌幅%）
    def num(x):
        try:
            return float(x)
        except (TypeError, ValueError):
            return None

    scored = [(r.get("name"), num(r.get("m5")), num(r.get("m20")), num(r.get("m60")))
              for r in rows]
    valid = [s for s in scored if s[2] is not None]
    valid.sort(key=lambda x: -x[2])
    n = len(valid)
    out = {}
    for i, (nm, m5, m20, m60) in enumerate(valid):
        out[nm] = {"m5": m5, "m20": m20, "m60": m60, "rank": i + 1, "rank_pct": (i + 1) / n}
    return out


def map_etf(sector: str, pool: list, used: set) -> dict | None:
    """板块名 → 对应 ETF。

    ⚠️ 用 `sectors`（由 `fund holdings` 前十大持仓 + sector_members 反推的**真实行业归属**）
    做**精确匹配**，不要用关键词包含 ——
    2026-11-12 实测：关键词包含会把「消费ETF」（持仓是白酒/饮料/养殖）匹配到「消费电子」板块，
    完全错误。同时**排除宽基**（沪深300/中证1000/创业板50/科创50 不属于任何行业）。
    """
    hits = [e for e in pool
            if e["code"] not in used
            and not e.get("broad")
            and sector in (e.get("sectors") or [])]
    if not hits:
        return None
    hits.sort(key=lambda x: -(x.get("scale_yi") or 0))
    return hits[0]


# ---------------------------------------------------------------- 状态
def load_state(workspace: str) -> dict:
    p = Path(workspace) / ".workbuddy" / "output" / "etf_reco_state.json"
    if p.exists():
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            pass
    return {"last_date": None, "holdings": [], "history": []}


def save_state(workspace: str, st: dict) -> None:
    p = Path(workspace) / ".workbuddy" / "output" / "etf_reco_state.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = str(p) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def trading_days_between(d1: str, d2: str) -> int:
    """粗略交易日数（按自然日 ×5/7 估算，状态机够用）。"""
    a = datetime.date.fromisoformat(d1)
    b = datetime.date.fromisoformat(d2)
    return max(1, round((b - a).days * 5 / 7))


# ---------------------------------------------------------------- 主流程
def run(date: str, workspace: str, reset: bool, show_history: bool, html_out: bool = False) -> int:
    pool = load_pool(workspace)
    rot = load_rotation(workspace, date)
    sec = sector_stats(rot)
    st = {"last_date": None, "holdings": [], "history": []} if reset else load_state(workspace)

    print("═" * 72)
    print(f"能力 #15 · 板块轮动 → ETF 精选 · {date}")
    print(f"板块池 {len(sec)} 个 · ETF 池 {len(pool)} 只 · 现有持仓 {len(st['holdings'])} 支")
    print("═" * 72)

    # ---- 1) 检查已有持仓 ----
    kept, sold = [], []
    for h in st["holdings"]:
        t = etf_tech(h["code"], date)
        days = trading_days_between(h["entry_date"], date)
        h["days"] = days
        reasons = []
        if not t.get("ok"):
            reasons.append(f"数据异常（{t.get('why')}）")
        else:
            h["last"] = t["last"]
            h["ret"] = (t["last"] / h["entry_nav"] - 1) * 100
            # 渲染所需的字段（HTML 用）
            h["ma20"] = round(t["ma20"], 4)
            h["ma60"] = round(t["ma60"], 4)
            h["bias20"] = round(t["bias20"], 2)
            h["r5"] = round(t["r5"], 2)
            s = sec.get(h.get("sector") or "", {})
            h["m5"] = s.get("m5")
            h["m20"] = s.get("m20")
            h["rank"] = s.get("rank")
            if h["ret"] <= HARD_STOP:
                reasons.append(f"S1 硬止损 {h['ret']:+.1f}% ≤ {HARD_STOP}%")
            if not t["above_ma20"]:
                reasons.append(f"S2 跌破 MA20（{t['last']:.3f} < {t['ma20']:.3f}）")
            if s.get("m5") is not None and s["m5"] < SECTOR_M5_SELL:
                reasons.append(f"S3 板块 5 日 {s['m5']:+.1f}% < {SECTOR_M5_SELL}%")
            if days >= MAX_DAYS:
                reasons.append(f"S4 持有 {days} 个交易日 ≥ {MAX_DAYS}")
        if reasons:
            h["sell_reasons"] = reasons
            sold.append(h)
        else:
            h.pop("is_new", None)
            kept.append(h)

    if sold:
        print("\n┌─ 卖出（触发条件，移出持仓）")
        for h in sold:
            print(f"│ {h['name']}({h['code']}) 持有 {h.get('days')} 日 "
                  f"收益 {h.get('ret', 0):+.2f}%")
            for r in h["sell_reasons"]:
                print(f"│   · {r}")
        print("└─")
        st["history"].extend([{**h, "sell_date": date} for h in sold])

    # ---- 2) 续推（未触发的继续推荐，这是「连续性」的核心） ----
    if kept:
        print("\n┌─ 续推（仍在持有，未触发卖出）")
        for h in kept:
            s = sec.get(h.get("sector") or "", {})
            print(f"│ {h['name']}({h['code']}) {h.get('last')} 收益 {h.get('ret', 0):+.2f}% "
                  f"持有 {h.get('days')} 日 | 板块「{h.get('sector')}」5日 {s.get('m5', 0):+.1f}%")
        print("└─")

    # ---- 3) 补新标的 ----
    slots = MAX_HOLD - len(kept)
    new = []
    cand_log = []          # 供 HTML「板块筛选过程」表格使用
    if slots > 0:
        used = {h["code"] for h in kept} | {h["code"] for h in sold}
        print(f"\n┌─ 补选（空余 {slots} 个名额）")
        # B1 + B2：板块初筛
        cands = []
        for nm, s in sec.items():
            if s.get("m5") is None or s.get("m20") is None:
                continue
            if s["m5"] <= SECTOR_M5_MIN:
                continue
            if s["rank_pct"] > SECTOR_TOP_PCT:
                continue
            e = map_etf(nm, pool, used)
            if not e:
                continue
            if (e.get("scale_yi") or 0) < MIN_SCALE_YI:
                continue
            cands.append({"sector": nm, "m5": s["m5"], "m20": s["m20"],
                          "rank": s["rank"], "etf": e})
        # 去重：同一只 ETF 可能被多个板块匹配（如机器人ETF 同时挂自动化设备/汽车零部件），
        # 只保留动量最强的那个板块，避免重复评估与重复占名额
        _best = {}
        for c in cands:
            k = c["etf"]["code"]
            if k not in _best or c["m20"] > _best[k]["m20"]:
                _best[k] = c
        cands = list(_best.values())
        print(f"│ 板块初筛（m5>0 且 m20 排名前 {int(SECTOR_TOP_PCT*100)}%）：{len(cands)} 个板块有对应 ETF")
        if not cands:
            print("│ 无符合条件的板块 → 本日不新增推荐")
        else:
            # B3/B4：ETF 技术面
            techs = ths_cli.run_many(
                [["fund", "history", "--thscode", c["etf"]["code"],
                  "--start-ms", _ms((datetime.date.fromisoformat(date) - datetime.timedelta(days=200)).isoformat()),
                  "--end-ms", _ms(date), "--source", "remote", "--format", "json"] for c in cands],
                workers=6)
            scored = []
            for c, j in zip(cands, techs):
                t = {}
                rows = []
                for it in _items(j):
                    ms = it.get("date_ms")
                    if not ms:
                        continue
                    d = (datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC)
                         + datetime.timedelta(hours=8)).date()
                    v = it.get("close_price") or it.get("unit_nav") or it.get("nav")
                    if v:
                        rows.append((d, float(v), float(it.get("turnover") or 0)))
                rows.sort()
                if len(rows) < 65:
                    print(f"│ ✗ {c['etf']['name']}：K线不足 {len(rows)} 根")
                    continue
                cl = [r[1] for r in rows]
                last = cl[-1]
                ma20 = sum(cl[-20:]) / 20
                ma60 = sum(cl[-60:]) / 60
                bias = (last / ma20 - 1) * 100
                above = last > ma20
                up = ma20 > ma60
                ok = above and up and bias < MAX_BIAS
                why = "" if ok else (
                    "MA20 &lt; MA60（趋势未转）" if not up else
                    ("未站上 MA20" if not above else f"乖离 {bias:+.1f}% 过高"))
                cand_log.append({
                    "sector": c["sector"], "m20": round(c["m20"], 2), "rank": c["rank"],
                    "etf_name": c["etf"]["name"], "etf_code": c["etf"]["code"],
                    "last": round(last, 4), "ma20": round(ma20, 4), "ma60": round(ma60, 4),
                    "bias": round(bias, 2), "ok": ok, "why": why})
                print(f"│ {'✓' if ok else '✗'} {c['etf']['name']:<20} 板块「{c['sector']}」"
                      f"m20 {c['m20']:+.1f}%(#{c['rank']}) | 现价 {last:.3f} "
                      f"MA20 {ma20:.3f} MA60 {ma60:.3f} 乖离 {bias:+.1f}%")
                if ok:
                    # 得分：板块动量 0.6 + ETF 相对强度 0.4（乖离越小越安全）
                    rs20 = (last / cl[-21] - 1) * 100          # ETF 自身 20 日涨幅
                    part_sec = c["m20"] * 0.6
                    part_rs = rs20 * 0.4
                    part_pen = max(0, bias) * 0.5
                    score = part_sec + part_rs - part_pen
                    scored.append((score, c, last, bias,
                                   {"rs20": round(rs20, 2), "part_sec": round(part_sec, 2),
                                    "part_rs": round(part_rs, 2), "part_pen": round(part_pen, 2),
                                    "ma20": round(ma20, 4), "ma60": round(ma60, 4)}))
            scored.sort(key=lambda x: -x[0])
            for score, c, last, bias, parts in scored[:slots]:
                new.append({
                    "code": c["etf"]["code"], "name": c["etf"]["name"],
                    "sector": c["sector"], "entry_date": date, "entry_nav": round(last, 4),
                    "entry_score": round(score, 2), "days": 0, "last": last, "ret": 0.0,
                    "is_new": True,
                    "ma20": parts["ma20"], "ma60": parts["ma60"],
                    "bias20": round(bias, 2),
                    "m5": c["m5"], "m20": c["m20"], "rank": c["rank"],
                    "why": {
                        "sec_cnt": len(sec), "rank": c["rank"], "m5": round(c["m5"], 2),
                        "m20": round(c["m20"], 2), "bias": round(bias, 2),
                        "rs20": parts["rs20"], "part_sec": parts["part_sec"],
                        "part_rs": parts["part_rs"], "part_pen": parts["part_pen"],
                        "score": round(score, 2),
                        "scale_yi": c["etf"].get("scale_yi"),
                        "sectors": (c["etf"].get("sectors") or [])[:3],
                    },
                })
                print(f"│ → **新推荐** {c['etf']['name']}({c['etf']['code']}) 得分 {score:.1f}")
            # 🔒 断言：多头排列的必然关系（ma60 < ma20 < last）。防止变量泄漏再次静默出错
            for _sc, _c, _last, _bias, _p in scored:
                assert _p["ma60"] < _p["ma20"] < _last, (
                    f"数据异常：{_c['etf']['name']} ma60={_p['ma60']} ma20={_p['ma20']} last={_last}"
                    " —— 多头排列应满足 ma60 < ma20 < last，可能是变量取值错误")
            if not scored:
                print("│ 无 ETF 同时满足「站上 MA20 + MA20>MA60 + 乖离<+8%」→ 本日不新增推荐")
        print("└─")

    st["holdings"] = kept + new
    st["last_date"] = date
    save_state(workspace, st)

    # ---- 4) 最终清单 ----
    print("\n" + "═" * 72)
    print(f"【{date} 推荐结果】共 {len(st['holdings'])} 支（上限 {MAX_HOLD}）")
    if not st["holdings"]:
        print("  ⚠️ 本日无符合条件的 ETF —— **不推荐**（空仓也是决策）")
    else:
        new_codes = {x["code"] for x in new}
        for i, h in enumerate(st["holdings"], 1):
            tag = "**新增**" if h["code"] in new_codes else "续推"
            s = sec.get(h.get("sector") or "", {})
            print(f"  {i}. [{tag}] {h['name']}（{h['code']}）")
            print(f"     板块：{h.get('sector')} | 入场 {h.get('entry_date')} @ {h.get('entry_nav')}"
                  f" | 现价 {h.get('last')} | 收益 {h.get('ret', 0):+.2f}% | 持有 {h.get('days')} 日")
            print(f"     板块动量：5日 {s.get('m5', 0):+.2f}% / 20日 {s.get('m20', 0):+.2f}%"
                  f"（#{s.get('rank', '-')}）")
    print("═" * 72)

    # ---- HTML 输出 ----
    if html_out:
        try:
            from gen_etf_reco import render as _render
            _data = {
                "date": date,
                "holdings": st["holdings"],
                "candidates": cand_log,
                "sold": [dict(x, is_new=False) for x in sold],
                "sec_count": len(sec),
                "pool_count": len(pool),
                "note": (
                    f"数据来源：hithink-finance CLI（<b>fund profile</b> 取名称/规模/净值、"
                    f"<b>fund holdings</b> 取前十大持仓反推行业、<b>fund history</b> 取日线算 MA20/MA60/乖离）；"
                    f"板块动量取自当日轮动数据 rotation_{date.replace('-', '')}.json（90 个同花顺二级行业）。"
                    f"<br><b>ETF 行业归属由持仓反推</b>（非名称关键词匹配）—— "
                    f"例如消费ETF 的持仓是白酒/饮料/养殖，若按名称匹配会被错配到「消费电子」。"
                    f"宽基（沪深300/中证1000/创业板50/科创50）已排除，不参与行业轮动。"
                    f"<br><b>本能力尚未回测</b>：收益特征是「趋势跟随 + 时间止损」，"
                    f"<b>不要假设它优于买入持有</b>；首轮实盘请小仓位试。"
                    f"<br>报告日期 {date}，仅为研究参考，<b>不构成个人投资建议</b>。")
            }
            _html = _render(_data)
            _p = Path(workspace) / f"ETF精选_{date.replace('-', '')}.html"
            _p.write_text(_html, encoding="utf-8")
            print(f"\n📄 HTML -> {_p}（{len(_html.encode('utf-8')):,} bytes）")
        except Exception as e:                       # noqa: BLE001
            print(f"\n[WARN] HTML 渲染失败：{e}")

    if show_history and st.get("history"):
        print("\n【历史记录】")
        for h in st["history"][-12:]:
            print(f"  {h.get('entry_date')} → {h.get('sell_date')} {h['name']} "
                  f"{h.get('ret', 0):+.2f}%（{h.get('days')} 日）| {h.get('sell_reasons', [''])[0][:40]}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="能力 #15：板块轮动 → ETF 精选（带持仓状态机）")
    ap.add_argument("--date", help="交易日 YYYY-MM-DD")
    ap.add_argument("--workspace", default=os.environ.get("THS_WORKSPACE") or os.getcwd())
    ap.add_argument("--reset", action="store_true", help="清空持仓状态")
    ap.add_argument("--show-history", action="store_true")
    ap.add_argument("--html", action="store_true", help="同时生成 HTML 报告")
    a = ap.parse_args()
    if not a.date:
        ap.error("缺少 --date")
    return run(a.date, a.workspace, a.reset, a.show_history, a.html)


if __name__ == "__main__":
    sys.exit(main())
