# 数据来源与复验

## 公开数据

- [圭亚那 EITI 开放工作簿](https://eiti.gy/data-dissemination/gyeiti-open-data/)与[开放数据政策](https://eiti.gy/wp-content/uploads/2023/08/Guyana-Open-Data-Policy-1.pdf)。采用 2020、2021 财年已公开数据，去掉名称、税号、自由文本和逐项金额，转成差额状态。
- Marcis Kalnins，贡献者 Artis Rusins、Atis Elsts，[Clock Synchronization Accuracy over Mobile Networks](https://zenodo.org/records/14230741)，Zenodo v1，[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。统计示波器观测的可用性，提取 PTPd 软件校正值并进行设定时长回放。实际分析不解析网络报文。

[固定来源和文件摘要](backend/v17/inputs.py) · [年度工作簿解析](backend/v17/ledger.py) · [时钟计算](backend/v17/clocks.py)

仓库只保存年度项目的脱敏分类、时钟统计以及合成复核的汇总计数。工作簿与时钟样本相互独立。时钟实验的传递时长是设定值。原始数据请按来源方的适用条款获取和使用。

## 可选的从源复算

常规演示无需下载。需要核对来源时，在仓库根目录进入 backend，下面的第一条 Python 命令会从来源网站下载固定版本，先核验文件摘要再落盘，需约 93 MB 空间。

```sh
cd backend
python -m v17.inputs
python -m v17.ledger
python -m v17.clocks
```

已有归档时，计算程序逐字节比对输出。上游版本、摘要或复算结果不符时请检查输入，程序会停止。不同版本的数据需要重新建立版本记录。

## 复核演练

[合成器](backend/v16/synthetic.py)独立创建 20 个没有真实账户的虚构场景。每例包含四轮观察。单元测试验证超时、审批交接与撤销等行为。历史评测集没有随仓库分发。工作台展示的是离线合成测试计数，真实人工签核数为零。

## 获授权后的离线核验入口

[读取器](backend/v17/field.py)只接收独立授权渠道确认的只读清单及已脱敏的签名材料。本轮没有收到真实现场材料，未登记或访问任何生产主机。此接口本身不验证机构是否具有法律授权、机器是否真实隔离，或某人是否实际值班。清单摘要必须从可信渠道取得，并确认清单为当前有效版本。不要把源文件或私钥发到聊天中。

使用已安装的项目虚拟环境，在 `backend` 目录运行以下命令。路径和摘要均为示意。

```powershell
..\.venv\Scripts\python.exe -B -m v17.field <授权清单路径> <脱敏材料路径> --pin <独立取得的清单SHA256>
```

| 材料 | 字段和约束 |
|---|---|
| 授权清单 | `scope` 固定为 `redacted-settlement-readonly`。Unix 秒计的 `from` 与 `until`，左闭右开。匿名交易 `case`、最新发布序号 `latest`、规范化文档摘要 `head` |
| 采集授权 | `authorities` 下有 merchant、processor、issuer、archive、observer。包含经核实的物理主机代号 host、独立公钥 public、来源启动编号列表 boots，观察端用 boot。前四方各含 owner、path、mapping。观察端与原件存档必须来自不同登记主机 |
| 人员 | `staff` 按匿名账号登记 principal、role、shift、active、public。不同账号的同一人员必须映射为同一 principal。跨班交接在 `handoffs` 中列出原班次、新班次、争议编号三元组 |
| 签名包 | `doc` 含 version、header 和 rows。沿用 [V16 脱敏格式](backend/v16/engine.py)，每轮增加 shift。另有 sources 和 votes，按来源、轮次分别提供十六进制 Ed25519 签名。清单公钥也为十六进制原始字节 |
| 绑定范围 | 来源各签自己的证据投影，观察端签完整文档，复核人签当前复核事件、班次、交易和发布版本。规范化方式见 encoded、projection 和 vote。清单摘要按文件原始字节计算 |
| 输出 | 只返回复核过程和截止前的时间范围，不回写、不返回交易原件。原始输入不完整、签名不符、版本回退或授权失效时终止 |

清单上限 1 MiB，材料上限 8 MiB，每笔 1 至 128 轮。所有时间差以微秒记录。生成耗时区间指从请求到生成证据，只有在来源生成时点确实代表结算时才可解释为结算延迟。签名只能证明对应密钥签署了给定字节。必须在外部核实原件、授权清单的新鲜度、人员别名、物理主机和校准来源。

[模拟数据构造](backend/v17/exercise.py)仅为复核协议提供测试向量，临时私钥不落盘。[签名边界测试](backend/v17/boundary.py)独立执行，不得作为真实签核凭据使用。
