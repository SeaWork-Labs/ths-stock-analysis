# -*- coding: utf-8 -*-
"""能力 #14 主线探测 —— HTML 模板（全参数化）。

【定位】回答「**最近有没有主线，不是只持续一两天的**」这一个问题。
不产出新的排名表，而是给**分类结论**：persistent（持续主线）/ emerging（刚起、待验证）/
fading（退潮）/ scatter（伪持续·散点）/ none（无主线），并附**每条的判据与数据**。

【为什么主线要单独「站出来」】**（2026-10-17 用户要求「把分析出的主线在 html 里突出显示」）**
02/03 两张表把 12 个主题平铺，读者得自己找哪条是主线。所以 01 区块改用**卡片**把 persistent 主线
逐条摊开（结论 / 代表板块 / 价格×情绪 / 政策 / 降级观察点），再在价格表与情绪表里用
**金色高亮**把对应行标出来 —— 一眼就能定位「主线是谁、凭什么」。

【数据从哪来】
- 算法与判定：`mainline_detect.py`（**唯一实现**，本模板只负责呈现）
- 政策/事件：由 Agent 用 WebSearch 核实后经 `--data` 传入（**禁止臆造**；缺字段时如实标注"待核实"）

【结构】hero（判定 + 4 KPI）→ insight（一句话）
→ 01 当前主线（**卡片，突出显示**）
→ 02 判定依据 → 03 价格维度（主线代表板块高亮）→ 04 情绪维度（持续主线行高亮）
→ 05 政策与原因 → 06 结论与风险 → 页脚口径

红线：不出现个股买卖建议、不承诺收益、不虚构数据；实测必须给样本区间与口径。
"""
import os

# ================= 数据 =================
BASE = os.environ.get("THS_WORKSPACE", os.getcwd())
# ⚠️ 示例日期故意用一个**明显早于当前**的日子（与其他模板一致）：
#    若写成与"要生成的目标日"相同，check_build 的 S5 会报「DATE 与模板默认值相同」的误报
#    （S5 的用途是抓「忘了替换日期」，模板默认值等于目标日时无法区分）。
#    下面示例数据取自 2026-10-16 的真实结果，但 DATE 故意写 2026-01-05。
DATE = "2026-01-05"
GEN = "主线探测 · 三维度（价格 × 情绪 × 资金）· 框架型结论"

CFG = {"name": "主线探测", "code": "能力 #14 · 持续主线判定"}

# 结论（kind ∈ persistent / emerging / fading / scatter / none）
VERDICT = {
    "kind": "persistent",
    "label": "存在持续主线",
    "leader": "AI 内容/传媒",
    "headline": "当前有 1 条持续主线，最强是「AI 内容/传媒」",
    "detail": "",
}

# 顶部 KPI（值, 标签, 颜色类 gd/brand/up/dn）
KPIS = [
    ("持续主线 1 条", "判定结果", "gd"),
    ("AI 内容/传媒", "最强主线", "gd"),
    ("8 / 10 天", "涨停原因出现天数", "brand"),
    ("5 / 90", "20 日动量为正的板块", "dn"),
]

# 一句话结论
INSIGHT = "💡 示例：AI 内容/传媒 已持续 8 个交易日，但正处于退潮初期。"

# 01 当前主线卡片（**本区块就是「突出显示」**）
# 每条 dict：name / days / total / rep / r20 / r5 / vr / stage / price_line / evid_line /
#            policy / policy_src / watch
MAINLINE_CARDS = [
    dict(
        name="AI 内容/传媒", days="8 / 10 天", total="62 家", rep="文化传媒",
        r20="+6.7%", r5="+1.7%", vr="1.49", stage="持续 · 退潮初期",
        price_line="代表板块 <b>文化传媒</b> 20 日 <b>+6.7%</b>（全池第 1）、5 日 <b>+1.7%</b> —— "
                   "双窗口同为正；同期上证 20 日 −5.54%",
        evid_line="涨停原因 <b>8/10 天</b>持续出现，累计 <b>62 家</b>（全部主题最多）；"
                  "家数 2.7 → 6.3 家/日，未衰减",
        policy="字节跳动海外短剧应用 PineDrama 累计下载破 1 亿、日活约 700 万（格隆汇 2026-10-12）",
        policy_src="政策/事件来源见 05 区块",
        watch="⚠️ 家数已从峰值 14 家回落到 6 家，且 10-16 文化传媒 −1.45%、影视院线 −2.22% "
              "→ <b>属于「持续过、正在退潮」，不是「刚起」</b>",
    ),
]

