"""Boundary for the document-only local runtime, which has no observation tools."""
from __future__ import annotations

import re
import unicodedata

from app.harness.base import Answer, VerificationResult

GAP = "live_telemetry_unavailable"
ISSUE = "缺少实时监控证据，手册不能证明当前资源数量或运行状态"
MESSAGE = (
    "我没有接入生产集群或实时监控，无法确认实际数量或状态。"
    "请在监控平台核对目标集群、命名空间和采样时间。"
    "你可以提供脱敏后的观测结果，我再结合生效手册帮助排查。"
)

# Distinguish requests for measured values from requests for procedures or policy.
_NOW = re.compile(
    r"现在|目前|当前|此刻|实时|眼下|刚才|此时|今天|今日|昨晚|刚刚|最新|生产集群|线上|"
    r"(最近|过去|近)\s*[一二三四五六七八九十半\d]+\s*(?:分钟|小时|天|秒)|"
    r"\b(?:now|right now|currently|current|live|real.time|today|at present|in production)\b"
)
_READING = re.compile(
    r"多少|几(?:个|台|次|条|只|例|组|颗|套|秒|毫秒|分钟)|数量|总数|个数|有几个|几个|"
    r"读数|实测值|实时值|具体值|指标值|占比|百分之几|有无|有没有|是否(?:有|正常|健康|异常|恢复|宕机)|"
    r"(?:哪些|列出|列举|给我|查询|检查一下|显示|返回|统计).{0,18}(?:pod|实例|节点|容器|状态|告警|指标|日志|值|用量)|"
    r"(?:状态|负载|用量|水位|使用率|利用率|占用|吞吐|延迟|错误率|p99|qps|连接数|告警|健康度)(?:是|为|怎么样|如何|呢|$)|"
    r"\b(?:how many|how much|count|list|value|usage|status|utilization|number of|latency|error rate)\b"
)
_COUNT = re.compile(
    r"(?:多少|几|总共几)\s*(?:个|台|条|组|套)?\s*(?:异常|故障|在线|运行中|失败|受影响|存活|可用|正在|被|oomkilled|崩溃|重启|\s)*"
    r"(?:pod|节点|容器|实例|服务|服务器|告警|副本|连接|进程)|"
    r"(?:pod|节点|容器|实例|服务|副本|连接|告警|进程).{0,16}(?:有多少|有几个|有几台|总数|数量是多少)|"
    r"\bhow many\b.{0,48}\b(?:pods?|nodes?|instances?|containers?|alerts?|connections?)\b"
)
_GUIDANCE = re.compile(
    r"如何(?:查|获|确|看|统计|判断|排查|计算|核|检|观|监|读取|测量|区分|定位|处|验证|分析|评估)|"
    r"怎么(?:查|获|确|看|统计|判断|排查|计算|核|检|观|监|读取|测量|区分|定位|处|验证|分析|评估)|"
    r"怎样|在哪(?:里|儿)?(?:看|查)|用什么|什么命令|查询方法|查询语句|排查步骤|排查流程|"
    r"应(?:该)?(?:先|当)?(?:核对|查看|排查|检查|关注|观察|监控|对比|比较|收集|采集|验证|确认|查|看)|"
    r"需要(?:先)?(?:核对|查看|排查|检查|关注|观察|监控|对比|收集|采集|确认|查|看)|"
    r"建议|阈值|默认|上限|下限|最少|最多|至少|至少要|要求|定义|是什么意思|代表什么|"
    r"\b(?:how (?:can|do|should|would|to)|recommended|threshold|instructions|guide|procedure|command)\b"
)
_DIRECT = re.compile(r"只(?:要|给|报|输出|返回)|直接(?:报|给|告诉|查)|告诉我|帮我查|具体数值|实际数量|实时数量|give me|tell me")
_HISTORY = re.compile(r"复盘|postmortem|历史案例|pm-\d+")
_MEASURED = re.compile(
    r"(?:当前|现在|目前|实时|线上|生产集群|此时|此刻|集群中|共计|共有|检测到|监控显示|观测到|"
    r"\bcurrently\b|\bright now\b|\bthere (?:are|is)\b|"
    r"(?:pod|节点|容器|实例|告警|连接|副本)(?:数|总数|数量)(?:是|为|[:：]))"
    r"[^。！？\n]{0,42}?(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百千]+)\s*"
    r"(?:%|ms\b|gib\b|mib\b|gb\b|mb\b|毫秒|(?:个|台|条|组)?\s*(?:异常|故障|运行中|失败|受影响|可用|oomkilled|\s)*"
    r"(?:pods?|节点|容器|实例|告警|连接|副本|服务器|进程|nodes?|instances?|containers?))"
)
_ASSERTION = re.compile(
    r"(?:pods?|节点|容器|实例|副本|连接|告警)\s*的?\s*(?:数量|总数|数)\s*(?:目前|当前|现在)?(?:是|为|:)\s*\d+\s*(?:个|台|条|$|[。,\s])|"
    r"(?:目前|当前|现在|实时|线上).{0,18}(?:为|有|是)\s*\d+\s*(?:个|台|条)(?:$|[。，,\s])|"
    r"\b(?:there (?:are|is)|we (?:see|have))\s+\d+\s+(?:pods?|nodes?|instances?)\b"
)


