"""告警通知：检查有失败时，把失败摘要推送到企业微信群机器人。

- 是什么：把「检查结果」变成一条 HTTP POST 消息，主动发到聊天软件群。
  这个模块只做两件事：① 把失败项拼成 markdown 文本；② 把文本发到 webhook。
- 为什么：监控的闭环是「发现 → 通知 → 处理」。日志、报告、退出码都等人主动去看，
  凌晨定时跑的任务出问题没人盯着终端，告警让问题主动来找你。
- 用在哪：dqm 检查发现 FAIL 时（或 --always-notify 指定），cli.py 调用 send_alert
  把失败摘要推到群；后续接 Airflow 定时调度，就是「定时扫 → 自动告警」的完整监控链路。

用法：
    from core.notifier import send_alert
    send_alert(url="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx",
               content="## 数据质量告警\\n...")
"""

import logging
from datetime import datetime

import requests

logger = logging.getLogger(__name__)

# 格式化告警文本时跳过的「元信息键」：它们描述这条结果本身（哪张表、哪条规则、哪一列），
# 不是检查出来的指标（如 null_count）。展示时只保留真正的指标键值对。
_IGNORE_KEYS = {"table", "rule", "passed", "column"}

# 默认超时（秒）：HTTP 请求最多等这么久，防止 webhook 地址不通时把整个检查卡死。
_DEFAULT_TIMEOUT = 10


def format_alert_message(failures: list[dict], timestamp: str | None = None) -> str:
    """把失败项列表拼成企业微信 markdown 告警文本。

    Args:
        failures: 失败项列表。每项是一个 dict，必须含 table（表名）、rule（规则名）、
            column（列名，表级规则为 None）三个键，其余键视为指标（如 null_count=2）。
        timestamp: 告警时间字符串；不传则用当前本地时间。参数化是为了测试时能传固定值，
            让断言结果确定，不随运行时间漂移。

    Returns:
        企业微信 markdown 文本。样例：
            ## ⚠️ 数据质量告警
            > 时间：2026-12-08 10:30:00

            共 2 项检查未通过：

            **TableA**（2 项）
            - `order_id` :: not_null（null_count=2, total_count=10）
            - `amount` :: range（out_of_range_count=3）
    """
    if timestamp is None:
        # astimezone() 补本地时区（满足 ruff DTZ 规则），strftime 只取到秒方便人读。
        timestamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        "## ⚠️ 数据质量告警",
        f"> 时间：{timestamp}",
        "",
        f"共 **{len(failures)}** 项检查未通过：",
        "",
    ]

    # 按表名分组，保持输入顺序（dict 自 3.7 起有序，setdefault 保证首次插入顺序）。
    by_table: dict[str, list[dict]] = {}
    for item in failures:
        by_table.setdefault(item["table"], []).append(item)

    for table, items in by_table.items():
        lines.append(f"**{table}**（{len(items)} 项）")
        for item in items:
            rule = item["rule"]
            column = item["column"] if item["column"] is not None else "table"
            # 和 cli.py 的 render_results 口径一致：跳过元信息键，只拼指标键值对。
            detail = ", ".join(
                f"{key}={value}" for key, value in item.items() if key not in _IGNORE_KEYS
            )
            line = f"- `{column}` :: {rule}"
            if detail:
                line += f"（{detail}）"
            lines.append(line)
        lines.append("")  # 每组表之间空一行

    return "\n".join(lines).rstrip() + "\n"


def build_wecom_payload(content: str) -> dict:
    """把 markdown 文本包成企业微信群机器人的消息体（JSON 结构）。

    企业微信机器人的 markdown 消息格式是固定的：
        {"msgtype": "markdown", "markdown": {"content": "..."}}
    后续加钉钉（title+text 字段不同）、飞书（msg_type+content 字段不同）时，
    各写一个 build_xxx_payload 函数即可，发送逻辑不用改。
    """
    return {"msgtype": "markdown", "markdown": {"content": content}}


def send_webhook(url: str, payload: dict, timeout: int = _DEFAULT_TIMEOUT) -> requests.Response:
    """发送 HTTP POST 到 webhook；响应非 2xx 时抛 requests.HTTPError。

    单独拆出来是为了测试方便：测试里 mock requests.post 就能拦截，
    不用真的联网，也不用造假 webhook 地址。
    """
    # json=payload 会自动把 dict 序列化成 JSON 并设好 Content-Type: application/json。
    response = requests.post(url, json=payload, timeout=timeout)
    # 企业微信返回 200 但业务失败时，错误码在 JSON 的 errcode 里；
    # 这里先按 HTTP 状态码判断，errcode 校验属进阶，暂不展开。
    response.raise_for_status()
    return response


def send_alert(url: str, content: str, timeout: int = _DEFAULT_TIMEOUT) -> bool:
    """发送一条告警：成功返回 True；失败记 ERROR 日志并返回 False，绝不向上抛异常。

    告警是「旁路」——通知发不出去不能把主检查流程搞挂、也不能改退出码。
    所以所有 requests 异常都在这里兜住，只留日志供事后排查。
    """
    payload = build_wecom_payload(content)
    try:
        send_webhook(url, payload, timeout)
    except requests.RequestException as exc:
        # requests.RequestException 是所有 requests 异常的基类（连接失败/超时/HTTPError 都算），
        # 一个 except 全覆盖，避免漏接。
        logger.error("failed to send alert to webhook %s: %s", url, exc)
        return False
    logger.info("alert sent to webhook %s (%d chars)", url, len(content))
    return True
