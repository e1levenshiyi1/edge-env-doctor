"""命令行入口：python -m edge_env_doctor [选项]"""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional

from . import __version__
from .checks import Context, FAIL, build_report, run_all
from .render import render_markdown, render_text


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="edge-env-doctor",
        description="边缘 AI 设备（Jetson AGX Orin 等）环境自检：检查 JetPack / CUDA / cuDNN / TensorRT / DeepStream 等组件并生成报告。",
    )
    p.add_argument("--json", action="store_true", help="以 JSON 输出完整报告")
    p.add_argument("--report", metavar="FILE.md", help="把 Markdown 报告写入指定文件")
    p.add_argument("--strict", action="store_true", help="存在 FAIL 项时以退出码 1 结束")
    p.add_argument("--no-color", action="store_true", help="终端输出不使用颜色")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    ctx = Context()
    results = run_all(ctx)
    report = build_report(results, hostname=ctx.hostname)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        use_color = (not args.no_color) and sys.stdout.isatty()
        print(render_text(results, hostname=ctx.hostname, version=__version__, use_color=use_color))

    if args.report:
        try:
            with open(args.report, "w", encoding="utf-8") as f:
                f.write(render_markdown(report))
        except OSError as exc:
            print(f"写入报告失败：{exc}", file=sys.stderr)
            return 2
        if not args.json:
            print(f"Markdown 报告已写入：{args.report}")

    if args.strict and any(r.status == FAIL for r in results):
        return 1
    return 0
