#!/usr/bin/env python3
"""按发文机关归口做离线一致性核验，输出分级审计报告。

核验口径（只读，不改库）：
- 每一级别统计总数、空机关、空文号，并列权威来源；
- 机关名异写：按 source_registry.json 的 office_normalization 归并；
- 级别-机关错配：法律应为人大、行政法规应为国务院、司法解释应为两高；
- 不据此自动改库；在线逐条核验以官网最新公布为准。
"""
import sqlite3, json, os, re
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.dirname(ROOT)
FULL = os.path.join(BASE, "dist", "laws-full.db")
REG = os.path.join(ROOT, "tools", "source_registry.json")
OUT = os.path.join(BASE, "dist", "backup", "source-audit.md")

reg = json.load(open(REG))
central = {x["id"]: x for x in reg["central"]}
level_map = reg["level_map"]
norm_map = reg.get("office_normalization", {})


def norm_office(o):
    return norm_map.get(o, o)


def main():
    c = sqlite3.connect(FULL)
    levels = [r[0] for r in c.execute("SELECT DISTINCT level FROM laws ORDER BY level")]

    lines = ["# 按发文机关归口的离线核验报告\n"]

    # 1) 分级概览
    lines.append("## 一、分级概览\n")
    lines.append("| 级别 | 总数 | 空机关 | 空文号 | 权威来源 |")
    lines.append("|---|---|---|---|---|")
    for lvl in levels:
        t = c.execute("SELECT COUNT(*) FROM laws WHERE level=?", (lvl,)).fetchone()[0]
        oe = c.execute("SELECT COUNT(*) FROM laws WHERE level=? AND (office IS NULL OR office='')", (lvl,)).fetchone()[0]
        ne = c.execute("SELECT COUNT(*) FROM laws WHERE level=? AND (doc_number IS NULL OR doc_number='')", (lvl,)).fetchone()[0]
        src = "、".join(central[i]["name"] for i in level_map.get(lvl, []))
        lines.append(f"| {lvl} | {t} | {oe} | {ne} | {src} |")

    # 2) 机关名异写归并（部门规章等）
    lines.append("\n## 二、机关名异写（建议归并）\n")
    for lvl in ["部门规章", "地方性法规", "行政法规"]:
        oc = Counter(o for (o,) in c.execute("SELECT office FROM laws WHERE level=?", (lvl,)))
        groups = defaultdict(list)
        for o, n in oc.items():
            if not o:
                continue
            groups[norm_office(o)].append((o, n))
        alias = {k: v for k, v in groups.items() if len(v) > 1}
        if alias:
            lines.append(f"### {lvl}\n")
            for k, v in alias.items():
                desc = "；".join(f"{o}（{n}）" for o, n in v)
                lines.append(f"- 归并为 **{k}**：{desc}")

    # 3) 级别-机关错配
    lines.append("\n## 三、级别—机关可疑错配\n")
    checks = [
        ("法律", lambda o: "人民代表大会" in (o or ""), "应为全国人大/常委会"),
        ("行政法规", lambda o: o == "国务院", "应为国务院"),
        ("司法解释", lambda o: ("最高人民法院" in (o or "")) or ("最高人民检察院" in (o or "")), "应为最高法/最高检"),
    ]
    for lvl, ok, desc in checks:
        rows = c.execute("SELECT office,title,_id FROM laws WHERE level=?", (lvl,)).fetchall()
        bad = [(o, t, i) for o, t, i in rows if o and not ok(o)]
        lines.append(f"### {lvl}（{desc}）：{len(bad)} 条\n")
        for o, t, i in bad[:40]:
            lines.append(f"- `{i}` {o}｜{t[:40]}")
        if len(bad) > 40:
            lines.append(f"- ……其余 {len(bad)-40} 条略")

    # 4) 空机关清单（少量级别）
    lines.append("\n## 四、空机关条目\n")
    for lvl in levels:
        rows = c.execute("SELECT _id,title FROM laws WHERE level=? AND (office IS NULL OR office='')", (lvl,)).fetchall()
        if rows:
            lines.append(f"### {lvl}：{len(rows)} 条")
            for i, t in rows[:20]:
                lines.append(f"- `{i}` {t[:40]}")

    # 5) 权威来源清单
    lines.append("\n## 五、权威来源注册表\n")
    lines.append("| 来源 | 发布机关 | 范围 | 本环境 |")
    lines.append("|---|---|---|---|")
    for x in reg["central"]:
        lines.append(f"| [{x['name']}]({x['url']}) | {x['publisher']} | {x['scope']} | {x['env']} |")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, "w").write("\n".join(lines))
    c.close()
    print("报告已写入:", OUT)


if __name__ == "__main__":
    main()
