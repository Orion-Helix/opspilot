"""Generate offline, scoped reports. Never read a user-supplied path."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from html import escape
from io import StringIO
from pathlib import Path
from tempfile import mkdtemp
from string import Template

from .core import WORK, GROUPS, MEMBERS, PARTIES, LIMIT, select, workspace

FORMATS = {"html": "text/html", "csv": "text/csv", "md": "text/markdown"}
HEADER = ["项目代号", "年度", "原报", "调整方", "末次", "判断", "有注记或分类", "核对建议"]
TITLE = "年度对账核查报告"


def detail(row):
    ref, year, key, party, note = row
    g = GROUPS[key]
    return ["GY-" + ref, str(year), g["before"], PARTIES[party], g["after"], g["title"],
            "是" if note else "否", g["todo"]]


def render(data, scope, rows, fmt, stamp=None):
    when = stamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
    digest = data["digest"]
    counts = Counter(r[2] for r in rows)
    selected = [(key, g) for key, g in GROUPS.items() if counts[key]]
    metrics = [("核对项目", len(rows)), ("末次有差额", sum(counts[k] for k in MEMBERS["gap"])),
               ("末次相符", sum(counts[k] for k in MEMBERS["same"])), ("末次缺证", counts["incomplete"])]
    priority = sum(counts[k] for k in MEMBERS["priority"])
    summary = (f"优先核查 {priority} 项，含新增差额 {counts['new_gap']} 项和末次缺证 {counts['incomplete']} 项。"
               "优先项与末次分类重叠，不重复加总。")
    if fmt == "csv":
        buf = StringIO(newline="")
        out = csv.writer(buf)
        out.writerow(HEADER + ["判断依据", "筛选范围", "生成时间 UTC", "归档 SHA256", "适用范围"])
        for r in rows:
            out.writerow(detail(r) + [GROUPS[r[2]]["why"], scope, when, digest, LIMIT])
        return buf.getvalue().encode("utf-8-sig")
    if fmt == "md":
        lines = ["# OpsPilot V18 · " + TITLE, "", scope, "", "生成时间 " + when, "", "> " + LIMIT, "",
                 " · ".join(f"{k} {v}" for k, v in metrics), "", summary, "", "## 核对顺序", ""]
        for key, g in selected:
            lines.append(f"- **{g['title']}（{counts[key]} 项）** {g['why']}{g['todo']}")
        lines.extend(["", "## 脱敏项目明细", "", "| " + " | ".join(HEADER) + " |",
                      "|" + "---|" * len(HEADER)])
        lines.extend("| " + " | ".join(detail(r)) + " |" for r in rows)
        lines.extend(["", "V17 reconciliation.json · SHA256 " + digest, ""])
        return "\n".join(lines).encode("utf8")
    if fmt != "html":
        raise ValueError("unknown format")
    stats = "".join(f"<div>{k}<strong>{v}</strong></div>" for k, v in metrics)
    buttons = "".join(f'<button data-key="{key}">{g["title"]} · {counts[key]}</button>' for key, g in selected)
    cards = []
    for row in rows:
        ref, year, first, party, last, title, note, todo = detail(row)
        key = row[2]
        tag = ' class="hot"' if key in MEMBERS["priority"] else ""
        cards.append(f'<details data-key="{key}" data-id="{ref.lower()}"><summary><code>{ref}</code>'
                     f'<span>{year}</span><b{tag}>{title}</b><span>{first} → {party} → {last}</span></summary>'
                     f'<div>有注记或分类　{note}　·　{GROUPS[key]["why"]}<br><b>建议　</b>{todo}</div></details>')
    advice = "".join(f'<li><b>{g["title"]}（{counts[key]}）</b>{g["todo"]}</li>' for key, g in selected)
    template = Template(Path(__file__).with_name("report.html").read_text(encoding="utf8"))
    return template.substitute(scope=escape(scope), when=escape(when), limit=LIMIT, stats=stats,
                               summary=summary, buttons=buttons, rows="".join(cards), advice=advice,
                               digest=digest, count=len(rows), title=TITLE).encode("utf8")


def generate(year="all", focus="all", party="all", q="", folder=None):
    data = workspace()
    scope, rows = select(data, year, focus, party, q)
    now = datetime.now(timezone.utc)
    outputs = {k: render(data, scope, rows, k, now.isoformat(timespec="seconds")) for k in FORMATS}
    parent = folder or WORK / "reports"
    parent.mkdir(parents=True, exist_ok=True)
    dest = Path(mkdtemp(prefix=now.strftime("%Y%m%d-%H%M%S-"), dir=parent))
    for ext, blob in outputs.items():
        with (dest / ("report." + ext)).open("xb") as f:
            f.write(blob)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read-only annual report")
    for arg in ("year", "focus", "party", "q"):
        parser.add_argument("--" + arg, default="" if arg == "q" else "all")
    try:
        print(generate(**vars(parser.parse_args())))
    except (ValueError, LookupError, OSError):
        parser.exit(1, "No report. Verify archives, filter and local report directory.\n")
