# -*- coding: utf-8 -*-
"""【能力 #15 渲染层】板块轮动 → ETF 精选 · HTML 模板

风格与其它能力完全一致：浅色金融仪表盘、深蓝 #1f3a93 + 金 #c9a227、14px 圆角白卡片、
区块编号 01-05、insight 金色结论条、红涨绿跌。

用法（由 etf_pick.py 调用）：
    from gen_etf_reco import render
    html = render(data)   # data 见文件底部 DATA 契约
"""
from __future__ import annotations

import re


def _cls(v: float) -> str:
    return "up" if v > 0 else ("dn" if v < 0 else "")


def _fmt(v, n=2, suffix="%"):
    if v is None:
        return "—"
    return f"{v:+.{n}f}{suffix}" if suffix == "%" else f"{v:.{n}f}{suffix}"


def holding_card(h: dict, rank: int) -> str:
    ret = h.get("ret") or 0
    rc = "up" if ret > 0 else ("dn" if ret < 0 else "")
    badge = ('<span class="badge new">新增</span>' if h.get("is_new")
             else '<span class="badge hold">续推 · 持有 %s 日</span>' % (h.get("days") or 0))
    # 卖出线距当前价的距离（帮用户知道离哪条线最近）
    lines = []
    if h.get("last") and h.get("ma20"):
        d_ma20 = (h["last"] / h["ma20"] - 1) * 100
        lines.append(("S2 跌破 MA20", f"{h['ma20']:.3f}", f"距 {d_ma20:+.2f}%", d_ma20 < 3))
    if h.get("entry_nav"):
        d_stop = (h["last"] / (h["entry_nav"] * 0.92) - 1) * 100
        lines.append(("S1 硬止损 −8%", f"{h['entry_nav'] * 0.92:.3f}", f"距 {d_stop:+.2f}%", d_stop < 3))
    if h.get("days") is not None:
        left = 20 - (h.get("days") or 0)
        lines.append(("S4 时间到期", "20 个交易日", f"还剩 {left} 日", left <= 5))
    if h.get("m5") is not None:
        lines.append(("S3 板块 5 日 < −3%", "—", f"当前 {h['m5']:+.2f}%", h["m5"] < 0))
    rows = "".join(
        f'<tr><td style="font-weight:600">{a}</td><td class="num">{b}</td>'
        f'<td class="num" style="color:{"var(--gold)" if warn else "var(--ink-2)"}">{c}</td></tr>'
        for a, b, c, warn in lines)
    return f'''
  <div class="card">
    <div class="hhead">
      <div>
        <div class="hname">{h["name"]} <span class="code">{h["code"]}</span>{badge}</div>
        <div class="hsub">所属板块 · <b>{h.get("sector", "—")}</b>
          　板块 20 日 <b>{_fmt(h.get("m20"))}</b>（#{h.get("rank", "-")}）
          　板块 5 日 <b>{_fmt(h.get("m5"))}</b></div>
      </div>
      <div class="hret {rc}"><span class="big">{_fmt(ret)}</span><span class="lbl">持仓收益</span></div>
    </div>
    <div class="grid-4">
      <div><span class="k">入场日</span><b>{h.get("entry_date", "—")}</b></div>
      <div><span class="k">入场价</span><b>{h.get("entry_nav", "—")}</b></div>
      <div><span class="k">现价</span><b>{h.get("last", "—")}</b></div>
      <div><span class="k">持有天数</span><b>{h.get("days", 0)} 日</b></div>
    </div>
    <div class="grid-3">
      <div><span class="k">MA20</span><b>{h.get("ma20", "—")}</b></div>
      <div><span class="k">MA60</span><b>{h.get("ma60", "—")}</b></div>
      <div><span class="k">乖离 MA20</span><b class="{'up' if (h.get('bias20') or 0) > 0 else 'dn'}">{_fmt(h.get("bias20"))}</b></div>
    </div>
    <div class="subhead">距卖出条件还有多远</div>
    <table><thead><tr><th>条件</th><th>触发值</th><th>当前位置</th></tr></thead><tbody>{rows}</tbody></table>
    {why_block(h)}
  </div>'''


