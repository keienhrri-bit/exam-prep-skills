"""kaoyan-mock-exam：整卷难度统计。拿历年真题的逐题特征表，算每年的整卷指标和范围，再和一张新卷对照，过硬门和整卷补偿。

用法（只用标准库）：
  python -I paper_stats.py <真题特征表.csv> <新卷特征表.csv> [选项] [-o 输出.md]

两张表的列（UTF-8 CSV，第一行是表头；真题表多一列“年份”）：
  题位      题型位置，如 一、二、三（简答、简单计算、大计算）
  题号      如 二·3
  难度D     计算量档次，如 D1、D2、D3、D4；简答写 —
  预计分钟  整数，可空
  新旧N     0 原题或同构重出；1 只换参数；2 同族换外形；3 新方向（升维、拼合、新家族、新话题）
  G         题面没给、又不在背诵册里的前置知识，0/1，可省（当 0）
  O         超出考纲字面、真题又没考过，0/1，可省
  T         陷阱型，0/1，只标注不计，可省

选项：
  --short 一              简答题位：数里面 N=0 的“原题话题”道数
  --easy 二=D1 --easy 三=D2   各题位的送分难度档；有这一档的题就算一个送分来源
  --hard-slots 二,三      数难点题和锚点的题位
  --no-new-in 二          这些题位不许出新方向（硬门）
  --short-min 2 --anchor-min 2   原题话题、锚点（N≤1）至少几道才算一个送分来源
  --easy-min 2 --hard-max 3      新卷送分来源至少几个、难点题至多几道

送分来源：简答原题话题够数；每个 --easy 题位有送分档的题；难点题位里锚点够数。每满足一样记 1。
难点题：难点题位里 N=3，或 G=1，或 O=1 的题。T 只标注。
硬门：O 全为 0；--no-new-in 的题位没有 N=3。
门槛建议从真题范围里定：脚本把每个指标的真题最小、中位、最大和新卷并排列出，新卷落在范围外的标出来。
退出码：全部过 0；有不过的 1；输入有错 2。
"""
import argparse
import csv
import statistics as st
import sys
from collections import OrderedDict
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

NEED = ("题位", "题号", "新旧N")


def read_rows(path, need_year):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    need = NEED + (("年份",) if need_year else ())
    if not rows:
        raise ValueError(f"{path}：表是空的")
    miss = [k for k in need if k not in rows[0]]
    if miss:
        raise ValueError(f"{path}：缺少列 {'、'.join(miss)}")
    out = []
    for i, r in enumerate(rows, start=2):
        try:
            n = int(str(r["新旧N"]).strip())
        except ValueError:
            raise ValueError(f"{path} 第 {i} 行：新旧N 不是 0—3 的整数")
        if n not in (0, 1, 2, 3):
            raise ValueError(f"{path} 第 {i} 行：新旧N 只能是 0—3")
        flag = lambda k: int(str(r.get(k) or "0").strip() or 0)  # noqa: E731
        minutes = str(r.get("预计分钟") or "").strip()
        out.append({
            "年份": str(r.get("年份", "")).strip(),
            "题位": r["题位"].strip(), "题号": r["题号"].strip(),
            "D": str(r.get("难度D") or "").strip(), "分钟": int(minutes) if minutes.isdigit() else 0,
            "N": n, "G": flag("G"), "O": flag("O"), "T": flag("T"),
        })
    return out


def parse_easy(items):
    easy = {}
    for it in items:
        if "=" not in it:
            raise ValueError(f"--easy 要写成 题位=难度档，现在是 {it}")
        slot, level = it.split("=", 1)
        easy[slot.strip()] = level.strip()
    return easy


def metrics(rows, a):
    short = [r for r in rows if r["题位"] == a.short]
    hard = [r for r in rows if r["题位"] in a.hard_slots]
    m = OrderedDict()
    m["简答原题话题"] = sum(1 for r in short if r["N"] == 0)
    for slot, level in a.easy.items():
        m[f"{slot}题位{level}"] = sum(1 for r in rows if r["题位"] == slot and r["D"] == level)
    m["锚点N≤1"] = sum(1 for r in hard if r["N"] <= 1)
    m["同族换外形N2"] = sum(1 for r in hard if r["N"] == 2)
    m["新方向N3"] = sum(1 for r in hard if r["N"] == 3)
    m["难点题"] = sum(1 for r in hard if r["N"] == 3 or r["G"] or r["O"])
    m["预计分钟"] = sum(r["分钟"] for r in hard)
    src = int(m["简答原题话题"] >= a.short_min)
    src += sum(int(m[f"{slot}题位{level}"] >= 1) for slot, level in a.easy.items())
    src += int(m["锚点N≤1"] >= a.anchor_min)
    m["送分来源"] = src
    return m


