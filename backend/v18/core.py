"""One verified snapshot and one set of interpretations for the desk and exports."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "backend/evaluation/v17"
WORK = ROOT / "data/v18"
PINS = {
    "reconciliation": "3394d923855015288ca7254ecb0452b9d18148badabaca91c1044e9c097adeca",
    "clock": "193b1c288a5e294daae7bf30a732d9c8032ec71e9bbc6647a8f30c7b0d1a57f6",
    "reviews": "62cb8024c7f251a86c0d806f446a4e8d6df93dd52c77a9da4a1b478186b4a133",
    "boundary": "288e24a3d24e8fa4b5cb4b7f0252d2ed5ac98a13043ffd95b20c9ccf610d8ccb",
}
PARTIES = {"none": "未见调整", "company": "企业调整", "agency": "政府调整", "both": "双方调整"}
STATES = {"match": "相符", "different": "有差额", "unknown": "记录不全"}
LIMIT = "仅核对圭亚那 EITI 公开年度项目汇总，不能据此判断单笔支付、责任归属或资金终态。现场尚未验收。"


def group(title, before, after, why, todo):
    return dict(title=title, before=STATES[before], after=STATES[after], why=why, todo=todo)


# Dict order is deliberate. Missing baselines must never be called persistent gaps.
GROUPS = {
    "new_gap": group("新增差额", "match", "different", "原报相符，调整后首次出现差额。调整方向仅用于定位核对材料。",
                     "先取调整方的原始凭据和更正版本，再与另一方核对项目范围、期间和计量单位。"),
    "incomplete": group("末次缺证", "unknown", "unknown", "末次仍缺对照记录，无法比较。空白不能按零值处理。",
                        "先补齐双方同年度、同项目的原件。补齐前保留未知，不计算差额。"),
    "residual": group("持续差额", "different", "different", "原报和末次都有差额，汇总数据无法说明两次差额是否来自同一原因。",
                      "逐项核对原报、调整记录及末次版本，按期间和币种拆分后复算。"),
    "missing_gap": group("原报缺证 · 末次有差额", "unknown", "different", "末次可见差额，原报缺少可比记录，无法确定差额何时出现。",
                         "先找回原报缺项及其来源，再核对末次双方的项目对应关系。"),
    "resolved": group("差额消失", "different", "match", "原报的差额在末次对照中消失，汇总相符无法证明交易已结算。",
                      "留存双方更正依据，抽查是否有不同明细互相抵消。"),
    "unilateral": group("原报缺证 · 末次相符", "unknown", "match", "末次相符，原报不具备完整的对照条件。",
                        "补查原报，核实后续补录范围，避免将其计入已消除的差额。"),
    "matched": group("两次相符", "match", "match", "两次汇总均相符，仍可能存在共同的映射错误或抵消。",
                     "按独立原件抽查明细与映射规则，保留版本和核对依据。"),
}
FOCUS = {"all": "全部项目", "priority": "优先核查", "gap": "末次有差额", "same": "末次相符",
         **{k: g["title"] for k, g in GROUPS.items()}}
MEMBERS = {"all": list(GROUPS), "priority": ["new_gap", "incomplete"],
           "gap": ["new_gap", "residual", "missing_gap"], "same": ["resolved", "unilateral", "matched"],
           **{k: [k] for k in GROUPS}}
TIMES = {"early": "提前到达", "edge": "恰好截止", "wire": "传递迟到", "settlement": "生成迟到"}


def verified(label):
    blob = (SOURCE / (label + ".json")).read_bytes()
    if hashlib.sha256(blob).hexdigest() != PINS[label]:
        raise ValueError("archive changed")
    return json.loads(blob)


def workspace():
    archive, clock, reviews, boundary = (verified(k) for k in PINS)
    rows, seen = [], set()
    for item in archive["items"]:
        ref, year, key = item["ref"], item["year"], item["result"]
        if key == "residual" and item["initial"] == "unknown":
            key = "missing_gap"
        g = GROUPS[key]
        if (not re.fullmatch("[0-9a-f]{16}", ref) or ref in seen or year not in (2020, 2021)
                or (g["before"], g["after"]) != (STATES[item["initial"]], STATES[item["final"]])):
            raise ValueError("invalid evidence")
        seen.add(ref)
        party = ("none", "company", "agency", "both")[item["company_adjusted"] + 2 * item["agency_adjusted"]]
        rows.append([ref, year, key, party, item["annotated"]])
    rows.sort(key=lambda r: (list(GROUPS).index(r[2]), -r[1], r[0]))
    timing = [dict(title=title, **clock["synthetic"][k]) for k, title in TIMES.items()]
    return dict(rows=rows, groups=GROUPS, focus=FOCUS, members=MEMBERS, parties=PARTIES,
                limit=LIMIT, digest=PINS["reconciliation"], timings=timing,
                samples=clock["ptpd"], excluded=clock["excluded"],
                review=dict(closed=reviews["closed"], reopened=reviews["reopened"],
                            blocked=sum(reviews["blocked"].values()), kinds=len(reviews["blocked"]),
                            live=reviews["live_reviews"], common=boundary["controls"]["all_four_wrong"]))


def select(data, year="all", focus="all", party="all", q=""):
    prefix = q.strip().lower().removeprefix("gy-")
    if (year not in ("all", "2020", "2021") or focus not in MEMBERS
            or (party != "all" and party not in PARTIES) or not re.fullmatch("[0-9a-f]{0,16}", prefix)
            or (q.strip() and not prefix)):
        raise ValueError("invalid selection")
    scope = " / ".join(["全部年度" if year == "all" else year + " 年", FOCUS[focus],
                        PARTIES.get(party, "全部调整方")] + (["GY-" + prefix] if prefix else []))
    rows = [r for r in data["rows"] if r[0].startswith(prefix) and r[2] in MEMBERS[focus]
            and (year == "all" or str(r[1]) == year) and (party == "all" or r[3] == party)]
    if not rows:
        raise LookupError("empty selection")
    return scope, rows
