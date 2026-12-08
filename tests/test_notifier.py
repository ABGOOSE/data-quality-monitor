"""Tests for core/notifier（告警通知模块）。"""

import logging
from unittest.mock import patch

import requests

from core.notifier import (
    build_wecom_payload,
    format_alert_message,
    send_alert,
    send_webhook,
)


def _failure(table="TableA", rule="not_null", column="order_id", **metrics):
    """构造一个失败项 dict，测试里少写重复字段；其余键作为指标（null_count 等）。"""
    item = {"table": table, "rule": rule, "column": column}
    item.update(metrics)
    return item


# ---------- format_alert_message ----------


def test_format_alert_message_empty():
    """空失败列表：仍返回标题和 '共 0 项'，不崩溃。"""
    msg = format_alert_message([], timestamp="2026-12-08 10:30:00")
    assert "数据质量告警" in msg
    assert "共 **0** 项" in msg


def test_format_alert_message_single_failure():
    """单个列级失败：包含时间、表名、列名、规则、指标明细。"""
    failures = [_failure(null_count=2, total_count=10)]
    msg = format_alert_message(failures, timestamp="2026-12-08 10:30:00")

    assert "时间：2026-12-08 10:30:00" in msg
    assert "共 **1** 项" in msg
    assert "**TableA**" in msg
    assert "`order_id` :: not_null" in msg
    assert "null_count=2" in msg


def test_format_alert_message_table_level_rule():
    """表级规则（column=None）：目标列显示为 'table' 而非 None。"""
    failures = [_failure(rule="row_count", column=None, row_count=0, min_rows=1)]
    msg = format_alert_message(failures, timestamp="2026-12-08 10:30:00")
    assert "`table` :: row_count" in msg


def test_format_alert_message_groups_by_table():
    """多表失败：按表名分组，各自统计条数。"""
    failures = [
        _failure(table="TableA"),
        _failure(table="TableA", rule="range", column="amount"),
        _failure(table="TableB", rule="unique", column="id"),
    ]
    msg = format_alert_message(failures, timestamp="2026-12-08 10:30:00")

    assert "**TableA**（2 项）" in msg
    assert "**TableB**（1 项）" in msg


def test_format_alert_message_skips_meta_keys():
    """元信息键（table/rule/passed/column）不进指标明细。"""
    failures = [_failure(passed=False, null_count=2)]
    msg = format_alert_message(failures, timestamp="2026-12-08 10:30:00")
    assert "passed=False" not in msg
    assert "null_count=2" in msg


# ---------- build_wecom_payload ----------


def test_build_wecom_payload():
    """企业微信 markdown 消息体结构正确。"""
    assert build_wecom_payload("hello") == {
        "msgtype": "markdown",
        "markdown": {"content": "hello"},
    }


# ---------- send_webhook ----------


def test_send_webhook_posts_json_payload():
    """send_webhook 用 requests.post 发 JSON，超时透传调用方给的 timeout。"""
    payload = {"msgtype": "markdown", "markdown": {"content": "hi"}}
    with patch("core.notifier.requests.post") as mock_post:
        # Mock 对象的 raise_for_status 默认返回另一个 Mock，不抛异常，即模拟 2xx。
        resp = send_webhook("http://example.test/hook", payload, timeout=5)

    mock_post.assert_called_once_with("http://example.test/hook", json=payload, timeout=5)
    mock_post.return_value.raise_for_status.assert_called_once()
    assert resp is mock_post.return_value


# ---------- send_alert ----------


def test_send_alert_success_returns_true():
    """发送成功：返回 True，并调用 send_webhook 一次。"""
    with patch("core.notifier.send_webhook") as mock_send:
        ok = send_alert("http://example.test/hook", "hello")

    assert ok is True
    mock_send.assert_called_once()


def test_send_alert_failure_returns_false_and_logs(caplog):
    """发送失败（如超时）：返回 False、不向上抛异常，并记一条 ERROR 日志。"""
    with (
        patch("core.notifier.send_webhook", side_effect=requests.Timeout("boom")),
        caplog.at_level(logging.ERROR, logger="core"),
    ):
        ok = send_alert("http://example.test/hook", "hello")

    assert ok is False
    assert any("failed to send alert" in record.message for record in caplog.records)