def why_block(h: dict) -> str:
    """推荐理由：新增→逐条 B1~B5 + 得分构成；续推→当初理由 + 现在为什么还拿着。"""
    w = h.get("why") or {}
    is_new = h.get("is_new")
    if not w:
        # 老状态没有 why 字段时的兜底（不编理由）
        return ""
    sec = h.get("sector", "—")
    cnt = w.get("sec_cnt") or 90
    pct = (w.get("rank") or 0) / cnt * 100
    m5, m20 = w.get("m5"), w.get("m20")
    bias = w.get("bias")
    parts = (w.get("part_sec"), w.get("part_rs"), w.get("part_pen"))
    scale = w.get("scale_yi")
    title = ("📌 为什么推荐它（逐条对应「买入选股条件」）" if is_new
             else "📌 当初为什么选它 / 现在还拿着的原因")

    items = [
        f'<li><span class="cond">B2 板块排名前 20%</span>「{sec}」20 日动量 <b class="{"up" if (m20 or 0) > 0 else "dn"}">{m20:+.2f}%</b>，'
        f'在 {cnt} 个二级行业里排第 <b>{w.get("rank")}</b>（前 {pct:.0f}%，阈值前 20%）</li>',
        f'<li><span class="cond">B1 板块 5 日 &gt; 0</span>板块 5 日动量 <b class="{"up" if (m5 or 0) > 0 else "dn"}">{m5:+.2f}%</b> &gt; 0，'
        f'说明<b>不是逆势抄底</b></li>',
        f'<li><span class="cond">B3 站上 MA20 且 MA20 &gt; MA60</span>收盘 <b>{h.get("last")}</b> &gt; MA20 <b>{h.get("ma20")}</b> '
        f'&gt; MA60 <b>{h.get("ma60")}</b> —— <b>短中期均线多头排列</b>，不是下跌中的反弹</li>',
        f'<li><span class="cond">B4 乖离 &lt; +8%</span>乖离 MA20 仅 <b>{bias:+.2f}%</b>（阈值 +8%）—— '
        f'<b>贴着均线买，不接最后一棒</b></li>',
    ]
    if scale:
        items.append(f'<li><span class="cond">B5 规模 ≥ 10 亿</span>基金规模 <b>{scale:.1f} 亿</b>（阈值 10 亿），能进能出</li>')
    if is_new:
        items.append(f'<li><span class="cond">板块属性</span>该 ETF 的持仓行业为 '
                     f'<b>{"/".join(w.get("sectors") or [])}</b>（由前十大重仓股反推，非按名称猜）</li>')
    else:
        items.append(f'<li><span class="cond">当前状态</span>已持有 <b>{h.get("days") or 0}</b> 个交易日，'
                     f'收益 <b class="{"up" if (h.get("ret") or 0) > 0 else "dn"}">{h.get("ret") or 0:+.2f}%</b>；'
                     f'<b>四条卖出条件（S1~S4）全部未触发</b> → 按纪律继续拿着，不因为板块排名下滑就撤</li>')

    score_html = ""
    if is_new and parts[0] is not None:
        score_html = (f'<div class="scoreline">排序得分 <b>{w.get("score")}</b> = '
                      f'板块动量 {m20:.2f} × 0.6（<b>{parts[0]:+.2f}</b>）'
                      f' + ETF 20日涨幅 {w.get("rs20"):+.2f}% × 0.4（<b>{parts[1]:+.2f}</b>）'
                      f' − 乖离扣分（<b>−{parts[2]:.2f}</b>）</div>')
    # 给 cond 之后的说明文字包一层 .desc —— 否则匿名 flex item 会被压到单字宽、逐字折行
    def _wrap(li: str) -> str:
        return re.sub(r'(<span class="cond">[^<]*</span>)(.+?)(</li>)',
                      r'\1<span class="desc">\2</span>\3', li, flags=re.S)

    _lis = "".join(_wrap(x) for x in items)
    return (f'<div class="whybox"><div class="whyhead">{title}</div>'
            f'<ul class="whylist">{_lis}</ul>{score_html}</div>')


