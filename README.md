# OpsPilot · 运维知识检索与故障诊断

**刚发布的服务开始报 HTTP 502，先查网关还是上游应用？** 从[这份排障手册](runbook_files/network/http-502-gateway.md)出发，可以跟着一次查询，查看系统如何检索相关段落、核对引用，以及在证据不足时保留疑点。

| 诊断步骤 | 关键实现 |
| --- | --- |
| 确定检索范围 | [识别服务域](backend/app/harness/agents/intent_agent.py)，[改写查询](backend/app/harness/agents/query_rewriter.py)，把用户描述的症状和手册中的术语对应起来。 |
| 找到排查依据 | [混合检索](backend/app/retrieval/hybrid.py)分别用 BM25 和向量召回，按片段 ID 去重，用 RRF 融合排名，再对候选片段[重排](backend/app/retrieval/reranker.py)。 |
| 核对诊断结论 | [生成带引用的回答](backend/app/harness/agents/answer_agent.py)，[检查引用和原文](backend/app/harness/agents/verifier_agent.py)。例如，网关返回 502 时，还要对照上游错误日志和发布记录才能判断故障位置。 |
| 复查事件链 | [诊断器](backend/v13/diagnose.py)按 trace、key 和 span 关联调用记录与服务事件，分别检查请求是否发出、服务是否收到、执行是否结束。 |

[智能体编排](backend/app/harness/orchestrator.py) · [检索评测代码](backend/app/retrieval/arena.py) · [运维手册](runbook_files/) · [Agent 服务](services/pi-agent/src/)

上述模块来自不同阶段的故障分诊与事件诊断实验。检索评测脚本所需的 `cards.psv` 未随仓库发布。

当前可直接体验的 **V18 只读工作台** 关闭了对话和通用写入接口，使用规则核对多来源记录，离线生成报告，无需模型 API。

## V18 演示 · 从 281 项记录中找出 6 项优先复核对象

**一份对账记录从相符变为有差额，先查哪一方的材料？** OpsPilot 把原报、调整记录和末次结果放在同一条核查路径上。工作台给出待查材料和判断依据，不能据此确认单笔支付、判定责任或执行交易。

[五步演示](reports/v18/demo.html) · [优先清单](reports/v18/priority.html) · [工作台操作](backend/v18/README.md) · [数据与复验](DATA.md)

下载仓库并解压，在浏览器中打开 `reports/v18/demo.html`，使用左右方向键翻页。页面无需联网或登录。切换到第二步，可以看到缺失记录如何保留为“未知”。最后一步可下载独立的核查清单。

| 年度项目状态 | 项数 | 排查依据 |
| --- | ---: | --- |
| 末次有差额 | 227 | 原先相符 4 项、两次均有差额 108 项、缺少可比原报 115 项 |
| 末次相符 | 52 | 差额消失 15 项、原报缺证 12 项、两次相符 25 项 |
| 末次仍缺证 | 2 | 尚不能比较，需要补齐双方记录 |

共 281 项，覆盖 2020 和 2021 两个财年。**优先清单的 6 项**取自上表的 4 个新增差额与 2 个末次缺证，不能再加到总数里。

## 离线运行

使用 Python 3.12 或更高版本，在项目根目录执行以下命令。生成报告只用标准库，每次运行会创建独立目录，输出 HTML、CSV 和 Markdown。

```sh
cd backend
python -m v18.report --focus priority
python -m v18.report --year 2021 --focus new_gap
python -m v18.samples
```

在同一目录中，使用独立的 Python 环境运行单元测试。测试用例在内存中构造虚构事件，签名密钥仅存在于测试进程。

```sh
python -m pip install "cryptography>=40"
python -m unittest v17.test_v17 v18.test_v18
python -m v17.exercise
python -m v17.boundary
```

## 从源数据到报告

1. [工作簿解析](backend/v17/ledger.py)检查年度汇总、空白项和调整方向，保留脱敏项目代号。[时钟回放](backend/v17/clocks.py)单独比较生成时间与传递时间。
2. [核查逻辑](backend/v18/core.py)验证四份归档的摘要，按调整前后的可比性分组。缺少原报的差额不会落入“持续差额”。
3. [复核协议](backend/v17/field.py)检查证据归属、时效与跨班交接。[合成场景](backend/v16/synthetic.py)覆盖关闭、撤销、重开和多方共同出错等情况。签名有效仍需核查原件是否独立。
4. [FastAPI](backend/v18/api.py)限制业务端点与可见字段。[前端](web/src/components/PilotDesk.tsx)在内存中筛选和分页。[报告生成器](backend/v18/report.py)复用相同筛选规则，导出所有匹配项。

## 本地交互版

Windows 下运行 `Start-OpsPilot-V18-Trial.cmd`，首次启动需联网安装 Python 与 Node.js 依赖，建议 Python 3.14 和 Node.js 24。访问 <http://127.0.0.1:8819/>，选择工程师演示身份。用 `Stop-OpsPilot-V18-Trial.cmd` 结束。该服务仅供本机演示，请勿转发端口。

本仓库提供公开年度汇总的脱敏派生结果、合成测试和源码。未包含原始工作簿、历史留出集、私有日志、模型权重或生产连接配置。现场核验尚未完成。
