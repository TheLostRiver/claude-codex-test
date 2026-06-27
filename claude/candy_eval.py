#!/usr/bin/env python3
"""用本地 Claude Code CLI 测试糖果问题，统计 tokens 并判分。
    python claude/candy_eval.py -m sonnet -r high -n 5
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import json
import os
import re
import shutil
import subprocess
import time

from common.console import setup_console
from common.table import render_table, preview


def _find_claude_exe() -> str:
    """按优先级查找 Claude Code CLI 可执行文件：
    1. 环境变量 CLAUDE_CLI（用户显式指定）
    2. claude（官方 CLI）
    3. cli（第三方兼容 CLI）
    """
    env = os.environ.get("CLAUDE_CLI")
    if env:
        exe = shutil.which(env)
        if exe:
            return exe
        raise RuntimeError(f"CLAUDE_CLI={env}，但在 PATH 中找不到该可执行文件。")
    for name in ("claude", "cli"):
        exe = shutil.which(name)
        if exe:
            return exe
    raise RuntimeError("找不到 claude 或 cli 可执行文件，请确认已安装并加入 PATH，"
                       "或设置环境变量 CLAUDE_CLI 指定命令名。")

CANDY_PROMPT = """不使用任何外部工具回答以下问题：

在一个黑色的袋子里放有三种口味的糖果，每种糖果有两种不同的形状（圆形和五角星形，不同的形状靠手感可以分辨）。现已知不同口味的糖和不同形状的数量统计如下表。参赛者需要在活动前决定摸出的糖果数目，那么，最少取出多少个糖果才能保证手中同时拥有不同形状的苹果味和桃子味的糖？（同时手中有圆形苹果味匹配五角星桃子味糖果，或者有圆形桃子味匹配五角星苹果味糖果都满足要求）

        苹果味  桃子味  西瓜味
圆形       7      9      8
五角星形   7      6      4
"""

# 正确答案为 21：只要回答中出现独立的 "21"（前后非数字）即判为正确。
ANSWER_PATTERN = re.compile(r"(?<!\d)21(?!\d)")


def run_claude(model: str | None, effort: str):
    exe = _find_claude_exe()

    cmd = [
        exe, "-p", "请回答以下问题",
        "--output-format", "json",
        "--bare",
        "--no-session-persistence",
        "--tools", "",
        "--max-turns", "1",
        "--effort", effort,
    ]
    if model:
        cmd += ["--model", model]

    # 多行题目通过 stdin 传入，与 Codex 版同理：Windows 上 .cmd 包装脚本会吞掉
    # 命令行参数中的换行。claude -p 的 stdin 会作为附加上下文传给模型。
    proc = subprocess.run(
        cmd,
        input=CANDY_PROMPT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "claude exec failed")

    # claude -p --output-format json 返回单个 JSON 对象。
    result = json.loads(proc.stdout)
    if result.get("is_error"):
        raise RuntimeError(result.get("result", "unknown error"))

    final_text = result.get("result", "")
    usage = result.get("usage") or {}
    cost = result.get("total_cost_usd")
    duration_api_ms = result.get("duration_api_ms")

    return (
        final_text,
        usage.get("input_tokens"),
        usage.get("output_tokens"),
        cost,
        duration_api_ms,
    )


def main() -> None:
    use_ansi = setup_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-m", "--model", help="Claude model name; omit for the local default.")
    parser.add_argument(
        "-r", "--reasoning-effort", default="medium",
        choices=["low", "medium", "high", "xhigh", "max"],
    )
    parser.add_argument("-n", "--tests", type=int, default=1)
    args = parser.parse_args()

    headers = ["Run", "Claude", "In Tok", "Out Tok", "Time(s)", "TPS", "Cost($)", "OK"]
    aligns = ["right", "left", "right", "right", "right", "right", "right", "center"]

    def run_one(index: int) -> tuple[list, bool | None]:
        try:
            start = time.perf_counter()
            text, in_tok, out_tok, cost, api_ms = run_claude(
                args.model, args.reasoning_effort)
            elapsed = time.perf_counter() - start
            tps = out_tok / elapsed if out_tok and elapsed > 0 else None
            ok = bool(ANSWER_PATTERN.search(text))
            cost_str = f"{cost:.4f}" if cost is not None else "-"
            return [index, preview(text), in_tok, out_tok, f"{elapsed:.1f}",
                    f"{tps:.1f}" if tps else "-", cost_str,
                    "✓" if ok else "✗"], ok
        except Exception as exc:
            return [index, f"ERROR: {preview(str(exc))}", *["-"] * 6], None

    # 串行执行：逐个请求，完成一个立即打印该行结果。
    rows = []
    graded = []
    # 支持 ANSI 时保存表格起始位置，后续回到这里原地重绘；否则结束后一次性打印。
    if use_ansi:
        print("\033[s", end="", flush=True)
    for index in range(1, args.tests + 1):
        row, ok = run_one(index)
        rows.append(row)
        if ok is not None:
            graded.append(ok)
        if use_ansi:
            # 恢复到表格起始位置，清除旧表格，再绘制累计结果。
            print("\033[u\033[J", end="")
            print(render_table(headers, rows, aligns), flush=True)
    if not use_ansi:
        print(render_table(headers, rows, aligns), flush=True)

    correct = sum(graded)
    print(f"\nGraded {len(graded)}/{args.tests}  correct={correct}  "
          f"accuracy={correct / len(graded) * 100:.1f}%"
          if graded else f"\nGraded 0/{args.tests}")


if __name__ == "__main__":
    main()