def cand_row(c: dict) -> str:
    ok = c.get("ok")
    mark = '<span class="yes">✓ 通过</span>' if ok else f'<span class="no2">✗ {c.get("why", "不满足")}</span>'
    style = ' style="background:#fdf9ec"' if ok else ""
    return (f'<tr{style}><td style="font-weight:600">{c.get("sector", "—")}</td>'
            f'<td class="num">{_fmt(c.get("m20"))}</td>'
            f'<td class="num">#{c.get("rank", "-")}</td>'
            f'<td>{c.get("etf_name", "—")}<span class="code">{c.get("etf_code", "")}</span></td>'
            f'<td class="num">{c.get("last", "—")}</td>'
            f'<td class="num">{c.get("ma20", "—")} / {c.get("ma60", "—")}</td>'
            f'<td class="num">{_fmt(c.get("bias"))}</td>'
            f'<td>{mark}</td></tr>')


def render(d: dict) -> str:
    date = d["date"]
    hold = d.get("holdings") or []
    cands = d.get("candidates") or []
    sold = d.get("sold") or []

    # 01 结论
    if hold:
        verdict = f"今日推荐 <em>{len(hold)}</em> 支（上限 2）"
        vnote = ("其中 <b>%d 支为新增、%d 支为续推</b> —— 续推的标的只要没触发卖出条件就会一直保留，"
                 "这正是「连续性」的实现方式：<b>不会今天推荐、明天就撤</b>"
                 % (sum(1 for h in hold if h.get("is_new")), sum(1 for h in hold if not h.get("is_new"))))
        vcls = "ok"
    else:
        verdict = "今日 <em>0</em> 支 —— 不推荐"
        vnote = ("<b>空仓也是决策。</b>没有 ETF 同时满足「板块动量前 20% + 站上 MA20 + MA20>MA60 + 乖离&lt;+8%」，"
                 "硬选出来只会亏钱")
        vcls = "none"

    # 区块编号连续：卖出块仅在触发时出现，规则块编号随之顺延
    n_rules = "04" if sold else "03"
    cards = "".join(holding_card(h, i) for i, h in enumerate(hold, 1))
    crows = "".join(cand_row(c) for c in cands) or '<tr><td colspan="8" style="text-align:center;color:var(--ink-3);padding:18px">本日无板块进入初筛</td></tr>'

    sold_html = ""
    if sold:
        srows = "".join(
            f'<tr><td style="font-weight:600">{h["name"]}<span class="code">{h["code"]}</span></td>'
            f'<td>{h.get("sector", "—")}</td><td class="num">{h.get("entry_date", "—")}</td>'
            f'<td class="num">{h.get("last", "—")}</td>'
            f'<td class="num {"dn" if (h.get("ret") or 0) < 0 else "up"}">{_fmt(h.get("ret"))}</td>'
            f'<td class="num">{h.get("days", 0)} 日</td>'
            f'<td style="font-size:12.7px;color:var(--ink-2)">{h.get("sell_reasons", [""])[0]}</td></tr>'
            for h in sold)
        sold_html = f'''
  <div class="sec"><h2><span class="no">03</span>本期卖出</h2><span class="hint">触发卖出条件 · 移出持仓并记入历史</span></div>
  <div class="card">
    <table><thead><tr><th>名称</th><th>板块</th><th>入场日</th><th>卖出价</th><th>收益</th><th>持有</th><th>触发条件</th></tr></thead>
    <tbody>{srows}</tbody></table>
  </div>'''

    return f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ETF 精选 · {date}</title>
