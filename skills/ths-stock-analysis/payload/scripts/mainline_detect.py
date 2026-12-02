# -*- coding: utf-8 -*-
"""能力 #14 主线探测 —— **算法唯一实现**（价格 × 情绪 × 资金 三维度判「持续主线」）。

## 为什么需要这个能力（2026-10-17 用户提出）
用户原话：「最近有没有主线，不是那种只持续一两天的那种」。
现有能力能回答「今天什么板块最强」（#7 轮动）和「今天什么题材在涨停」（#6 情绪），
但**都只看单日**。单日最强 ≠ 主线：实测 2026-10-16 的领涨是「军工装备 +5.61%」，
而它 20 日动量是 **-6.1%**（当日脉冲）；反过来「半导体」连续 10 天有涨停，
但板块 20 日 **-14.3%**（每天有人涨停、板块在跌的散点行情）。
→ 本能力把「持续」判据固化成代码，输出**分类结论**，而不是又给一张排名表。

## 三个维度（缺一不可）
| 维度 | 指标 | 为什么不能省 |
|---|---|---|
| **A 价格** | 板块指数 r5 / r10 / r20 + 三窗口排名 + 近 10 日上涨天数占比 + 20 日最大回撤 | 只看 r5 → 把脉冲当主线；只看 r20 → 把已退潮的当主线 |
| **B 情绪** | 涨停原因归并到主题桶后的「出现天数 / 累计家数 / 前3日均→近3日均」 | 价格是结果，涨停原因是**资金愿意反复做**的证据 |
| **C 资金** | 量能比（近5日均额 ÷ 近20日均额） | 缩量上涨的「主线」不可持续 |

## 分类（判定阈值写死在这里，调参只改这一处）
- **persistent 持续主线**：主题 `days ≥ 6` 且 家数未明显衰减（`last3 ≥ prev3×0.7`），
  且其代表板块里**至少一个 r20 > 0**（价格与情绪双确认）。
- **emerging 刚起（持续性待验证）**：主题 `days ≤ 4` 且 `last3 ≥ 3`（近期才放量）。
- **fading 退潮**：主题 `days ≥ 5` 且 `last3 < prev3×0.6`；或板块 `r20 > 0` 但 `r5 < 0`。
- **scatter 伪持续（散点）**：主题 `days ≥ 8` 但**其代表板块 r20 全为负** —— 每天都有人涨停、板块在跌。
- **none 无主线**：没有任何主题落在 persistent。

## 用法
    python mainline_detect.py --date 2026-10-16                 # 打印体检报告
    python mainline_detect.py --date 2026-10-16 --json out.json # 落盘供渲染器/Agent 用
    python mainline_detect.py --selftest                        # 判定逻辑正/负例自证
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
import time
from pathlib import Path

import sector_pool
import ths_cli

# ================= 参数（调参只改这里） =================
LOOKBACK_DAYS = 70          # 自然日回溯（≈45 个交易日，够算 r20 + 余量）
N_HOT_DAYS = 10             # 主题持续性统计的交易日窗口
RANK_TOP = 20               # 「排名进前 N」阈值
UP_RATIO_MIN = 60.0         # 近 10 日上涨天数占比下限（%）
PERSIST_MIN_DAYS = 6        # persistent 的主题出现天数下限
EMERGING_MAX_DAYS = 4       # emerging 的主题出现天数上限
FADE_RATIO = 0.6            # 家数衰减判定：last3 < prev3 × 0.6
ACCEL_RATIO = 1.5           # 家数加速判定：last3 ≥ prev3 × 1.5 且 last3 ≥ 3 → 「刚起」

# ================= 主题桶（唯一来源；含关键词与代表板块） =================
# 关键词按 `limit_up_reason` 文本**包含匹配**；一票可入多桶。
# 代表板块用于「价格 × 情绪」交叉确认 —— 名字必须存在于 sector_pool。
THEMES = [
    ("AI 内容/传媒", ["AI漫剧", "AI短剧", "微短剧", "AI应用", "AIGC", "影视IP", "出版发行",
                     "图书出版", "短剧", "影视", "文化传媒", "传媒", "院线", "数字阅读", "IP"],
     ["文化传媒", "影视院线", "游戏", "软件开发"]),
    ("机器人", ["人形机器人", "机器人", "减速器", "伺服", "灵巧手", "具身智能", "丝杠"],
     ["自动化设备", "通用设备", "电机", "专用设备"]),
    ("低空经济", ["低空经济", "飞行汽车", "eVTOL", "无人机", "通用航空", "低空空域"],
     ["航天装备", "军工装备", "汽车零部件", "通用设备"]),
    ("军工/航天", ["军工", "商业航天", "卫星", "航天", "航空发动机", "导弹", "军贸"],
     ["军工装备", "军工电子", "航天装备"]),
    ("固态电池/锂电", ["固态电池", "锂电", "钠离子", "电解液", "隔膜", "正极", "负极", "电池"],
     ["电池", "能源金属", "其他电源设备"]),
    ("创新药/医药", ["创新药", "减肥药", "GLP-1", "CRO", "疫苗", "中药", "医疗器械",
                   "抗生素", "生物制品", "医药"],
     ["化学制药", "生物制品", "医疗服务", "医疗器械", "中药", "医药商业"]),
    ("半导体/电子", ["半导体", "芯片", "存储", "PCB", "面板", "MLCC", "光模块", "算力",
                   "高阶HDI", "元件", "液冷"],
     ["半导体", "元件", "光学光电子", "电子化学品", "消费电子", "其他电子", "通信设备"]),
    ("资源/有色", ["黄金", "稀土", "铜", "铝", "煤炭", "钨", "锂矿", "贵金属", "小金属"],
     ["贵金属", "工业金属", "小金属", "金属新材料", "煤炭开采加工", "钢铁"]),
    ("消费/零售", ["白酒", "食品", "饮料", "免税", "旅游", "零售", "百货", "冰雪", "家电"],
     ["白酒", "饮料制造", "食品加工制造", "零售", "旅游及酒店", "小家电", "白色家电", "家居用品"]),
    ("化工", ["染料", "钛白粉", "纯碱", "磷化工", "氟化工", "有机硅"],
     ["化学制品", "化学原料", "化学纤维", "非金属材料", "农化制品", "塑料制品"]),
    # ⚠️ 2026-10-21 补：此前 10 个桶都不含「数据要素」，而当日它是**逆市最强**的方向
    #    （国家数据集团 10-20 挂牌、板块 10 余只封板、利亚德/三维天地/慧辰/兆讯 4 只 20% 涨停）
    #    → 情绪维度完全统计不到它。这是**覆盖缺口**，不是"为了让结论好看"。
    ("数据要素/信创", ["数据要素", "数据确权", "数据资产", "数据交易", "数据集团",
                   "东数西算", "数字经济", "信创", "数据库", "数据安全", "数据标注",
                   "词元", "高质量数据集"],
     ["IT服务", "软件开发", "计算机设备", "通信服务"]),
]
THEME_KW = {n: kws for n, kws, _ in THEMES}
THEME_SEC = {n: secs for n, _, secs in THEMES}


# ================= 取数 =================
def _ms(d: datetime.date) -> str:
    return str(int(time.mktime(d.timetuple()) * 1000))


def _num(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def out_root(workspace: str | None = None) -> Path:
    """本地 output 根目录（与 `daily_prep.py` 完全一致：`<工作区>/.workbuddy/output`）。"""
    w = workspace or os.environ.get("THS_WORKSPACE") or os.getcwd()
    return Path(w) / ".workbuddy" / "output"


def _rows_from_env(j: dict) -> list:
    """从 CLI 信封里解出 [(date, close, turnover)]（升序）。"""
    rows = []
    if not (j or {}).get("ok"):
        return rows
    for it in ((j.get("data") or {}).get("item") or []):
        ms = it.get("date_ms")
        if not ms:
            continue
        d = (datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC)
             + datetime.timedelta(hours=8)).date()
        rows.append((d, _num(it.get("close_price")), _num(it.get("turnover"))))
    rows.sort()
    return rows


def fetch_index(codes: list[str], start: datetime.date, target: datetime.date,
                root: Path, refresh: bool = False) -> dict:
    """指数日线：**本地缓存优先**（`reco_MMDD/idx_*.json`，与 daily_prep 同路径同格式），
    缺/不够长/未覆盖目标日才走远端，并把远端结果**落盘**供下次与其它能力复用。

    返回值：{code: [(date, close, turnover), ...]}
    """
    D = root / f"reco_{target.strftime('%m%d')}"
    D.mkdir(parents=True, exist_ok=True)
    out, need = {}, []
    for c in codes:
        fp = D / f"idx_{c.replace('.', '_')}.json"
        if fp.exists() and not refresh:
            try:
                rows = _rows_from_env(json.loads(fp.read_text(encoding="utf-8")))
                if rows and rows[0][0] <= start and rows[-1][0] >= target:
                    out[c] = rows
                    continue
            except Exception:
                pass
        need.append(c)

    if need:
        print(f"  指数：本地命中 {len(out)}/{len(codes)}，拉取 {len(need)} 条…")
        args = [["index", "history", "--thscode", c, "--start-ms", _ms(start), "--end-ms", _ms(target),
                 "--source", "remote", "--format", "json"] for c in need]
        res = ths_cli.run_many(args, workers=10, timeout=180, retries=1)
        for c, jj in zip(need, res):
            out[c] = _rows_from_env(jj)
            if (jj or {}).get("ok"):
                (D / f"idx_{c.replace('.', '_')}.json").write_text(
                    json.dumps(jj, ensure_ascii=False), encoding="utf-8")   # 与 daily_prep 同格式
    else:
        print(f"  指数：全部命中本地缓存（{len(codes)} 条）")
    return out


def fetch_limitup(dates: list[datetime.date], root: Path, refresh: bool = False) -> list:
    """涨停池：**本地缓存优先**（`lu_MMDD.json`，与 daily_prep 同路径同格式），缺失才拉并落盘。

    ⚠️ `--size` 上限 **200**（传 300 会 CLI_BAD_ARGUMENT）；**必须校验 ok** ——
       否则取数失败会被当成「当日 0 家涨停」，结论直接反向（2026-10-17 实测踩到）。
    """
    out, need = [], []
    for d in dates:
        fp = root / f"lu_{d.strftime('%m%d')}.json"
        hit = None
        if fp.exists() and not refresh:
            try:
                jj = json.loads(fp.read_text(encoding="utf-8"))
                d0 = jj.get("data") or {}
                items = d0.get("item") or d0.get("stock_items") or []
                if (jj or {}).get("ok") and items:
                    hit = items
            except Exception:
                pass
        if hit is None:
            need.append(d)
            out.append((d, None))          # 占位，稍后填
        else:
            out.append((d, [str(x.get("limit_up_reason") or "") for x in hit]))

    if need:
        print(f"  涨停池：本地命中 {len(dates)-len(need)}/{len(dates)}，拉取 {len(need)} 天…")
        args = [["special", "limit-up-pool", "--date-ms", _ms(d), "--size", "200", "--format", "json"]
                for d in need]
        res = ths_cli.run_many(args, workers=5, timeout=180, retries=1)
        fetched = {}
        for d, jj in zip(need, res):
            if not (jj or {}).get("ok"):
                err = ((jj or {}).get("error") or {})
                raise SystemExit(f"❌ 涨停池取数失败 {d}：{err.get('code')} {err.get('message', '')[:80]}")
            d0 = jj.get("data") or {}
            items = d0.get("item") or d0.get("stock_items") or []
            fetched[d] = [str(x.get("limit_up_reason") or "") for x in items]
            (root / f"lu_{d.strftime('%m%d')}.json").write_text(
                json.dumps(jj, ensure_ascii=False), encoding="utf-8")       # 与 daily_prep 同格式
        out = [(d, fetched[d] if r is None else r) for d, r in out]
    else:
        print(f"  涨停池：全部命中本地缓存（{len(dates)} 天）")

    return [(d, len(r or []), r or []) for d, r in out]


# ================= 指标 =================
def _pct(series, n):
    if len(series) < n + 1:
        return None
    a, b = series[-n - 1][1], series[-1][1]
    return (b / a - 1) * 100 if a else None


def _mdd(series, n):
    seg = [x[1] for x in series[-n:]]
    if len(seg) < 2:
        return None
    peak, worst = seg[0], 0.0
    for v in seg:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst * 100


def _up_ratio(series, n):
    seg = series[-(n + 1):]
    if len(seg) < n + 1:
        return None
    return sum(1 for i in range(1, len(seg)) if seg[i][1] > seg[i - 1][1]) / n * 100


def _vol_ratio(series):
    amts = [x[2] for x in series if x[2] > 0]
    if len(amts) < 21:
        return None
    a20 = sum(amts[-20:]) / 20
    return (sum(amts[-5:]) / 5 / a20) if a20 else None


# ================= 判定 =================
def classify_theme(t: dict, sector_r20: dict, sector_r5: dict) -> tuple[str, str]:
    """返回 (kind, reason)。kind ∈ persistent / emerging / fading / scatter / neutral。

    ⚠️ **两条容易判错的边界，都是 2026-10-16 真实数据暴露后补的**：
    1. **「20 日为正」不等于「价格还在向上」**。曾有主题因代表板块「生物制品 r20 +0.3%」被判成持续主线，
       但该板块 r5 **-9.0%**、近 10 日只涨 2 天 —— 明显在跌。
       → persistent 的价格条件是 **r20 > 0 且 r5 > 0（双窗口一致）**，只 r20>0 不够。
    2. **「出现天数多 + 家数突然放大」是「刚起」，不是「散点」**。军工/航天前 8 天每天 0~2 家、
       最后一天 13 家 → 按 days≥8 会被误判成散点，实际是刚爆发。
       → 先判 `accel`（家数翻 1.5 倍且 ≥3 家）→ emerging，再判散点。

    ⚠️ **分支顺序有讲究**：「家数衰减」优先于「散点」—— 一个 days=9、家数从 6.3 腰斩到 0.7、
    板块还在跌的主题，真正的问题是**已经退潮**，不是「每天都有人涨停」。
    阈值全部来自模块常量，别在各处硬编码。
    """
    days, prev3, last3 = t["days"], t["prev3"], t["last3"]
    secs = [s for s in t.get("sectors") or [] if s in sector_r20]
    price_ok = any(sector_r20[s] > 0 for s in secs)
    # 价格仍在向上：r20>0 **且** r5>0
    rising = sorted(
        [(s, sector_r20[s], sector_r5.get(s, -999)) for s in secs
         if sector_r20[s] > 0 and sector_r5.get(s, -999) > 0],
        key=lambda z: -z[1])
    decay = prev3 > 0 and last3 < prev3 * FADE_RATIO
    accel = prev3 > 0 and last3 >= prev3 * ACCEL_RATIO and last3 >= 3

    if days >= 5 and decay:
        return "fading", f"家数从前期日均 {prev3:.1f} 家降到 {last3:.1f} 家（衰减 {(1-last3/prev3)*100:.0f}%）"
    if days >= PERSIST_MIN_DAYS and rising:
        s, r20, r5 = rising[0]
        return "persistent", (f"涨停 {days} 天持续出现、家数未衰减；"
                              f"代表板块 {s} 20 日 {r20:+.1f}% / 5 日 {r5:+.1f}% 双窗口为正 → 价格与情绪双确认")
    if accel:
        return "emerging", (f"前期日均仅 {prev3:.1f} 家、近 3 日均 {last3:.1f} 家"
                            f"（放大 {last3/max(prev3,0.1):.1f} 倍）→ 刚起，持续性未验证")
    if days >= 8 and not price_ok:
        return "scatter", "涨停多天都有，但代表板块 20 日动量全为负 → 散点行情，不是主线"
    if days >= PERSIST_MIN_DAYS and secs:
        return "fading", (f"涨停出现 {days} 天，但代表板块 20 日动量为负、或 20 日为正而近 5 日已转负 "
                          f"→ 情绪在、价格不在")
    if days <= EMERGING_MAX_DAYS and last3 >= 3:
        return "emerging", f"仅在 {days} 天内出现、近 3 日均 {last3:.1f} 家 → 刚起，持续性未验证"
    return "neutral", ""


def detect(date: str | None = None, n_hot: int = N_HOT_DAYS,
           workspace: str | None = None, refresh: bool = False) -> dict:
    """主线体检主入口。返回结构化结果（不打印；原始数据**落盘复用**）。"""
    end = datetime.date.fromisoformat(date) if date else datetime.date.today()
    start = end - datetime.timedelta(days=LOOKBACK_DAYS)
    codes = sector_pool.codes(with_benchmark=True)
    root = out_root(workspace)
    print(f"  本地数据目录：{root}")

    hist = fetch_index(codes, start, end, root, refresh)
    bench = hist.get("000001.SH") or []
    if len(bench) < 22:
        raise SystemExit(f"❌ 上证日线不足（{len(bench)} 根），无法定位交易日 —— 检查数据可用性或日期")
    trade_dates = [x[0] for x in bench]
    latest = trade_dates[-1]
    if date and latest != datetime.date.fromisoformat(date):
        raise SystemExit(f"❌ 目标日 {date} 无行情：区间内最新交易日是 {latest}")

    sectors = []
    for c in sector_pool.codes():
        s = hist.get(c) or []
        if len(s) < 22:
            continue
        sectors.append(dict(code=c, name=sector_pool.name_of(c),
                            r5=_pct(s, 5), r10=_pct(s, 10), r20=_pct(s, 20),
                            mdd20=_mdd(s, 20), up10=_up_ratio(s, 10), vr=_vol_ratio(s),
                            amt=sum(x[2] for x in s[-5:]) / 5 / 1e8))
    for k in ("r5", "r10", "r20"):
        for i, r in enumerate(sorted(sectors, key=lambda z: -(z[k] if z[k] is not None else -999)), 1):
            r[k + "_rank"] = i

    # ---- 情绪：主题桶 ----
    days = trade_dates[-n_hot:]
    pools = fetch_limitup(days, root, refresh)
    themes = []
    for name, _kws, secs in THEMES:
        seq = []
        for _d, _n, reasons in pools:
            hit = sum(1 for txt in reasons if any(k in txt for k in _kws))
            seq.append(hit)
        themes.append(dict(name=name, seq=seq, days=sum(1 for x in seq if x > 0),
                           total=sum(seq), peak=max(seq) if seq else 0,
                           prev3=sum(seq[:3]) / 3, last3=sum(seq[-3:]) / 3,
                           last=seq[-1] if seq else 0, sectors=secs))

    sector_r20 = {r["name"]: (r["r20"] if r["r20"] is not None else -999) for r in sectors}
    sector_r5 = {r["name"]: (r["r5"] if r["r5"] is not None else -999) for r in sectors}
    for t in themes:
        t["kind"], t["why"] = classify_theme(t, sector_r20, sector_r5)

    order = {"persistent": 0, "emerging": 1, "scatter": 2, "fading": 3, "neutral": 4}
    themes.sort(key=lambda z: (order[z["kind"]], -z["days"], -z["total"]))

    bench_r20 = _pct(bench, 20)
    n_pos20 = sum(1 for r in sectors if (r["r20"] or 0) > 0)
    leaders = [t for t in themes if t["kind"] == "persistent"]
    if leaders:
        verdict, leader = "persistent", leaders[0]["name"]
        headline = (f"当前有 {len(leaders)} 条持续主线，最强是「{leader}」"
                    f"（涨停 {leaders[0]['days']}/{n_hot} 天出现、累计 {leaders[0]['total']} 家）")
    elif any(t["kind"] == "emerging" for t in themes):
        verdict, leader = "emerging", next(t["name"] for t in themes if t["kind"] == "emerging")
        headline = ("当前**没有**已确立的持续主线；只有刚起的方向，"f"最强新方向是「{leader}」，持续性待验证")
    else:
        verdict, leader = "none", None
        headline = "当前**没有**持续主线：既无价格与情绪双确认的板块，也无持续性题材"

    return dict(date=str(latest), n_hot=n_hot, trading_dates=[str(x) for x in trade_dates],
                sectors=sectors, themes=themes,
                stats=dict(n_sectors=len(sectors), n_pos20=n_pos20, bench_r20=bench_r20,
                           up_today=None),
                verdict=dict(kind=verdict, leader=leader, headline=headline))


# ================= 打印 =================
def dump(res: dict) -> None:
    print(f"═══ 主线体检 {res['date']}（窗口 {res['n_hot']} 个交易日）═══")
    st = res["stats"]
    print(f"  板块池 {st['n_sectors']} 个；20 日为正的只有 {st['n_pos20']} 个；"
          f"上证 20 日 {st['bench_r20']:+.2f}%")
    print(f"  判定：{res['verdict']['kind']} —— {res['verdict']['headline']}")
    print()
    print("【价格维度】20 日为正的板块：")
    pos = sorted([r for r in res["sectors"] if (r["r20"] or 0) > 0], key=lambda z: -z["r20"])
    for r in pos[:10]:
        print("   %-12s r5 %+6.1f  r10 %+6.1f  r20 %+6.1f  上涨 %2.0f%%  量能 %.2f  排名 %d/%d/%d" % (
            r["name"], r["r5"] or 0, r["r10"] or 0, r["r20"], r["up10"] or 0, r["vr"] or 0,
            r["r5_rank"], r["r10_rank"], r["r20_rank"]))
    print()
    print("【情绪维度】主题桶（出现天数 / 累计家数 / 前3→近3 / 判定）：")
    for t in res["themes"]:
        print("   %-14s %2d天 %3d家  %4.1f→%4.1f  %-11s %s" % (
            t["name"], t["days"], t["total"], t["prev3"], t["last3"], t["kind"], t["why"]))
        print("      逐日：%s" % " ".join(f"{x:2d}" for x in t["seq"]))


# ================= 自检（含负例） =================
def selftest() -> int:
    ok = 0
    base = dict(days=0, prev3=0.0, last3=0.0, total=0, peak=0, last=0, seq=[], sectors=[])

    def case(name, t, r20, r5, want):
        nonlocal ok
        got, why = classify_theme({**base, **t}, r20, r5)
        good = got == want
        print(f"  {'✅' if good else '❌'} {name}: 期望 {want}，实际 {got}" + ("" if good else f"（{why}）"))
        if good:
            ok += 1

    print("=" * 78)
    print("主线判定自检：构造样本，判定必须逐条正确（样本全部来自 2026-10-16 真实形态）")
    print("=" * 78)
    case("持续主线（AI 内容/传媒 形态）",
         dict(days=8, prev3=2.7, last3=6.3, total=62, sectors=["文化传媒", "影视院线"]),
         {"文化传媒": 6.7, "影视院线": 6.1}, {"文化传媒": 1.7, "影视院线": 1.7}, "persistent")
    case("家数腰斩 → 退潮（固态电池形态；衰减优先于散点）",
         dict(days=9, prev3=6.3, last3=0.7, total=43, sectors=["电池"]),
         {"电池": -3.0}, {"电池": -2.0}, "fading")
    case("🔴 20 日为正但近 5 日转负 → 不算持续（创新药/生物制品形态）",
         dict(days=10, prev3=3.3, last3=2.3, total=28, sectors=["生物制品"]),
         {"生物制品": 0.3}, {"生物制品": -9.0}, "fading")
    case("每天有涨停但板块 20 日为负 → 散点（半导体形态）",
         dict(days=10, prev3=4.7, last3=5.0, total=61, sectors=["半导体", "元件"]),
         {"半导体": -14.3, "元件": -6.7}, {"半导体": -9.7, "元件": -3.0}, "scatter")
    case("🔴 零星存在+最后一天爆发 → 刚起，不是散点（军工/航天形态）",
         dict(days=8, prev3=0.7, last3=5.3, total=21, sectors=["军工装备"]),
         {"军工装备": -6.1}, {"军工装备": 2.1}, "emerging")
    case("只出现 3 天 → 刚起（低空经济形态）",
         dict(days=3, prev3=0.3, last3=6.0, total=20, sectors=["军工装备"]),
         {"军工装备": -6.1}, {"军工装备": 2.1}, "emerging")
    case("样本太少 → 中性",
         dict(days=2, prev3=1.0, last3=0.5, total=4, sectors=["化学制品"]),
         {"化学制品": 1.0}, {"化学制品": 0.5}, "neutral")
    case("边界：家数未衰减 + 双窗口为正 → 持续",
         dict(days=6, prev3=4.0, last3=2.8, total=30, sectors=["消费电子"]),
         {"消费电子": 2.0}, {"消费电子": 1.0}, "persistent")
    case("边界：衰减 41% → 退潮",
         dict(days=7, prev3=5.0, last3=2.95, total=30, sectors=["消费电子"]),
         {"消费电子": 2.0}, {"消费电子": 1.0}, "fading")
    case("边界：家数只放大 1.33 倍（<1.5）→ 不算刚起，仍散点",
         dict(days=10, prev3=4.3, last3=5.7, total=49, sectors=["自动化设备"]),
         {"自动化设备": -3.0}, {"自动化设备": -1.0}, "scatter")

    n = 10
    print(f"\n  自检结果：{ok}/{n} 通过" + ("  ✅" if ok == n else "  ❌ 有失败"))
    return 0 if ok == n else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="能力 #14 主线探测")
    ap.add_argument("--date", help="目标交易日 YYYY-MM-DD（默认最近交易日）")
    ap.add_argument("--hot-days", type=int, default=N_HOT_DAYS, help="主题持续性窗口（默认 10）")
    ap.add_argument("--json", help="把结果落盘为 JSON（供渲染器 / Agent 核实政策用）")
    ap.add_argument("--workspace", help="工作区（决定本地数据目录；默认 THS_WORKSPACE 或当前目录）")
    ap.add_argument("--refresh", action="store_true",
                    help="强制重拉（忽略本地 idx_*/lu_* 缓存）；默认**缓存优先**，拉到的新数据会落盘")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    res = detect(a.date, a.hot_days, a.workspace, a.refresh)
    dump(res)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
        print(f"\n落盘 -> {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