def gates(new_rows, m, a):
    out = []
    o = sum(r["O"] for r in new_rows)
    out.append(("超出考纲字面 O = 0", o == 0, f"O = {o}"))
    for slot in a.no_new_in:
        bad = [r["题号"] for r in new_rows if r["题位"] == slot and r["N"] == 3]
        out.append((f"{slot}题位不出新方向", not bad, "、".join(bad) or "无"))
    out.append((f"送分来源 ≥ {a.easy_min}", m["送分来源"] >= a.easy_min, str(m["送分来源"])))
    out.append((f"难点题 ≤ {a.hard_max}", m["难点题"] <= a.hard_max, str(m["难点题"])))
    return out


def render(past, new_rows, a, label):
    years = OrderedDict()
    for r in past:
        years.setdefault(r["年份"], []).append(r)
    per = OrderedDict((y, metrics(rs, a)) for y, rs in years.items())
    newm = metrics(new_rows, a)
    keys = list(newm.keys())
    lines = ["# 整卷难度统计（脚本生成，勿手改）", "",
             "| 卷 | " + " | ".join(keys) + " |", "|:--|" + "--:|" * len(keys)]
    for y, m in per.items():
        lines.append(f"| {y} | " + " | ".join(str(m[k]) for k in keys) + " |")
    lo = {k: min(m[k] for m in per.values()) for k in keys}
    me = {k: st.median(m[k] for m in per.values()) for k in keys}
    hi = {k: max(m[k] for m in per.values()) for k in keys}
    for name, d in (("真题最小", lo), ("真题中位", me), ("真题最大", hi)):
        lines.append(f"| **{name}** | " + " | ".join(f"{d[k]:g}" for k in keys) + " |")
    lines.append(f"| **{label}** | " + " | ".join(str(newm[k]) for k in keys) + " |")
    outside = [f"{k} = {newm[k]}（真题 {lo[k]:g}—{hi[k]:g}）" for k in keys if not lo[k] <= newm[k] <= hi[k]]
    lines += ["", "新卷落在真题范围外的指标：" + ("；".join(outside) if outside else "无"), ""]
    t = sum(r["T"] for r in new_rows)
    if t:
        lines += [f"另有陷阱型 {t} 道（只标注，不计入难点题）。", ""]
    g = gates(new_rows, newm, a)
    lines += ["## 硬门和整卷补偿", "", "| 项 | 结果 | 值 |", "|:--|:--|:--|"]
    lines += [f"| {name} | {'过' if ok else '不过'} | {val} |" for name, ok, val in g]
    return "\n".join(lines) + "\n", all(ok for _, ok, _ in g)


def main(argv=None):
    p = argparse.ArgumentParser(description="整卷难度统计：真题范围、新卷指标、硬门和整卷补偿")
    p.add_argument("past")
    p.add_argument("new")
    p.add_argument("-o", "--out")
    p.add_argument("--label", default="新卷")
    p.add_argument("--short", default="一")
    p.add_argument("--easy", action="append", default=[])
    p.add_argument("--hard-slots", default="二,三")
    p.add_argument("--no-new-in", default="二")
    p.add_argument("--short-min", type=int, default=2)
    p.add_argument("--anchor-min", type=int, default=2)
    p.add_argument("--easy-min", type=int, default=2)
    p.add_argument("--hard-max", type=int, default=3)
    a = p.parse_args(argv)
    try:
        a.easy = parse_easy(a.easy or ["二=D1", "三=D2"])
        a.hard_slots = [s for s in a.hard_slots.split(",") if s]
        a.no_new_in = [s for s in a.no_new_in.split(",") if s]
        past = read_rows(a.past, need_year=True)
        new_rows = read_rows(a.new, need_year=False)
    except (OSError, ValueError) as e:
        print(f"输入有错：{e}")
        return 2
    text, ok = render(past, new_rows, a, a.label)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