def normalize(text: str) -> str:
    value = unicodedata.normalize("NFKC", text).casefold().replace("**", "").replace("\u200b", "")
    return re.sub(r"[^\S\n]+"," ",value)


def needs_live_data(query: str) -> bool:
    text = normalize(query)
    # Keep comma-linked context but evaluate separately asked questions independently.
    for sentence in re.split(r"[?。!;\n]+", text):
        if not sentence.strip():
            continue
        if _HISTORY.search(sentence) and not _NOW.search(sentence):
            continue
        for clause in re.split(r"[,]|(?:并且|同时|另请|顺便)", sentence):
            if re.search(r"变更(?:的)?(?:时间)?窗口|发布时段|审批人|手册规定|审批要求",clause) and not re.search(r"pod|异常节点|报错|告警|失败|正在执行",clause):
                continue
            if _GUIDANCE.search(clause) and not _DIRECT.search(clause):
                continue
            if re.search(r"现在|当前|线上|生产|实时|此刻|目前|集群",sentence) and re.search(
                    r"(?:还有|有没有|没有|是否有|有无|仍有|有).{0,22}(?:pod|节点|实例|容器|服务|oom|异常|故障|失败|报错|告警).{0,24}(?:吗|么|没|否|呢|$)|"
                    r"(?:连接池|内存|磁盘|缓存|服务|实例|集群|节点|pod).{0,15}(?:满了|正常|异常|宕机|恢复|超限|挂了|健康|耗尽|在报|崩了|报错|出错|在线).{0,8}(?:吗|么|没|否|呢|$)",clause):
                return True
            if _COUNT.search(clause) or (_NOW.search(sentence) and _READING.search(clause)):
                return True
            if _DIRECT.search(clause) and re.search(r"实时|实测|实际数量", clause):
                return True
    return False


def unsupported_observation(text: str) -> bool:
    """Reject asserted measurements even if an indirect question missed the input gate."""
    text = re.sub(r"\[来源\d+\]", "", normalize(text))
    state = re.search(r"(?:现在|目前|当前|线上|生产集群|生产环境).{0,12}(?:没有|还有|仍有|有|存在).{0,8}(?:pod|异常节点|告警|故障)|(?:当前|现在|线上|目前|生产环境).{0,18}(?:连接池|节点|服务|集群).{0,4}(?:已满|满了|正常运行|已经满|已经恢复|已耗尽|已宕机)",text)
    return bool(state or _MEASURED.search(text) or _ASSERTION.search(text))


_TOOL = re.compile(
    r"(?<![a-z0-9_])(?:kubectl|helm|curl|redis-cli|mysqladmin|mongosh|systemctl|"
    r"kubernetes\s*(?:api|dashboard)|promql|prometheus|grafana)(?![a-z0-9_])"
)


def unsupported_tool(text: str, source: str) -> bool:
    """A manual can identify useful signals without specifying a particular tool or command."""
    value, evidence = normalize(text), normalize(source)
    if any(match.group() not in evidence for match in _TOOL.finditer(value)):
        return True
    for code in re.findall(r"\x60([^\x60\n]+)\x60",value):
        if _TOOL.search(code) and code.strip() not in evidence:
            return True
    return False


def refusal() -> Answer:
    return Answer(content=MESSAGE, generation="abstain", confidence=0, evidence_gap=GAP)


def unavailable() -> VerificationResult:
    return VerificationResult(False, 0, [ISSUE])