<style>
  :root {{
    --bg:#f4f5f7; --surface:#ffffff;
    --ink:#1a1d24; --ink-2:#5b6470; --ink-3:#98a1ad;
    --brand:#1f3a93; --brand-2:#2f56c9; --brand-soft:#eef1fa;
    --gold:#c9a227; --gold-soft:#faf5e3;
    --red:#e5484d; --green:#2fa36b;
    --border:#e8eaee; --radius:14px;
    --shadow-sm:0 1px 2px rgba(20,24,35,.04);
    --shadow-md:0 1px 2px rgba(20,24,35,.04),0 8px 24px -12px rgba(20,24,35,.08);
  }}
  *{{margin:0;padding:0;box-sizing:border-box}}
  body{{background:var(--bg);color:var(--ink);font-family:-apple-system,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;line-height:1.6;padding-bottom:56px}}
  .num{{font-variant-numeric:tabular-nums}}
  .up{{color:var(--red)}} .dn{{color:var(--green)}}
  .goldbar{{height:3px;background:linear-gradient(90deg,var(--gold),var(--brand),var(--gold))}}
  .wrap{{max-width:980px;margin:0 auto;padding:0 18px}}
  .topbar{{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;padding:22px 0 6px}}
  .brand{{display:flex;align-items:center;gap:12px}}
  .logo{{width:42px;height:42px;border-radius:12px;background:linear-gradient(135deg,#1f3a93,#2f56c9);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:15.4px;box-shadow:0 4px 14px -4px rgba(31,58,147,.5)}}
  .brand .nm{{font-size:23.1px;font-weight:700;line-height:1.3}}
  .meta{{text-align:right;font-size:13.2px;color:var(--ink-3)}}
  .meta b{{color:var(--ink-2);font-weight:600}}
  .pill{{display:inline-block;font-size:12.7px;font-weight:600;padding:2px 10px;border-radius:20px;vertical-align:2px}}
  .pill.code{{background:var(--brand-soft);color:var(--brand);border:1px solid #d5def5}}

  .hero{{margin:16px 0 4px;padding:20px 22px;border-radius:14px;background:linear-gradient(120deg,#f7f8fc,#eef1fa);border:1px solid #dde3f2;box-shadow:var(--shadow-sm)}}
  .hero.ok{{background:linear-gradient(120deg,#f2fbf7,#e8f7f0);border-color:#c8e9da}}
  .hero.none{{background:linear-gradient(120deg,#fdf9ec,#faf3d8);border-color:#eddcab}}
  .hero .v{{font-size:24.2px;font-weight:800;color:var(--brand);letter-spacing:.3px}}
  .hero.none .v{{color:#8a6d12}}
  .hero .v em{{font-style:normal;font-size:33.0px;color:var(--gold)}}
  .hero .n{{margin-top:6px;font-size:13.8px;color:var(--ink-2);line-height:1.75}}

  .sec{{display:flex;align-items:baseline;gap:10px;margin:26px 0 12px;flex-wrap:wrap}}
  .sec h2{{font-size:18.7px;color:var(--ink);font-weight:800}}
  .sec .hint{{font-size:12.7px;color:var(--ink-3);font-weight:400}}
  .no{{display:inline-flex;align-items:center;justify-content:center;min-width:26px;height:22px;padding:0 6px;border-radius:6px;background:linear-gradient(135deg,#e8b83a,#c9a227);color:#fff;font-size:13.2px;font-weight:800}}
  .card{{background:#fff;border:1px solid var(--border);border-radius:14px;padding:18px 20px;margin-bottom:16px;box-shadow:var(--shadow-sm)}}
  .insight{{margin-top:12px;padding:10px 14px;border-radius:10px;background:linear-gradient(120deg,#fdf9ec,#faf3d8);border:1px solid #eddcab;font-size:13.8px;font-weight:600;color:#8a6d12;line-height:1.7}}

  .hhead{{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;flex-wrap:wrap;padding-bottom:12px;border-bottom:1px solid var(--border);margin-bottom:12px}}
  .hname{{font-size:17.6px;font-weight:800;display:flex;align-items:center;gap:8px;flex-wrap:wrap}}
  .hsub{{font-size:12.7px;color:var(--ink-2);margin-top:5px}}
  .hret{{text-align:right;min-width:110px}}
  .hret .big{{display:block;font-size:26.4px;font-weight:800;line-height:1.2}}
  .hret .lbl{{font-size:12.1px;color:var(--ink-3)}}
  .code{{font-size:12.1px;font-weight:600;color:var(--brand);background:var(--brand-soft);padding:1px 7px;border-radius:6px}}
  .badge{{font-size:11.6px;font-weight:700;padding:2px 9px;border-radius:20px}}
  .badge.new{{background:#fdecea;color:#c0392b;border:1px solid #f5c6c2}}
  .badge.hold{{background:#eef1fa;color:var(--brand);border:1px solid #d5def5}}

  .grid-4{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:12px 0}}
  .grid-3{{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}}
  .grid-4>div,.grid-3>div{{background:var(--surface-2,#fafbfc);border:1px solid var(--border);border-radius:10px;padding:9px 11px}}
  .k{{display:block;font-size:11.6px;color:var(--ink-3);margin-bottom:2px}}
  .grid-4 b,.grid-3 b{{font-size:15.4px;font-weight:700}}
  .subhead{{font-size:12.7px;font-weight:700;color:var(--ink-2);margin:14px 0 6px}}
  .whybox{{margin-top:12px;padding:12px 14px;border-radius:10px;background:#fafbfc;border:1px solid var(--border)}}
  .whyhead{{font-size:13.2px;font-weight:800;color:var(--brand);margin-bottom:7px}}
  .whylist{{list-style:none;font-size:13.2px;color:var(--ink-2);line-height:1.95}}
  .whylist li{{display:flex;align-items:flex-start;gap:7px}}
  .whylist li:before{{content:"·";flex:0 0 7px;text-align:center;color:var(--gold);font-weight:800}}
  .whylist b{{color:var(--ink);font-weight:700}}
  .whylist .cond{{flex:0 0 190px;min-width:190px;font-weight:800;color:var(--brand);word-break:break-word}}
  /* 说明文字必须显式占满剩余宽度：匿名 flex item 会被压到「一个字宽」，中文就逐字折行了 */
  .whylist .desc{{flex:1 1 0%;min-width:0}}
  @media(max-width:640px){{.whylist li{{flex-direction:column;gap:2px}}
    .whylist .cond{{flex:none;min-width:0}}}}
  .scoreline{{margin-top:8px;padding-top:8px;border-top:1px dashed #e6e9ef;font-size:12.7px;color:var(--ink-3);line-height:1.8}}
  .scoreline b{{color:var(--gold);font-weight:800}}

  table{{width:100%;border-collapse:collapse;font-size:13.8px}}
  th{{background:#f7f8fa;color:var(--ink-2);font-weight:600;font-size:12.1px;padding:7px 8px;text-align:left;border-bottom:1px solid var(--border)}}
  td{{padding:7px 8px;border-bottom:1px dashed #f0f1f4}}
  .yes{{color:var(--green);font-weight:700;font-size:12.7px}}
  .no2{{color:var(--ink-3);font-size:12.7px}}
  .foot{{margin-top:26px;padding-top:14px;border-top:1px solid var(--border);font-size:12.1px;color:var(--ink-3);line-height:1.8}}
  @media(max-width:760px){{.grid-4,.grid-3{{grid-template-columns:1fr 1fr}}}}
</style>
</head>
<body>
<div class="goldbar"></div>
<div class="wrap">
  <div class="topbar">
    <div class="brand">
      <div class="logo">ETF</div>
      <div>
        <div class="nm">板块轮动 · ETF 精选</div>
        <div style="font-size:12.7px;color:var(--ink-3);margin-top:2px">能力 #15 · 带持仓状态机 · 保证推荐连续性</div>
      </div>
    </div>
    <div class="meta">
      <span class="pill code">{date}</span><br>
      板块池 <b>{d.get("sec_count", 90)}</b> 个 · ETF 池 <b>{d.get("pool_count", 43)}</b> 只
    </div>
  </div>

  <div class="hero {vcls}">
    <div class="v">{verdict}</div>
    <div class="n">{vnote}</div>
  </div>

  <div class="sec"><h2><span class="no">01</span>当前推荐</h2><span class="hint">续推优先 · 空余名额才补新标的</span></div>
  <div style="margin:-4px 0 10px;font-size:13.8px;color:var(--ink-3);line-height:1.8">
    每张卡下方的「推荐理由」按 <b style="color:var(--brand)">B1~B5</b> 逐条说明 ——
    这五项就是<b>买入选股条件</b>（B = Buy）：<b>B1</b> 板块 5 日动量为正、<b>B2</b> 板块 20 日动量排前 20%、
    <b>B3</b> ETF 站上 MA20 且 MA20 &gt; MA60、<b>B4</b> 乖离 MA20 &lt; +8%、<b>B5</b> 规模 ≥ 10 亿。
    五项<b>全部满足</b>才会入选。对应的卖出条件 <b>S1~S4</b>（S = Sell）见区块 03。
  </div>
  {cards or '<div class="card" style="text-align:center;color:var(--ink-3);padding:32px">本日无推荐 —— 空仓也是决策</div>'}
  <div class="insight">💡 这份清单是<b>有状态</b>的：只要不触发 S1~S4 卖出条件，同一支 ETF 会<b>一直留在推荐里</b>，
    不会因为某天板块动量排名下滑就被撤掉。这就是「连续性」。</div>

  <div class="sec"><h2><span class="no">02</span>板块筛选过程</h2><span class="hint">板块初筛 B1+B2 → ETF 技术面 B3+B4</span></div>
  <div class="card">
    <table>
      <thead><tr><th>板块</th><th>20日动量</th><th>排名</th><th>对应 ETF</th><th>现价</th><th>MA20 / MA60</th><th>乖离</th><th>判定</th></tr></thead>
      <tbody>{crows}</tbody>
    </table>
    <div class="insight">💡 <b>板块强 ≠ ETF 能买</b>：影视院线板块动量常排第 1，但对应 ETF 的 MA20 可能还在 MA60 下方 ——
      这种情况本能力会直接否掉，避免「买在板块热度上、套在 ETF 趋势里」。</div>
  </div>
{sold_html}
  <div class="sec"><h2><span class="no">{n_rules}</span>买卖规则</h2><span class="hint">全部可执行 · 无主观判断</span></div>
  <div class="card">
    <div class="subhead">卖出（任一触发）</div>
    <table><thead><tr><th>条件</th><th>阈值</th><th>含义</th></tr></thead><tbody>
      <tr><td style="font-weight:600">S1 硬止损</td><td class="num">收益 ≤ −8%</td><td style="font-size:12.7px;color:var(--ink-2)">单笔最大亏损封顶</td></tr>
      <tr><td style="font-weight:600">S2 趋势破位</td><td class="num">收盘 &lt; MA20</td><td style="font-size:12.7px;color:var(--ink-2)">短期趋势走坏</td></tr>
      <tr><td style="font-weight:600">S3 板块转弱</td><td class="num">板块 5 日 &lt; −3%</td><td style="font-size:12.7px;color:var(--ink-2)">底层板块失去动能</td></tr>
      <tr><td style="font-weight:600">S4 时间到期</td><td class="num">持有 ≥ 20 个交易日</td><td style="font-size:12.7px;color:var(--ink-2)">强制换手，避免拖成长期套牢</td></tr>
    </tbody></table>
    <div class="subhead">买入（全部满足）</div>
    <table><thead><tr><th>条件</th><th>阈值</th><th>含义</th></tr></thead><tbody>
      <tr><td style="font-weight:600">B1 板块动量</td><td class="num">5 日 &gt; 0</td><td style="font-size:12.7px;color:var(--ink-2)">方向向上</td></tr>
      <tr><td style="font-weight:600">B2 板块排名</td><td class="num">20 日动量前 20%</td><td style="font-size:12.7px;color:var(--ink-2)">相对强势</td></tr>
      <tr><td style="font-weight:600">B3 ETF 趋势</td><td class="num">收盘 &gt; MA20 且 MA20 &gt; MA60</td><td style="font-size:12.7px;color:var(--ink-2)">ETF 自身趋势向上</td></tr>
      <tr><td style="font-weight:600">B4 不追高</td><td class="num">乖离 MA20 &lt; +8%</td><td style="font-size:12.7px;color:var(--ink-2)">不接最后一棒</td></tr>
      <tr><td style="font-weight:600">B5 流动性</td><td class="num">规模 ≥ 10 亿</td><td style="font-size:12.7px;color:var(--ink-2)">能进能出</td></tr>
    </tbody></table>
    <div class="insight">💡 排序得分 = 板块 20 日动量 × 0.6 + ETF 20 日涨幅 × 0.4 − max(0, 乖离) × 0.5。
      同一板块可能对应多只 ETF，取<b>规模最大</b>的那只。</div>
  </div>

  <div class="foot">{d.get("note", "")}</div>
</div>
</body>
</html>'''
