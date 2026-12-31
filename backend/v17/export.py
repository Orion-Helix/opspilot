"""Generate de-identified public evidence tables. Do not emit source amounts or names."""
import csv
from pathlib import Path
from .inputs import ROOT,read,require

REPORT=ROOT/"reports/v17"
CATEGORIES=dict(new_gap="调整后新增差额",resolved="原差额已消失",residual="末次有差额",
                incomplete="末次记录不全",unilateral="原报不全且末次相符",matched="两次相符",
                arithmetic="算术异常",adjusted="调整后相符")
GAP=dict(match="相符",different="有差额",unknown="记录不全")


def export():
    REPORT.mkdir(parents=True,exist_ok=True)
    items=read("reconciliation.json")["items"]
    require(len(items)==281,"coverage")
    with (REPORT/"items.csv").open("x",encoding="utf-8-sig",newline="") as fp:
        w=csv.writer(fp)
        w.writerow("匿名索引 年度 原报 企业有调整 政府有调整 末次 分类".split())
        for item in items:
            w.writerow(["GY-"+item["ref"],item["year"],GAP[item["initial"]],
                        "是" if item["company_adjusted"] else "否","是" if item["agency_adjusted"] else "否",
                        GAP[item["final"]],CATEGORIES[item["result"]]])
    with (REPORT/"timing.csv").open("x",encoding="utf-8-sig",newline="") as fp:
        w=csv.writer(fp)
        w.writerow("回放场景 处理微秒 传递微秒 采集等待微秒 样本 可用 拒用 仅看远端时间提前采信 仅看远端时间漏采".split())
        for key,label in zip(("early","edge","wire","settlement"),("提前到达","恰好截止","传递迟到","结算迟到")):
            row=read("clock.json")["synthetic"][key]
            w.writerow([label,*(row[k] for k in
                ("operation_us","transit_us","wait_us","n","visible","rejected","naive_early","naive_missed"))])


if __name__=="__main__":
    export()
