"""Load quality rules from YAML config files."""

# 把rules.yaml 里的规则加载到 Python 里，变成字典套字典套列表的结构。
import logging
from pathlib import Path

import yaml

# 模块级 logger；__name__ 此时是 "core.config_loader"，会传播到 core 顶层 logger。
logger = logging.getLogger(__name__)


def load_rules(path: str | Path) -> dict:
    # :后是类型注解
    """Load quality rules from a YAML file.

    Args:
        path: Path to the YAML rules file.

    Returns:
        A dict with rule definitions, e.g.
        {"tables": {"TableA": {"columns": {...}, "checks": [...]}}}
    """
    # 上面的是文档字符串，用三引号 """...""" 括起来
    # 它紧跟在函数定义之后，用于说明函数的功能、参数和返回值。
    # docstring 是函数对象的一个属性（__doc__），可以被程序读取、用于自动生成文档或交互式帮助
    # 从 YAML 文件加载质量规则
    # Args:：描述参数 path 的含义。
    # Returns:：描述返回值，并给出示例结
    logger.debug("loading rules from %s", path)
    with open(path, encoding="utf-8") as f:
        config = yaml.safe_load(f)  # safe_load 返回一个 dict
    # 数一下配置里定义了几张表，确认规则文件正常加载
    table_count = len(config.get("tables", {})) if isinstance(config, dict) else 0
    logger.info("rules loaded: %d table(s) defined", table_count)
    return config
    # 调用 yaml.safe_load 解析文件内容（安全的 YAML 加载，避免执行任意代码），并将解析后的 Python 对象（这里是字典）作为函数返回值返回


def load_settings(path: str | Path) -> dict:
    """加载运行时设置文件（settings.yaml）；文件不存在或为空时返回空 dict。

    - 是什么：和 load_rules 一样读 YAML，但读的是「运行时偏好」（日志级别、报告、告警），
      不是「数据质量规则」。
    - 为什么：把「配置一次、长期不变」的参数从命令行搬到文件，命令就退回只剩 2 个必填；
      文件缺失时不报错、返回空 dict，让调用方自然走内置默认值，settings 变成可选的。
    - 用在哪：core/cli.py 的 main() 开头加载；命令行参数没显式传时，从这里取默认值。

    Args:
        path: settings.yaml 文件路径。

    Returns:
        dict，如 {"log_level": "INFO", "report": "json"}；文件不存在时返回 {}。
    """
    path = Path(path)
    if not path.exists():
        logger.debug("settings file not found: %s (built-in defaults apply)", path)
        return {}
    with open(path, encoding="utf-8") as f:
        settings = yaml.safe_load(f) or {}
    if not isinstance(settings, dict):
        # YAML 内容可能是列表等其他类型，防御性兜底：忽略并走内置默认，而不是崩溃。
        logger.warning("settings file is not a mapping, ignoring: %s", path)
        return {}
    return settings