# 01b 候选主线卡片（**没有 persistent 时**用来突出「最接近主线的方向」，视觉上与确认卡区分）
# 结构同 MAINLINE_CARDS，额外含 `gap`（距「持续主线」还差什么）
CAND_CARDS = []

# 02 判定依据（维度, 指标, 阈值, 本次结果）
RULE_HEAD = ("维度", "看什么", "判定阈值", "本次结果")
RULES = [
    ("A 价格", "板块指数 r5 / r10 / r20 + 三窗口排名 + 近 10 日上涨天数 + 20 日最大回撤",
     "r20 > 0 且 r5 > 0（双窗口一致）；排进前 20；上涨天数 ≥ 60%", "待填"),
    ("B 情绪", "涨停原因归并到主题桶后的「出现天数 / 累计家数 / 前3日均→近3日均」",
     "出现 ≥ 6 天 + 家数衰减 < 40% + 代表板块价格双窗口为正", "待填"),
    ("C 资金", "量能比 = 近 5 日均成交额 ÷ 近 20 日均成交额", "> 1.1 = 资金在加", "待填"),
]

# 03 价格维度（板块, r5, r10, r20, 上涨天数, 量能比, 20日回撤, 三窗口排名）
SEC_HEAD = ("板块", "r5", "r10", "r20", "近10日上涨", "量能比", "20日回撤", "r5/r10/r20 排名")
SEC_ROWS = [("—", "—", "—", "—", "—", "—", "—", "—")]
# 需要特殊标记的板块：{板块名: {"kind": "main"|"cand", "theme": 主题桶名}}
# ⚠️ 必须带 theme：卡片上写的是**主题桶名**（如「机器人」），03 表里是**代表板块**（如「电机」），
#    名字完全不同 → 不带归属读者根本对不上（2026-10-20 用户直接指出）。
SEC_TAG = {}

# 03 分布说明（一句）
SEC_NOTE = ""
# 03 深弱名单（一行文本）
WEAK_NOTE = ""

# 04 情绪维度（主题, 出现天数, 累计家数, 前3日均, 近3日均, 逐日序列, 判定, 理由）
THEME_HEAD = ("主题", "出现天数", "累计家数", "前3日均", "近3日均", "逐日（旧→新）", "判定", "理由")
THEME_ROWS = [("—", "—", "—", "—", "—", "—", "neutral", "—")]
WINDOW_NOTE = ""

# 05 政策与原因：[ (主题, [(标题, 与本主线的关联, 来源, 日期), ...]), ... ]
POLICY = [
    ("AI 内容/传媒", [
        ("待核实：本主题在窗口内的政策/事件", "由 Agent 联网核实后填入，不得臆造", "—", "—"),
    ]),
]

# 06 结论与风险
CONCLUSION = ["待填：结论第 1 条"]
RISK = ["待填：风险与边界"]

# 页脚
NOTE = "待填：数据来源与口径"

# ================= 渲染 =================
CLS = {"persistent": "gd", "emerging": "brand", "fading": "dn", "scatter": "warn", "neutral": "mute"}
LABEL = {"persistent": "持续主线", "emerging": "刚起·待验证", "fading": "退潮",
         "scatter": "伪持续·散点", "neutral": "中性"}

