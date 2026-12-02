# -*- coding: utf-8 -*-
"""能力 #14 主线探测 —— 渲染器（把 `mainline_detect.py` 的结果注入 `gen_mainline.py` 产出 HTML）。

## 分工（与 #6 情绪同一模式）
- **自动算**：`mainline_detect.detect()` —— 价格 / 情绪 / 资金三维度与分类判定，**唯一实现**。
- **人工核实**：`--data` 传 JSON，含 `POLICY`（政策/事件）、`CONCLUSION`、`RISK`、`INSIGHT`。
  ⚠️ **政策必须联网核实**（WebSearch），**不得臆造**；缺字段时用中性自动文本兜底，
  并在页脚标注「叙述为自动生成」。

`--data` 的 JSON 结构：
    {
      "GEN": "…可选，覆盖默认生成说明…",
      "INSIGHT": "💡 一句话结论…",
      "POLICY": [["主题名", [["政策/事件标题", "与本主线的关联", "来源", "日期"], …]], …],
      "CONCLUSION": ["结论 1", "结论 2"],
      "RISK": ["风险 1", …]
    }

## 用法
    python render_mainline_report.py --date 2026-10-16 [--data narr.json] [--workspace W]
    python render_mainline_report.py --date 2026-10-16 --dry-run   # 只打印判定，不渲染
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mainline_detect as MD  # noqa: E402
import report_artifact  # noqa: E402

TPL = HERE / "gen_mainline.py"

KIND_LABEL = {"persistent": "存在持续主线", "emerging": "无持续主线 · 仅新方向",
              "fading": "无持续主线 · 前期主线在退潮", "scatter": "无持续主线 · 仅有散点",
              "none": "当前无主线"}


def _fmt(v, nd=1, sign=True):
    if v is None:
        return "—"
    return f"{v:+.{nd}f}" if sign else f"{v:.{nd}f}"


def build_cards(leaders: list, res: dict, narr: dict, smap: dict, mode: str = "persistent"):
    """从 persistent 主题生成 01 区块的主线卡片 + 需要高亮的板块名。

    「降级观察点」刻意用**近 3 日 vs 再前 3 日**（seq[-6:-3]），而不是窗口前段 vs 末段 ——
    前者能抓「最近在收缩」，后者只能反映整段的净变化（2026-10-16 实测：AI 内容/传媒 整段
    2.7→6.3 是放大，但最近 3 日已从 11.7 家降到 6.3 家，正是退潮初期）。
    """
    n_hot = res["n_hot"]
    bench = res["stats"]["bench_r20"]
    pol = {}
    for theme, items in (narr.get("POLICY") or []):
        if items:
            pol[theme] = items[0]

    cards, hl = [], []
    for t in leaders:
        seq = t["seq"]
        prior3 = sum(seq[-6:-3]) / 3 if len(seq) >= 6 else t["prev3"]
        recent3 = sum(seq[-3:]) / 3
        cand = [smap[x] for x in t["sectors"] if x in smap
                and (smap[x]["r20"] or 0) > 0 and (smap[x]["r5"] or 0) > 0]
        cand.sort(key=lambda r: -(r["r20"] or 0))
        rep = cand[0] if cand else None
        price_ok = bool(rep)
        if rep is None and mode != "persistent":
            # 候选卡：桶内没有「双窗口为正」的，就取 20 日最强的作**参考基准**并如实标注，
            # 否则卡片四个数字格会全是「—」，而正文又在讲这个板块（自相矛盾）。
            rep = max((smap[x] for x in t["sectors"] if x in smap),
                      key=lambda r: (r["r20"] if r["r20"] is not None else -999), default=None)
        if rep and price_ok:      # 只有「双窗口为正」才是主线，才在价格表打「主线」角标
            hl.append(rep["name"])

        if recent3 >= prior3 * 1.2:
            stage, trend = "持续 · 仍在放大", "家数未见明显衰减"
        elif recent3 <= prior3 * 0.75:
            stage, trend = "持续 · 近 3 日收缩", "家数在收缩，属于「持续过、正在退潮」，不是「刚起」"
        else:
            stage, trend = "持续 · 家数持平", "家数大致持平"

        # 候选卡（emerging）要标清「差什么」—— 否则读者会把「刚起」当作「主线」
        gap = ""
        if mode != "persistent":
            stage = "候选 · 待验证"
            if not price_ok and rep:
                r20, r5 = (rep["r20"] or 0), (rep["r5"] or 0)
                if r20 > 0 and r5 <= 0:
                    gap = (f"代表板块 <b>{rep['name']}</b> 20 日 <b>{r20:+.1f}%</b> 仍为正，"
                           f"但<b>近 5 日已转负 {r5:+.1f}%</b> → 价格正在转弱，不是「还没涨」")
                else:
                    gap = (f"代表板块里最强的是 <b>{rep['name']}</b>，20 日动量 "
                           f"<b>{r20:+.1f}%</b> → <b>价格未配合（情绪先行）</b>")
            elif t["days"] < MD.PERSIST_MIN_DAYS:
                gap = f"仅出现 <b>{t['days']} 天</b>，需再走 3~5 个交易日且家数不衰减"
            else:
                gap = "价格已配合，但天数或家数未达持续阈值"

        # ⚠️ narr 里的键可能带括注（如「消费/零售（白酒）」），主题名是「消费/零售」
        #    → 先精确匹配，再按前缀匹配（2026-10-17 实测：精确匹配漏掉了 消费/零售 的政策）
        p = pol.get(t["name"]) or next(
            (v for k, v in pol.items() if k.startswith(t["name"]) or t["name"].startswith(k)), None)
        cards.append(dict(
            name=t["name"], days=f"{t['days']} / {n_hot} 天", total=f"{t['total']} 家",
            rep=rep["name"] if rep else "—",
            r20=f"{rep['r20']:+.1f}%" if rep else "—",
            r5=f"{rep['r5']:+.1f}%" if rep else "—",
            vr=f"{rep['vr']:.2f}" if rep and rep["vr"] else "—",
            stage=stage,
            price_line=(
                (f"代表板块 <b>{rep['name']}</b> 20 日 <b>{rep['r20']:+.1f}%</b>、"
                 f"5 日 <b>{rep['r5']:+.1f}%</b> —— 双窗口同为正；同期上证 20 日 {bench:+.2f}%")
                if (rep and price_ok) else
                (f"参考基准 <b>{rep['name']}</b> 20 日 <b>{(rep['r20'] or 0):+.1f}%</b>、"
                 f"5 日 <b>{(rep['r5'] or 0):+.1f}%</b> —— <b>并非双窗口同为正</b>；"
                 f"同期上证 20 日 {bench:+.2f}%")
                if rep else "桶内无代表板块数据"),
            evid_line=(f"涨停原因 <b>{t['days']}/{n_hot} 天</b>持续出现，累计 <b>{t['total']} 家</b>；"
                       f"家数 {t['prev3']:.1f} → {t['last3']:.1f} 家/日（窗口前段 → 末段）"),
            policy=(p[0] if p else "（本窗口未核实到明确政策/事件，见 05 区块）"),
            policy_src=(f"{p[2]} · {p[3]}" if p else ""),
            gap=gap,
            watch=(f"近 3 日均 <b>{recent3:.1f} 家</b> vs 再前 3 日 <b>{prior3:.1f} 家</b>"
                   f"（{(recent3/prior3-1)*100:+.0f}%），窗口峰值 {t['peak']} 家 → {trend}"),
        ))
    return cards, hl


def _lint_narr(narr: dict) -> None:
    """叙述 JSON 里**不许出现 markdown 语法**（`**加粗**` / 反引号）—— 它会被原样写进 HTML。

    2026-10-20 实测：narr 里写了 `**首次以书面形式**`，卡片与 05 区块各渲染一次 →
    HTML 里 6 处 `**` 被 check_build 的 H3 抓出。虽然最终能拦住，但报的是「HTML 里有 `**`」，
    而真因在 narr JSON —— 所以在**渲染前**就报，并直接指到出问题的键。
    """
    bad = []

    def walk(v, path):
        if isinstance(v, str):
            if "**" in v or "`" in v:
                bad.append((path, v[:60]))
        elif isinstance(v, (list, tuple)):
            for i, x in enumerate(v):
                walk(x, f"{path}[{i}]")
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(x, f"{path}.{k}")

    walk(narr, "narr")
    if bad:
        lines = "\n".join(f"    {p_} :: {t_}" for p_, t_ in bad[:8])
        raise SystemExit(
            "❌ 叙述 JSON 里出现了 markdown 语法（** / 反引号）—— 它会被原样写进 HTML，页面会显示符号：\n"
            f"{lines}\n"
            "   → 一律改成 HTML：加粗用 <b>…</b>，代码用纯文本。")


def build_data_block(res: dict, narr: dict) -> str:
    """把 detect 的结果 + 人工叙述拼成**Python 字面量**的数据区源码。"""
    st = res["stats"]
    vd = res["verdict"]
    py = lambda v: json.dumps(v, ensure_ascii=False)   # noqa: E731

    # ---- KPI ----
    lead = vd.get("leader")
    leaders = [t for t in res["themes"] if t["kind"] == "persistent"]
    kpis = []
    if leaders:
        top = leaders[0]
        kpis.append((f"持续主线 {len(leaders)} 条", "判定结果", "gd"))
        kpis.append((top["name"], "最强主线", "gd"))
        kpis.append((f"{top['days']} / {res['n_hot']} 天", "涨停原因出现天数", "brand"))
    else:
        kpis.append((KIND_LABEL.get(vd["kind"], vd["kind"]), "判定结果", "dn"))
        nxt = next((t for t in res["themes"] if t["kind"] == "emerging"), None)
        kpis.append((nxt["name"] if nxt else "无", "最新方向（待验证）", "brand"))
        kpis.append((f"{nxt['days']} 天" if nxt else "—", "该方向出现天数", "brand"))
    kpis.append((f"{st['n_pos20']} / {st['n_sectors']}", "20 日动量为正的板块", "dn"))

    # ---- 01 判定依据 ----
    pers = [t for t in res["themes"] if t["kind"] == "persistent"]
    rise = sorted([r for r in res["sectors"] if (r["r20"] or 0) > 0 and (r["r5"] or 0) > 0],
                  key=lambda z: -z["r20"])
    rules = [
        ("A 价格", "板块指数 r5 / r10 / r20 + 三窗口排名 + 近 10 日上涨天数 + 20 日最大回撤",
         "r20 > 0 且 r5 > 0（双窗口一致）；排进前 20；上涨天数 ≥ 60%",
         f"20 日为正 {st['n_pos20']} 个；其中 <b>5 日也为正</b> 的 {len(rise)} 个"
         + (f"（{'、'.join(r['name'] for r in rise[:4])}）" if rise else "")),
        ("B 情绪", "涨停原因归并到主题桶后的「出现天数 / 累计家数 / 前3日均→近3日均」",
         "出现 ≥ 6 天 + 家数衰减 < 40% + 代表板块价格双窗口为正",
         (f"<b>{len(pers)} 个主题</b>达标"
          + (f"（{'、'.join(t['name'] for t in pers)}）" if pers else ""))),
        ("C 资金", "量能比 = 近 5 日均成交额 ÷ 近 20 日均成交额",
         "> 1.1 = 资金在加",
         "见 02 表「量能比」列"),
    ]

    # ---- 01 主线卡片（必须先算：03 价格表要强制并入它们的代表板块）----
    smap = {r["name"]: r for r in res["sectors"]}
    cards, sec_hl = build_cards(leaders, res, narr, smap)
    cand_cards = []
    if not cards:
        # 没有确认主线 → 突出「最接近的候选」。**按近 3 日均家数选**，不能用累计天数/家数：
        # 累计口径会把「早已熄火、只是前期爆发过一次」的方向排前面
        # （2026-10-21 实测：低空经济 5 天 28 家 > 数据要素 4 天 12 家，但当日家数是 1 比 8 ——
        #   低空已死、数据要素正在起；按累计选就会把今日最强的方向挤出候选卡）。
        emerg = sorted([t for t in res["themes"] if t["kind"] == "emerging"],
                       key=lambda z: (-z["last3"], -z["last"]))[:2]
        cand_cards, sec_hl = build_cards(emerg, res, narr, smap, mode="emerging")
    # 03 表的特殊标记：**主线在前、候选在后**（按卡片顺序），并带上归属主题名 ——
    # 卡片写的是主题桶名（机器人 / 军工-航天），表里是代表板块（电机 / 军工装备），
    # 不带归属读者对不上（2026-10-20 用户直接指出）。
    sec_tag = {}
    for c in cards:
        if c.get("rep") and c["rep"] != "—":
            sec_tag[c["rep"]] = {"kind": "main", "theme": c["name"]}
    for c in cand_cards:
        rp = c.get("rep")
        if rp and rp != "—" and rp not in sec_tag:
            sec_tag[rp] = {"kind": "cand", "theme": c["name"]}

    # ---- 02 价格维度 ----
    # 03 表：**带角标的行置顶**（用户要求「第一节里的方向放到第三节最前面」），
    # 其余按 r20 降序补足 15 个。不置顶时这些板块（r20 往往为负）会被挤到表尾甚至进不来。
    ranked = sorted(res["sectors"], key=lambda z: -(z["r20"] if z["r20"] is not None else -999))
    special = [smap[n] for n in sec_tag if n in smap]
    normal = [r for r in ranked if r["name"] not in sec_tag][:15]
    show = special + normal
    sec_rows = []
    for r in show:
        up = r["up10"]
        sec_rows.append((
            r["name"], _fmt(r["r5"]), _fmt(r["r10"]), f"<b>{_fmt(r['r20'])}</b>",
            f"{up:.0f}%" if up is not None else "—",
            f"{r['vr']:.2f}" if r["vr"] else "—",
            _fmt(r["mdd20"]),
            f"{r['r5_rank']}/{r['r10_rank']}/{r['r20_rank']}"))
    weak = sorted([r for r in res["sectors"] if (r["r20"] or 0) < -8],
                  key=lambda z: (z["r20"] or 0))
    sec_note = (f"共 {st['n_sectors']} 个板块，<b>20 日为正仅 {st['n_pos20']} 个</b>；"
                f"同期上证 20 日 <b>{_fmt(st['bench_r20'], 2)}%</b>。"
                f"<b>带角标的行已置顶</b>（主线在前、候选在后），其余按 r20 降序取前 15 个。"
                f"角标后的主题名 = 该板块所属的主线/候选主题（与 01 卡片对应）。")
    weak_note = (f"<b>深弱名单（r20 &lt; -8%）：{len(weak)} 个</b> —— "
                 + "、".join(f"{r['name']} {_fmt(r['r20'], 0)}%" for r in weak[:8])
                 + ("…" if len(weak) > 8 else ""))

    # ---- 03 情绪维度 ----
    theme_rows = []
    for t in res["themes"]:
        seq = " ".join(f"{x:2d}" for x in t["seq"])
        theme_rows.append((t["name"], f"{t['days']} / {res['n_hot']}", f"{t['total']}",
                           f"{t['prev3']:.1f}", f"{t['last3']:.1f}", seq, t["kind"], t["why"]))
    window_note = (f"窗口：{res['trading_dates'][-res['n_hot']]} ~ {res['date']}"
                   f"（{res['n_hot']} 个交易日）；逐日家数按时间从左到右。"
                   f"判定标签：持续主线 / 刚起·待验证 / 退潮 / 伪持续·散点 / 中性。")

    # ---- 04 政策 ----
    policy = narr.get("POLICY")
    if not policy:
        policy = [[lead or "（无主线）", [["待核实", "本窗口内的政策/事件需联网核实后填入，本次未提供", "—", "—"]]]]

    # ---- 叙述兜底 ----
    insight = narr.get("INSIGHT")
    if not insight:
        if leaders:
            t = leaders[0]
            insight = (f"💡 当前有 <b>{len(leaders)} 条</b>持续主线，最强是 <b>{t['name']}</b>"
                       f"（涨停原因 {t['days']}/{res['n_hot']} 天出现、累计 {t['total']} 家），"
                       f"代表板块 {'、'.join(t['sectors'][:2])}。")
        else:
            insight = ("💡 <b>当前没有</b>价格与情绪双确认的持续主线 —— "
                       + "；".join(f"{t['name']}：{t['why']}" for t in res["themes"][:2]
                                  if t["kind"] != "neutral") or "各主题均未达标。")

    conclusion = narr.get("CONCLUSION") or [
        f"判定：<b>{KIND_LABEL.get(vd['kind'], vd['kind'])}</b> —— {vd['headline']}",
        (f"20 日为正的板块仅 <b>{st['n_pos20']}/{st['n_sectors']}</b> 个、上证 20 日 "
         f"<b>{_fmt(st['bench_r20'], 2)}%</b> → 当前环境本身不利，"
         f"「有主线」的门槛应比常态更高"),
        "判定阈值写死在 <b>mainline_detect.py</b> 的模块常量里；"
        "调参只改那一个文件，本报告不参与判定",
    ]
    risk = narr.get("RISK") or [
        "<b>主题桶按涨停原因文本包含匹配归并，一票可入多桶</b> —— 有主观成分，"
        "只用于看跨日持续性，不能替代板块指数的动量口径",
        "<b>「持续」不等于「还能涨」</b>：AI 内容/传媒 已持续 8 天但当日板块转跌，"
        "属于退潮初期的持续，逻辑与「主线刚起」完全不同",
        "涨停家数受交易日情绪影响（如封板率骤降、炸板激增），单日噪声会污染 3 日均值；"
        "判定窗口取 10 个交易日是为平滑它，但仍不抗极端行情",
        "本报告是<b>分类结论</b>，不含个股买卖建议，也不预测主线能持续多久",
    ]

    note = narr.get("NOTE") or (
        f"数据来源：hithink-finance CLI（<b>index history</b> 同花顺二级行业指数 881xxx.TI 共 "
        f"{st['n_sectors']} 个 + 上证 000001.SH 基准，取 {res['trading_dates'][0]} ~ {res['date']} 日线；"
        f"<b>special limit-up-pool</b> 近 {res['n_hot']} 个交易日涨停池，逐日）"
        "与本地前复权库无关 —— 本能力只用指数行情与涨停池，不读个股日K。"
        "<b>动量口径</b>：rN = 最近 N 个交易日的指数收盘涨幅；"
        "最大回撤 = 区间内自高点的最大跌幅；上涨天数占比 = 近 10 个交易日收阳天数 ÷ 10；"
        "量能比 = 近 5 日均成交额 ÷ 近 20 日均成交额。"
        "<b>主题归并口径</b>：按涨停原因文本的关键词包含匹配，一票可入多桶，"
        "关键词表见 <b>mainline_detect.py</b> 的 <b>THEMES</b>。"
        "<b>判定阈值</b>：持续 ≥6 天、衰减 <40%、加速 ≥1.5 倍等，全部在 <b>mainline_detect.py</b> 模块常量里。"
        "<b>政策与原因</b>：由 Agent 联网核实（WebSearch 公开披露）后填入并标注来源与日期；"
        "未核实的字段会明确写「待核实」，本能力<b>不臆造政策</b>。"
        "<b>报告性质</b>：框架性分类结论（模型输出），<b>不含个股买卖建议、不预测主线持续时间</b>。")

    # 先把要写进数据区的结构算成变量，再拼源码（f-string 的 {} 里不能跨字面量断行）
    verdict_obj = {"kind": vd["kind"], "label": KIND_LABEL.get(vd["kind"], vd["kind"]),
                   "leader": lead, "headline": vd["headline"]}
    sec_head = ["板块", "r5", "r10", "r20", "近10日上涨", "量能比", "20日回撤", "r5/r10/r20 排名"]
    theme_head = ["主题", "出现天数", "累计家数", "前3日均", "近3日均", "逐日（旧→新）", "判定", "理由"]

    lines = [
        'BASE = os.environ.get("THS_WORKSPACE", os.getcwd())',
        f'DATE = {py(res["date"])}',
        f'GEN = {py(narr.get("GEN") or "主线探测 · 三维度（价格 × 情绪 × 资金）· 框架型结论")}',
        f'CFG = {py({"name": "主线探测", "code": "能力 #14 · 持续主线判定"})}',
        f'VERDICT = {py(verdict_obj)}',
        f'KPIS = {py([list(x) for x in kpis])}',
        f'INSIGHT = {py(insight)}',
        f'MAINLINE_CARDS = {py(cards)}',
        f'CAND_CARDS = {py(cand_cards)}',
        f'SEC_TAG = {py(sec_tag)}',
        f'RULE_HEAD = {py(["维度", "看什么", "判定阈值", "本次结果"])}',
        f'RULES = {py([list(x) for x in rules])}',
        f'SEC_HEAD = {py(sec_head)}',
        'SEC_ROWS = [',
    ]
    lines += [f"    {py(list(r))}," for r in sec_rows]
    lines += ["]",
              f"SEC_NOTE = {py(sec_note)}",
              f"WEAK_NOTE = {py(weak_note)}",
              f"THEME_HEAD = {py(theme_head)}",
              "THEME_ROWS = ["]
    lines += [f"    {py(list(r))}," for r in theme_rows]
    lines += ["]",
              f"WINDOW_NOTE = {py(window_note)}",
              f"POLICY = {py([[t, [list(i) for i in items]] for t, items in policy])}",
              f"CONCLUSION = {py(conclusion)}",
              f"RISK = {py(risk)}",
              f"NOTE = {py(note)}",
              ""]
    return "\n".join(lines)


def render(date: str | None, workspace: Path, narr: dict, out_dir: Path | None = None) -> Path:
    t0 = time.time()
    print("  1) 跑主线探测（价格 / 情绪 / 资金；**本地缓存优先**，新拉的数据会落盘）…")
    res = MD.detect(date, workspace=str(workspace))
    print(f"     判定：{res['verdict']['kind']} —— {res['verdict']['headline']}")
    print(f"     20 日为正 {res['stats']['n_pos20']}/{res['stats']['n_sectors']}，"
          f"上证 20 日 {res['stats']['bench_r20']:+.2f}%")

    _lint_narr(narr)
    data = build_data_block(res, narr)
    src = TPL.read_text(encoding="utf-8")
    m = (src.find("# ================= 数据 ================="),
         src.find("# ================= 渲染 ================="))
    if min(m) < 0:
        raise SystemExit(f"模板数据区标记未找到：{TPL}")
    new_src = src[:m[0]] + "# ================= 数据 =================\n" + data + "\n" + src[m[1]:]

    out_root = workspace / ".workbuddy" / "output"
    D = out_root / f"mainline_{res['date'].replace('-', '')[4:]}"
    D.mkdir(parents=True, exist_ok=True)
    out_py = D / f"gen_mainline_{res['date'].replace('-', '')[4:]}.py"
    out_py.write_text(new_src, encoding="utf-8", newline="\n")
    print(f"  2) 数据版脚本 -> {out_py.name}")

    # 自检（未绑定名 / 手抄数字 / 裸引号…）
    ck = HERE / "check_build.py"
    r = subprocess.run([sys.executable, str(ck), "--script", str(out_py), "--template", str(TPL)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    bad = [l for l in (r.stdout or "").splitlines() if "❌ [" in l]
    if bad:
        print("\n".join("    " + x.strip()[:150] for x in bad[:6]))
        raise SystemExit("自检未通过（见上），已中止渲染")
    print("  3) 自检：✅ 通过")

    env = dict(os.environ, THS_WORKSPACE=str(out_dir or workspace))
    t1 = time.time()
    r2 = subprocess.run([sys.executable, str(out_py)], capture_output=True, text=True,
                        encoding="utf-8", errors="replace", env=env, cwd=str(out_dir or workspace))
    print("  " + (r2.stdout or "").strip().replace("\n", "\n  "))
    if r2.returncode != 0:
        print((r2.stderr or "")[-2000:])
        raise SystemExit(1)
    print(f"  4) 渲染完成（{time.time()-t1:.1f}s）")

    report_artifact.expect(out_dir or workspace,
                           f"主线探测_{res['date'].replace('-', '')}.html",
                           glob_hint="主线探测_*.html", what="主线探测报告", not_before=t0)
    return out_dir or workspace


def main() -> int:
    ap = argparse.ArgumentParser(description="能力 #14 主线探测 —— 渲染器")
    ap.add_argument("--date", help="目标交易日（默认最近交易日）")
    ap.add_argument("--workspace", help="工作区（默认 THS_WORKSPACE 或当前目录）")
    ap.add_argument("--out", help="HTML 输出目录（默认工作区根）")
    ap.add_argument("--data", help="叙述 JSON（POLICY / CONCLUSION / RISK / INSIGHT）")
    ap.add_argument("--dry-run", action="store_true", help="只打印判定，不渲染")
    a = ap.parse_args()
    W = Path(a.workspace or os.environ.get("THS_WORKSPACE") or os.getcwd())
    narr = json.loads(Path(a.data).read_text(encoding="utf-8")) if a.data else {}

    if a.dry_run:
        MD.dump(MD.detect(a.date))
        return 0

    print(f"═══ 主线探测 {a.date or '最新交易日'}（工作区 {W}）═══")
    render(a.date, W, narr, Path(a.out) if a.out else None)
    print("✅ 完成")
    return 0


if __name__ == "__main__":
    sys.exit(main())
