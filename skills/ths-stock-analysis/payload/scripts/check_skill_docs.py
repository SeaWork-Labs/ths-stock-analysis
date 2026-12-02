# -*- coding: utf-8 -*-
"""skill 文档自检：能力编号是否连续/重复、描述里的能力数是否同步。

为什么（2026-11-12 实测踩到）：
新增「板块轮动 → ETF 精选」时凭记忆以为现有 13 个能力、直接编号 #14，
但 SKILL.md 里 **#14 已被「主线探测」占用** → 出现两个 #14。
→ 以后**新增能力前先跑这个脚本**，不要凭记忆判断下一个编号。

用法：python check_skill_docs.py [--skill-dir <path>]
"""
from __future__ import annotations

import argparse
import io
import os
import re
import sys


def main() -> int:
    ap = argparse.ArgumentParser(description="skill 文档自检（能力编号连续性）")
    ap.add_argument("--skill-dir", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    a = ap.parse_args()
    sk = a.skill_dir

    M = os.path.join(sk, "SKILL.md")
    if not os.path.exists(M):
        print("[FAIL] 找不到 SKILL.md:", M)
        return 1
    s = io.open(M, encoding="utf-8").read()

    # 1) 抓所有「## 能力 #N：标题」
    heads = [(int(m.group(1)), m.group(2).strip(), s[:m.start()].count("\n") + 1)
             for m in re.finditer(r"^## 能力 #(\d+)[：:]\s*([^\n（(]{0,40})", s, re.M)]
    print("=== 能力清单（%d 个）===" % len(heads))
    for n, title, ln in heads:
        print("  #%-3d L%-5d %s" % (n, ln, title))

    bad = 0

    # 2) 重复编号
    nums = [h[0] for h in heads]
    dup = sorted({x for x in nums if nums.count(x) > 1})
    if dup:
        bad += 1
        print("\n❌ 编号重复：%s" % dup)
        for d in dup:
            print("   #%d 出现在：" % d)
            for n, title, ln in heads:
                if n == d:
                    print("     L%d %s" % (ln, title))
    else:
        print("\n✅ 无重复编号")

    # 3) 连续性（从 1 开始、不缺号）
    if nums:
        miss = [i for i in range(1, max(nums) + 1) if i not in nums]
        if miss:
            bad += 1
            print("❌ 缺号：%s" % miss)
        else:
            print("✅ 编号 1~%d 连续无缺" % max(nums))

    # 4) 描述里的「N 个能力」是否与标题数一致
    cnt = len(heads)
    m2 = re.findall(r"(\d+)\s*个能力", s)
    stale = sorted({x for x in m2 if int(x) != cnt})
    if stale:
        print("⚠️  描述里提到 %s 个能力，但实际标题有 %d 个 —— 需同步措辞" % (stale, cnt))
    else:
        print("✅ 描述中的能力数与标题数一致（%d）" % cnt)

    # 4.5) ** 加粗是否成对（跨行 ** 会让后面所有加粗失效 —— 2026-11-12 一天内踩了两次）
    # ⚠️ 必须先剔除行内代码 `...` —— `` `**` `` 是**字面量**（文档里在讲"残留 ** 这件事"），不是加粗
    def _bold_cnt(line: str) -> int:
        return re.sub(r"`[^`]*`", "", line).count("**")
    odd = [(i + 1, l.strip()[:60]) for i, l in enumerate(s.splitlines()) if _bold_cnt(l) % 2 == 1]
    if odd:
        bad += 1
        print("\n❌ 有 %d 行 ** 未闭合（跨行加粗会让后续全部失效）：" % len(odd))
        for ln, txt in odd[:8]:
            print("     L%-5d %s" % (ln, txt))
    else:
        print("✅ ** 加粗全部成对（%d 行含加粗）" % sum(1 for l in s.splitlines() if "**" in l))

    # 5) 脚本文件是否都在
    print("\n=== 脚本存在性 ===")
    imported = {f for f in re.findall(r"scripts[/\\]([a-z_0-9]+\.py)", s)
                if "xxx" not in f and "MMDD" not in f}   # 排除 gen_xxx.py 这类文档占位符
    missing = []
    for f in sorted(imported):
        if not os.path.exists(os.path.join(sk, "scripts", f)):
            missing.append(f)
    if missing:
        bad += 1
        print("❌ SKILL.md 提到但文件不存在：%s" % missing)
    else:
        print("✅ SKILL.md 引用的 %d 个脚本均存在" % len(imported))

    print("\n" + ("✅ 文档自检通过" if bad == 0 else "❌ 有 %d 类问题需修" % bad))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