TPL = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>主线探测___DATE__</title>
<style>
  :root {
    --brand:#1f3a93; --brand-2:#2f56c9; --brand-soft:#eef1fa;
    --gold:#c9a227; --gold-soft:#faf5e3;
    --red:#e5484d; --green:#2fa36b; --ink:#18202f; --ink-2:#5b6470; --ink-3:#9aa1ad;
    --bg:#f4f5f7; --surface:#ffffff; --border:#e8eaee; --radius:14px;
    --shadow-sm:0 1px 3px rgba(24,32,47,.06); --shadow-md:0 6px 20px rgba(24,32,47,.08);
  }
  * { margin:0; padding:0; box-sizing:border-box; }
  body { background:var(--bg); color:var(--ink); font-family:-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; font-size:14px; line-height:1.6; }
  .wrap { max-width:1200px; margin:0 auto; padding:24px 24px 60px; }
  .num { font-variant-numeric:tabular-nums; font-feature-settings:"tnum"; }
  .pill { display:inline-block; font-size:11px; font-weight:700; padding:3px 10px; border-radius:20px; }
  .pill.brand { background:var(--brand-soft); color:var(--brand); border:1px solid #d5def5; }
  .pill.gold { background:var(--gold-soft); color:#8a6d12; border:1px solid #eddcab; }
  .hero { background:linear-gradient(150deg,#ffffff 30%,#fbfcfe 100%); border:1px solid var(--border); border-radius:18px; box-shadow:var(--shadow-md); padding:24px 28px; display:flex; justify-content:space-between; align-items:flex-end; flex-wrap:wrap; gap:16px; position:relative; overflow:hidden; }
  .hero::before { content:""; position:absolute; right:-70px; top:-70px; width:240px; height:240px; border-radius:50%; background:radial-gradient(circle,rgba(201,162,39,.12),transparent 65%); }
  .hero .big { position:relative; z-index:1; min-width:0; flex:1 1 320px; }
  .hero .title { font-size:24px; font-weight:800; letter-spacing:-.5px; }
  .hero .tcode { font-size:14px; color:var(--ink-3); font-weight:600; letter-spacing:.5px; margin-left:8px; vertical-align:3px; }
  .hero .sub { margin-top:8px; font-size:12.5px; color:var(--ink-3); }
  .hero .sub .pill { margin-right:6px; }
  .hero .kpis { display:flex; gap:22px; position:relative; z-index:1; flex-wrap:wrap; flex:0 1 auto; }
  .hero .kpi { text-align:right; }
  .hero .kpi .v { font-size:16px; font-weight:800; }
  .hero .kpi .v.gd { color:var(--gold); } .hero .kpi .v.brand { color:var(--brand); }
  .hero .kpi .v.up { color:var(--red); } .hero .kpi .v.dn { color:var(--green); }
  .hero .kpi .k { font-size:11.5px; color:var(--ink-3); margin-top:2px; }
  .sec { display:flex; align-items:center; justify-content:space-between; margin:30px 2px 12px; }
  .sec h2 { font-size:15px; font-weight:700; letter-spacing:.2px; display:flex; align-items:center; gap:9px; }
  .sec h2 .no { font-size:11px; font-weight:800; color:#fff; background:linear-gradient(180deg,var(--gold),#a8871d); border-radius:5px; padding:2px 6px; letter-spacing:0; }
  .sec h2::after { content:""; width:4px; height:16px; border-radius:2px; background:linear-gradient(180deg,var(--gold),var(--brand)); }
  .sec .hint { font-size:12px; color:var(--ink-3); font-weight:400; }
  .card { background:var(--surface); border:1px solid var(--border); border-radius:var(--radius); padding:16px 18px; box-shadow:var(--shadow-sm); }
  .sub-h { font-size:12px; font-weight:700; color:var(--brand); margin:16px 0 8px; display:flex; align-items:center; gap:7px; }
  .sub-h::before { content:""; width:3px; height:12px; border-radius:2px; background:var(--brand-2); }

  /* ===== 01 主线卡片（突出显示） ===== */
  .lnc { background:linear-gradient(135deg,#fffdf6,#fdf6e3); border:1px solid #eddcab; border-left:5px solid var(--gold); border-radius:14px; padding:16px 18px 14px; margin-bottom:12px; box-shadow:0 4px 16px rgba(201,162,39,.10); }
  .lnc .hd { display:flex; justify-content:space-between; align-items:baseline; gap:12px; flex-wrap:wrap; }
  .lnc .nm { font-size:19px; font-weight:800; letter-spacing:-.4px; color:#6b540f; }
  .lnc .nm .idx { display:inline-block; font-size:11px; font-weight:800; color:#fff; background:linear-gradient(180deg,var(--gold),#a8871d); border-radius:5px; padding:2px 6px; margin-right:8px; vertical-align:3px; }
  .lnc .st { font-size:11px; font-weight:800; color:#8a6d12; background:#fff8e6; border:1px solid #eddcab; border-radius:20px; padding:3px 10px; }
  .lnc .row { display:flex; gap:10px; margin-top:7px; font-size:12.5px; line-height:1.7; }
  .lnc .row .k { flex-shrink:0; width:74px; color:#a08a4a; font-size:11.5px; font-weight:700; padding-top:2px; }
  .lnc .row .v { flex:1; color:#5f5432; min-width:0; }
  .lnc .row .v b { color:#3d3413; }
  .lnc .warn-row .v { color:#8a3b1e; }
  .lnc .warn-row .k { color:#c2703f; }
  .lnc .stats { display:flex; gap:18px; flex-wrap:wrap; margin-top:10px; padding-top:10px; border-top:1px dashed #eddcab; }
  .lnc .stats .s .vv { font-size:15px; font-weight:800; color:#6b540f; }
  .lnc .stats .s .kk { font-size:10.5px; color:#a08a4a; margin-top:1px; }
  /* 候选卡（emerging）：虚线蓝框，与金色确认卡区分 */
  .cand { background:linear-gradient(135deg,#fbfcff,#f3f7ff); border:1px dashed #b9c6e8; border-left:5px solid var(--brand-2); border-radius:14px; padding:16px 18px 14px; margin-bottom:12px; box-shadow:0 2px 10px rgba(47,86,201,.07); }
  .cand .nm { color:#1f3a93; }
  .cand .nm .idx { background:linear-gradient(180deg,var(--brand-2),#23418f); }
  .cand .st { color:#1f3a93; background:#eef2ff; border-color:#cfd9f5; }
  .cand .row .k { color:#7b8bb5; }
  .cand .row .v { color:#3f4d6b; }
  .cand .row .v b { color:#1b2a4d; }
  .cand .stats { border-top-color:#cfd9f5; }
  .cand .stats .s .vv { color:#1f3a93; }
  .cand .stats .s .kk { color:#7b8bb5; }
  .cand .gap { margin-top:9px; padding:8px 11px; background:#eaf0ff; border:1px solid #cfd9f5; border-radius:8px; font-size:12px; color:#2a3d70; font-weight:600; line-height:1.7; }
  .lnc-empty { background:var(--surface); border:1px dashed #d9dde5; border-radius:14px; padding:18px; font-size:13px; color:var(--ink-2); }

  table { width:100%; border-collapse:collapse; font-size:13px; }
  th { text-align:left; font-size:11.5px; color:var(--ink-3); font-weight:600; padding:6px 8px; border-bottom:2px solid var(--border); white-space:nowrap; }
  td { padding:7px 8px; border-bottom:1px dashed #f0f1f4; vertical-align:top; }
  tbody tr:nth-child(even) { background:#fafbfc; }
  tbody tr:hover { background:var(--brand-soft); }
  tr.hlrow td { background:#fffdf3 !important; }
  tr.hlrow td:first-child { box-shadow:inset 3px 0 0 var(--gold); }
  tr.hlrow-cand td { background:#f6f9ff !important; }
  tr.hlrow-cand td:first-child { box-shadow:inset 3px 0 0 var(--brand-2); }
  .tag-cand { display:inline-block; font-size:10px; font-weight:800; color:#1f3a93; background:#eef2ff; border:1px solid #cfd9f5; border-radius:4px; padding:1px 5px; margin-left:6px; vertical-align:2px; }
  .tag-owner { font-size:10.5px; color:var(--ink-3); margin-left:5px; }
  .tag-ln { display:inline-block; font-size:10px; font-weight:800; color:#8a6d12; background:#fdf3d6; border:1px solid #eddcab; border-radius:4px; padding:1px 5px; margin-left:6px; vertical-align:2px; }
  .insight { margin-top:12px; padding:10px 14px; border-radius:10px; background:linear-gradient(120deg,#fdf9ec,#faf3d8); border:1px solid #eddcab; font-size:12.5px; font-weight:600; color:#8a6d12; line-height:1.7; }
  .srcnote { margin-top:8px; font-size:11px; color:var(--ink-3); line-height:1.7; }
  .sum-row { display:flex; align-items:baseline; gap:8px; padding:9px 0; border-bottom:1px dashed #f0f1f4; font-size:13px; flex-wrap:wrap; }
  .sum-row:last-child { border-bottom:none; }
  .sum-tag { flex-shrink:0; font-size:11px; font-weight:800; color:#fff; background:linear-gradient(180deg,var(--gold),#a8871d); border-radius:5px; padding:2px 9px; }
  .sum-tag2 { flex-shrink:0; font-size:11px; font-weight:800; color:var(--brand); background:var(--brand-soft); border:1px solid #d5def5; border-radius:5px; padding:2px 9px; }
  .vn { display:inline-block; font-size:11px; font-weight:700; padding:2px 8px; border-radius:5px; white-space:nowrap; }
  .vn.gd { background:var(--gold-soft); color:#8a6d12; border:1px solid #eddcab; }
  .vn.brand { background:var(--brand-soft); color:var(--brand); border:1px solid #d5def5; }
  .vn.dn { background:#eaf6f0; color:#1d7a4f; border:1px solid #c6e6d6; }
  .vn.warn { background:#fdeeee; color:#b3353a; border:1px solid #f3cfd0; }
  .vn.mute { background:#f4f5f7; color:var(--ink-3); border:1px solid var(--border); }
  .pol { border-left:3px solid var(--gold); padding-left:12px; margin:10px 0; }
  .pol .t { font-weight:700; font-size:13px; }
  .pol .w { font-size:12.5px; color:var(--ink-2); margin-top:3px; }
  .pol .s { font-size:11px; color:var(--ink-3); margin-top:3px; }
  .note { font-size:11px; color:var(--ink-3); margin-top:16px; line-height:1.8; border-top:1px dashed var(--border); padding-top:12px; }
  .scroll { overflow-x:auto; }
  .scroll table { min-width:760px; }
  .wtable table { min-width:1040px; }
  @media print { body{background:#fff} .card{box-shadow:none} .lnc{box-shadow:none} }
  @media (max-width:760px) { .hero{flex-direction:column;align-items:flex-start} .hero .kpis{width:100%;justify-content:space-between} .lnc .row{flex-direction:column;gap:2px} .lnc .row .k{width:auto} }
</style></head><body><div class="wrap">

<div class="hero">
  <div class="big">
    <div class="title">__NAME__<span class="tcode">__CODE__</span></div>
    <div class="sub"><span class="pill gold">能力 #14</span><span class="pill brand">__GEN__</span>
      <span class="pill brand">生成 __DATE__</span><span class="pill brand">__VERDICT_PILL__</span></div>
  </div>
  <div class="kpis">__HERO_KPIS__</div>
</div>

<div class="insight">__INSIGHT__</div>

<div class="sec"><h2><span class="no">01</span>当前主线</h2><span class="hint">价格 × 情绪双确认的方向 · 逐条摊开（没通过双确认的不进这里）</span></div>
__MAINLINE_CARDS__

<div class="sec"><h2><span class="no">02</span>判定依据</h2><span class="hint">三个维度缺一不可 —— 单看一个必出反向结论</span></div>
<div class="card scroll"><table>
<tr>__RULE_HEAD__</tr>
__RULE_ROWS__
</table>
<div class="srcnote">判据写死在 code 里（<b>mainline_detect.py</b> 的模块常量），调参只改那一个文件；本表只是把结果解释出来，不参与判定。</div>
</div>

<div class="sec"><h2><span class="no">03</span>价格维度：谁真的有 20 日动量</h2><span class="hint">r5 近 5 日、r10 近 10 日、r20 近 20 日；<b>带角标的行已置顶</b> —— <span class="tag-ln">主线</span><span class="tag-owner">· 主题</span> 确认主线 · <span class="tag-cand">候选</span><span class="tag-owner">· 主题</span> 候选方向（可能 r20 为负）</span></div>
<div class="card scroll wtable"><table>
<tr>__SEC_HEAD__</tr>
__SEC_ROWS__
</table>
<div class="srcnote">__SEC_NOTE__</div>
<div class="srcnote">__WEAK_NOTE__</div>
</div>

<div class="sec"><h2><span class="no">04</span>情绪维度：题材在涨停原因里出现几天</h2><span class="hint">金色行为持续主线；一票可入多桶（按涨停原因文本包含匹配，有主观成分）</span></div>
<div class="card scroll wtable"><table>
<tr>__THEME_HEAD__</tr>
__THEME_ROWS__
</table>
<div class="srcnote">__WINDOW_NOTE__</div>
</div>

<div class="sec"><h2><span class="no">05</span>政策与原因</h2><span class="hint">本窗口内可核实到的政策 / 事件，逐条标注来源与日期</span></div>
<div class="card">__POLICY__</div>

<div class="sec"><h2><span class="no">06</span>结论与风险</h2><span class="hint">怎么用这个结论，以及它什么时候会错</span></div>
<div class="card">__CONCLUSION__</div>
<div class="card" style="margin-top:12px;border-color:#f0c9c9;background:#fffbfb">__RISK__</div>

<div class="note">__NOTE__</div>
</div></body></html>"""


def _thead(head):
    return "".join(f"<th>{h}</th>" for h in head)


def hero_kpis():
    return "".join(f'<div class="kpi"><div class="v {cls}">{v}</div><div class="k">{k}</div></div>'
                   for v, k, cls in KPIS)


def _render_card(c, i, cls="lnc"):
    """渲染一张主线/候选卡（两种卡共用，只差外层 class 与是否显示 gap）。"""
    out = [f'<div class="{cls}">']
    out.append(
        f'<div class="hd"><div class="nm"><span class="idx">{i}</span>{c["name"]}</div>'
        f'<div class="st">{c.get("stage", "持续主线")}</div></div>')
    out.append(
        '<div class="stats">'
        f'<div class="s"><div class="vv">{c["days"]}</div><div class="kk">涨停原因出现天数</div></div>'
        f'<div class="s"><div class="vv">{c["total"]}</div><div class="kk">累计涨停家数</div></div>'
        f'<div class="s"><div class="vv">{c["rep"]}</div><div class="kk">代表板块</div></div>'
        f'<div class="s"><div class="vv">{c["r20"]}</div><div class="kk">该板块 r20</div></div>'
        f'<div class="s"><div class="vv">{c["r5"]}</div><div class="kk">该板块 r5</div></div>'
        f'<div class="s"><div class="vv">{c["vr"]}</div><div class="kk">量能比</div></div>'
        '</div>')
    out.append('<div class="row"><div class="k">价格维度</div>'
               f'<div class="v">{c["price_line"]}</div></div>')
    out.append('<div class="row"><div class="k">情绪维度</div>'
               f'<div class="v">{c["evid_line"]}</div></div>')
    src = c.get("policy_src") or ""
    src_html = (f'<span style="color:#a08a4a">（{src}）</span>') if src and src != "—" else ""
    out.append('<div class="row"><div class="k">政策/原因</div>'
               f'<div class="v">{c["policy"]}{src_html}</div></div>')
    if c.get("gap"):
        out.append(f'<div class="gap">距「持续主线」还差什么：{c["gap"]}</div>')
    out.append('<div class="row warn-row"><div class="k">降级观察点</div>'
               f'<div class="v">{c["watch"]}</div></div>')
    out.append('</div>')
    return "".join(out)


def mainline_cards():
    """01 区块：确认主线优先；没有时退化为「最接近的候选」，但视觉与措辞都必须区分。"""
    if MAINLINE_CARDS:
        return "".join(_render_card(c, i) for i, c in enumerate(MAINLINE_CARDS, 1))
    if CAND_CARDS:
        head = ('<div class="lnc-empty" style="border-style:solid;border-color:#cfd9f5;'
                'background:#f7f9ff;margin-bottom:12px">本次判定<b>没有</b>同时满足'
                '「价格 × 情绪双确认」的持续主线。下面列出<b>最接近</b>的方向（标为「候选 · 待验证」）——'
                '它的情绪面在放量，<b>但价格维度尚未配合，因此不能当作主线</b>。</div>')
        # ⚠️ 必须同时带 `lnc` 类：`.hd/.stats/.row/.k/.v` 这些**结构样式**都挂在 `.lnc` 下，
        #    只写 `cand` 会让候选卡内部布局全塌（2026-10-19 实测就是这个 bug）。
        #    `.cand` 只负责**覆盖颜色/边框/背景**，且它的规则写在 `.lnc` 之后，所以能正确覆盖。
        return head + "".join(_render_card(c, i, "lnc cand") for i, c in enumerate(CAND_CARDS, 1))
    return ('<div class="lnc-empty">本次判定<b>没有</b>满足「价格 × 情绪双确认」的持续主线，'
            '也没有近期放量的候选方向 —— 详见 02 判定依据与 04 情绪维度里各主题的判定理由。</div>')


def rule_rows():
    return "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in RULES)


def sec_rows():
    """03 价格表。三种行状态：确认主线（金）/ 候选方向（蓝）/ 普通。

    角标里带**归属主题名**：卡片写「机器人」，这里写「电机 · 机器人」——否则名字对不上。
    """
    out = []
    for r in SEC_ROWS:
        name = r[0]
        info = SEC_TAG.get(name) or {}
        if info.get("kind") == "main":
            rowcls = "hlrow"
            tag = (f' <span class="tag-ln">主线</span>'
                   f'<span class="tag-owner">· {info.get("theme", "")}</span>')
        elif info:
            rowcls = "hlrow-cand"
            tag = (f' <span class="tag-cand">候选</span>'
                   f'<span class="tag-owner">· {info.get("theme", "")}</span>')
        else:
            rowcls = ""
            tag = ""
        cells = []
        for i, c in enumerate(r):
            cls = ' class="num"' if i else ""
            body = f"<b>{c}</b>" if i == 0 else c
            cells.append(f"<td{cls}>{body}{tag if i == 0 else ''}</td>")
        out.append((f'<tr class="{rowcls}">' if rowcls else "<tr>") + "".join(cells) + "</tr>")
    return "".join(out)


def theme_rows():
    out = []
    for name, days, tot, p3, l3, seq, kind, why in THEME_ROWS:
        badge = f'<span class="vn {CLS.get(kind, "mute")}">{LABEL.get(kind, kind)}</span>'
        hl = kind == "persistent"
        out.append(
            ('<tr class="hlrow">' if hl else "<tr>") +
            f"<td><b>{name}</b></td><td class='num'>{days}</td><td class='num'>{tot}</td>"
            f"<td class='num'>{p3}</td><td class='num'>{l3}</td>"
            f"<td class='num' style='font-size:11.5px;color:var(--ink-3)'>{seq}</td>"
            f"<td>{badge}</td><td style='font-size:12px;color:var(--ink-2)'>{why}</td></tr>")
    return "".join(out)


def policy():
    out = []
    for theme, items in POLICY:
        out.append(f'<div class="sub-h">{theme}</div>')
        for title, why, src, dt in items:
            out.append(f'<div class="pol"><div class="t">{title}</div>'
                       f'<div class="w">{why}</div>'
                       f'<div class="s">来源：{src}　·　{dt}</div></div>')
    return "".join(out) or '<div style="font-size:12.5px;color:var(--ink-3)">（本窗口未核实到明确政策/事件）</div>'


def conclusion():
    return "".join(f'<div class="sum-row"><span class="sum-tag">结论</span>'
                   f'<span style="flex:1;color:var(--ink-2)">{c}</span></div>' for c in CONCLUSION)


def risk():
    return "".join(f'<div class="sum-row"><span class="sum-tag2">⚠</span>'
                   f'<span style="flex:1;color:var(--ink-2)">{r}</span></div>' for r in RISK)


def build():
    out = TPL
    rep = {
        "__NAME__": CFG["name"], "__CODE__": CFG["code"], "__GEN__": GEN, "__DATE__": DATE,
        "__VERDICT_PILL__": f'{VERDICT["label"]} · {VERDICT["leader"] or "无"}',
        "__HERO_KPIS__": hero_kpis(), "__INSIGHT__": INSIGHT,
        "__MAINLINE_CARDS__": mainline_cards(),
        "__RULE_HEAD__": _thead(RULE_HEAD), "__RULE_ROWS__": rule_rows(),
        "__SEC_HEAD__": _thead(SEC_HEAD), "__SEC_ROWS__": sec_rows(),
        "__SEC_NOTE__": SEC_NOTE, "__WEAK_NOTE__": WEAK_NOTE,
        "__THEME_HEAD__": _thead(THEME_HEAD), "__THEME_ROWS__": theme_rows(),
        "__WINDOW_NOTE__": WINDOW_NOTE,
        "__POLICY__": policy(), "__CONCLUSION__": conclusion(), "__RISK__": risk(),
        "__NOTE__": NOTE,
    }
    for k, v in rep.items():
        out = out.replace(k, v)
    left = [k for k in rep if k in out]
    assert not left, f"有未替换的占位符：{left}"
    return out


if __name__ == "__main__":
    html = build()
    fn = f"主线探测_{DATE.replace('-', '')}.html"
    # 防呆：未设 THS_WORKSPACE 时写到脚本目录 _dryrun/，绝不碰 cwd（覆盖历史报告的事故已发生过一次）
    if os.environ.get("THS_WORKSPACE"):
        op = os.path.join(BASE, fn)
    else:
        op = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_dryrun", fn)
        os.makedirs(os.path.dirname(op), exist_ok=True)
        print("[dry-run] 未设 THS_WORKSPACE → 输出到 _dryrun/，不写入工作区")
    with open(op, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print(f"OK -> {op} | size: {os.path.getsize(op)} bytes")
