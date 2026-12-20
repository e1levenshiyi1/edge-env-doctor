"""把检查结果渲染成终端文本 / Markdown / JSON 可序列化结构。"""

from __future__ import annotations

from typing import List

from .checks import FAIL, PASS, SKIP, WARN, Result

_COLOR = {
    PASS: "\033[32m",  # 绿
    WARN: "\033[33m",  # 黄
    FAIL: "\033[31m",  # 红
    SKIP: "\033[90m",  # 灰
}
_RESET = "\033[0m"


def _display_width(text: str) -> int:
    """粗略计算显示宽度：中日韩全角字符按 2 列算。"""
    width = 0
    for ch in text:
        width += 2 if ord(ch) > 0x2E7F else 1
    return width


def _pad(text: str, width: int) -> str:
    return text + " " * max(0, width - _display_width(text))


def render_text(results: List[Result], hostname: str, version: str, use_color: bool = True) -> str:
    name_width = max([_display_width(r.name) for r in results] + [4]) + 2
    lines = [
        f"edge-env-doctor {version}  ·  主机 {hostname}",
        "-" * 64,
    ]
    for r in results:
        label = _pad(r.name, name_width)
        tag = r.status
        if use_color and tag in _COLOR:
            tag = f"{_COLOR[r.status]}{tag}{_RESET}"
        lines.append(f"{label}{tag:<4}  {r.detail}")
        if r.hint and r.status in (WARN, FAIL):
            lines.append(f"{' ' * name_width}      ↳ {r.hint}")
    counts = {s: sum(1 for r in results if r.status == s) for s in (PASS, WARN, FAIL, SKIP)}
    lines.append("-" * 64)
    lines.append(
        f"汇总：{counts[PASS]} PASS · {counts[WARN]} WARN · {counts[FAIL]} FAIL · {counts[SKIP]} SKIP"
    )
    return "\n".join(lines)


def _md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict) -> str:
    counts = report["summary"]
    lines = [
        "# 边缘 AI 设备环境自检报告",
        "",
        f"- 生成时间：{report['generated_at']}",
        f"- 主机名：`{report['hostname']}`",
        f"- 工具版本：edge-env-doctor {report['version']}",
        f"- 汇总：{counts[PASS]} PASS · {counts[WARN]} WARN · {counts[FAIL]} FAIL · {counts[SKIP]} SKIP",
        "",
        "| 检查项 | 状态 | 详情 | 处理建议 |",
        "| --- | --- | --- | --- |",
    ]
    for c in report["checks"]:
        lines.append(
            "| {name} | {status} | {detail} | {hint} |".format(
                name=_md_escape(c["name"]),
                status=c["status"],
                detail=_md_escape(c["detail"]),
                hint=_md_escape(c["hint"]) or "-",
            )
        )
    lines += [
        "",
        "> 由 edge-env-doctor 生成；PASS 通过，WARN 需确认，FAIL 需处理，SKIP 为不适用项。",
        "",
    ]
    return "\n".join(lines)
