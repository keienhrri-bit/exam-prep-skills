"""kaoyan-grading：把判分表的三列分数（严端、中心、宽端）加总，查错，和门槛比。

用法（只用标准库）：
  python -I sum_scores.py <grading.md> [--exclude 一] [--pass 90] [--low 75] [--near 3]

grading.md 里凡是表头同时有“题”“分值”“严端给”“中心给”“宽端给”的 Markdown 表，都会被读进来。
- 题：如 一·1、二·3、三·2(1)；分块取“·”前面的部分（一、二、三），没有“·”就取开头到第一个数字前。
- 规则：写了 R1、R7、R13 且中心给 > 严端给的行，差额计入“按过程分原则给的分”。
- 把握：统计“中”“低”的行数。
--exclude 一：门槛只看其余分块（例：这次简答不计入门槛）。可写多个：--exclude 一 --exclude 四
输出：分块小计、全卷合计、门槛口径合计、查出来的问题、和门槛的关系。
"""
import re
import sys
from collections import OrderedDict

sys.stdout.reconfigure(encoding="utf-8")


def num(s):
    s = re.sub(r"[*$`\s]", "", s or "")
    if s in ("", "—", "-", "–"):
        return None
    try:
        return float(s)
    except ValueError:
        m = re.match(r"^(-?\d+(?:\.\d+)?)", s)
        return float(m.group(1)) if m else None


def block_of(q):
    q = re.sub(r"[*$`\s]", "", q)
    if "·" in q:
        return q.split("·")[0]
    m = re.match(r"^(\D*)", q)
    return m.group(1) or q


def cells(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def parse(path):
    rows = []
    lines = open(path, encoding="utf-8").read().splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if ln.startswith("|") and all(k in ln for k in ("题", "分值", "严端给", "中心给", "宽端给")):
            head = cells(ln)
            idx = {name: next((j for j, h in enumerate(head) if name in h), None)
                   for name in ("题", "评分点", "分值", "严端给", "中心给", "宽端给", "规则", "把握")}
            i += 2  # 跳过分隔行
            while i < len(lines) and lines[i].strip().startswith("|"):
                c = cells(lines[i])
                get = lambda k: c[idx[k]] if idx[k] is not None and idx[k] < len(c) else ""
                rows.append({
                    "line": i + 1, "题": get("题"), "评分点": get("评分点"),
                    "分值": num(get("分值")), "严": num(get("严端给")), "中": num(get("中心给")),
                    "宽": num(get("宽端给")), "规则": get("规则"), "把握": get("把握"),
                })
                i += 1
            continue
        i += 1
    return rows


def fmt(x):
    return f"{x:g}"


def main(argv):
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    path, excl, pass_line, low_line, near = argv[0], [], None, None, 3.0
    k = 1
    while k < len(argv):
        a = argv[k]
        if a == "--exclude":
            excl.append(argv[k + 1]); k += 2
        elif a == "--pass":
            pass_line = float(argv[k + 1]); k += 2
        elif a == "--low":
            low_line = float(argv[k + 1]); k += 2
        elif a == "--near":
            near = float(argv[k + 1]); k += 2
        else:
            print(f"不认识的参数：{a}"); return 2

    rows = parse(path)
    if not rows:
        print("没找到判分表：表头要同时有 题、分值、严端给、中心给、宽端给。")
        return 1

    problems = []
    blocks = OrderedDict()
    proc_extra = 0.0
    unsure = 0
    for r in rows:
        tag = f"第 {r['line']} 行 {r['题']} {r['评分点'][:16]}"
        if None in (r["分值"], r["严"], r["中"], r["宽"]):
            problems.append(f"{tag}：分值或三列分数有空格、不是数字")
            continue
        if not (0 <= r["严"] <= r["中"] <= r["宽"] <= r["分值"]):
            problems.append(f"{tag}：要求 0 ≤ 严端 ≤ 中心 ≤ 宽端 ≤ 分值，现在是 "
                            f"{fmt(r['严'])} / {fmt(r['中'])} / {fmt(r['宽'])} / 满分 {fmt(r['分值'])}")
        if r["中"] > r["严"] and re.search(r"R1(?!\d)|R7|R13", r["规则"]):
            proc_extra += r["中"] - r["严"]
        elif r["中"] > r["严"] and not r["规则"].strip():
            problems.append(f"{tag}：中心比严端多给，但“规则”栏没写依据")
        if r["宽"] > r["中"] and not r["规则"].strip():
            problems.append(f"{tag}：宽端比中心多给，但“规则”栏没写依据")
        if any(w in r["把握"] for w in ("中", "低")):
            unsure += 1
        b = block_of(r["题"])
        s = blocks.setdefault(b, {"满分": 0.0, "严": 0.0, "中": 0.0, "宽": 0.0, "点数": 0})
        for key, src in (("满分", "分值"), ("严", "严"), ("中", "中"), ("宽", "宽")):
            s[key] += r[src]
        s["点数"] += 1

    print("分块 | 满分 | 严端 | 中心 | 宽端 | 评分点数")
    tot = {"满分": 0.0, "严": 0.0, "中": 0.0, "宽": 0.0}
    scope = {"满分": 0.0, "严": 0.0, "中": 0.0, "宽": 0.0}
    for b, s in blocks.items():
        mark = "（门槛不计）" if b in excl else ""
        print(f"{b}{mark} | {fmt(s['满分'])} | {fmt(s['严'])} | {fmt(s['中'])} | {fmt(s['宽'])} | {s['点数']}")
        for key in tot:
            tot[key] += s[key]
            if b not in excl:
                scope[key] += s[key]
    print(f"全卷 | {fmt(tot['满分'])} | {fmt(tot['严'])} | {fmt(tot['中'])} | {fmt(tot['宽'])} |")
    if excl:
        print(f"门槛口径（不计 {'、'.join(excl)}） | {fmt(scope['满分'])} | {fmt(scope['严'])} | "
              f"{fmt(scope['中'])} | {fmt(scope['宽'])} |")
    print(f"其中按过程分原则给的分（R1、R7、R13，严端不给）：{fmt(proc_extra)}")
    print(f"把握中、低的评分点：{unsure} 个，复核时都要重看")

    if problems:
        print("\n查出来的问题：")
        for p in problems:
            print(" - " + p)

    if pass_line is not None:
        s = scope if excl else tot
        lo, c = s["严"], s["中"]
        print("\n和门槛的关系：", end="")
        if lo >= pass_line:
            print(f"严端 {fmt(lo)} ≥ {fmt(pass_line)}，稳过")
        elif c >= pass_line:
            print(f"中心 {fmt(c)} ≥ {fmt(pass_line)} > 严端 {fmt(lo)}，边界：把撑着分数的几条列给学生，由学生定")
        elif low_line is not None and c >= low_line:
            edge = "；离下线不到 %s 分，也标边界" % fmt(near) if c - low_line < near else ""
            print(f"中心 {fmt(c)} 在 {fmt(low_line)}—{fmt(pass_line)} 之间{edge}")
        elif low_line is not None:
            edge = "；离下线不到 %s 分，标边界" % fmt(near) if low_line - c < near else ""
            print(f"中心 {fmt(c)} 低于 {fmt(low_line)}{edge}")
        else:
            print(f"中心 {fmt(c)} 低于 {fmt(pass_line)}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
