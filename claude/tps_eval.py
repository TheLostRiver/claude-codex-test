#!/usr/bin/env python3
"""用本地 Claude Code 跑 5 个问题测量 TPS（tokens per second）。

    python claude/tps_eval.py -m sonnet -r high
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
import json
import os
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

# 统一的前缀：明确禁止读写文件 / 调用工具，要求把完整解答直接写进回答里。
PROMPT_PREFIX = (
    "不使用任何外部工具，也不要读取、创建或修改任何文件，直接在回答中给出完整、"
    "详细的解答（包含完整可运行代码、复杂度分析以及边界情况讨论）：\n\n"
)

# 5 个不同的问题：都偏 coding agent 场景，且解答需要较大的推理 + 输出 token 量，
# 但本身是"纯思考 + 纯输出"，不依赖文件系统或网络。
QUESTIONS = [
    "用 Python 从零实现一个线程安全、支持 TTL 过期和 LRU 淘汰的内存缓存（不依赖第三方库）。"
    "要求：给出完整类实现、各操作的时间复杂度、并发安全性分析，以及过期与淘汰同时发生时的"
    "边界处理。",

    "用 Python 从零实现一个算术表达式求值器，支持 + - * /、括号、一元负号、幂运算 ** 以及"
    "形如 max(a, b)、sin(x) 的函数调用。要求：手写词法分析器、递归下降解析器（生成 AST）"
    "和求值器，给出完整代码、文法定义和针对运算符优先级/结合性的测试用例。",

    "用 Python 设计并实现一个限流器，同时给出令牌桶（token bucket）和滑动窗口日志"
    "（sliding window log）两种算法，支持按用户 ID 独立限流。要求：完整代码、并发安全性"
    "分析，以及两种算法在突发流量、内存占用、精确度上的取舍对比。",

    "用 Python 从零实现一个 JSON 解析器（禁止使用标准库 json 模块），手写递归下降解析器，"
    "支持对象、数组、带转义和 Unicode 的字符串、整数/浮点/科学计数法数字、true/false/null。"
    "要求：完整代码、清晰的错误定位（行列号）以及覆盖各种非法输入的测试。",

    "用 Python 实现一个基于有向图的任务调度器：支持依赖声明（DAG）、拓扑排序、循环依赖检测、"
    "可并行执行的批次划分、以及失败任务的指数退避重试。要求：完整代码、核心算法说明、"
    "复杂度分析，以及对存在环或重复依赖等异常情况的处理。",
]


def run_claude(prompt: str, model: str | None, effort: str):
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
        input=prompt,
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
    args = parser.parse_args()

    headers = ["Run", "Question", "Answer", "In Tok", "Out Tok", "Time(s)", "TPS", "Cost($)"]
    aligns = ["right", "left", "left", "right", "right", "right", "right", "right"]

    def run_one(index: int, question: str) -> tuple[list, float | None]:
        q_preview = preview(question, 24)
        try:
            start = time.perf_counter()
            text, in_tok, out_tok, cost, api_ms = run_claude(
                PROMPT_PREFIX + question, args.model, args.reasoning_effort)
            elapsed = time.perf_counter() - start
            tps = out_tok / elapsed if out_tok and elapsed > 0 else None
            cost_str = f"{cost:.4f}" if cost is not None else "-"
            return [index, q_preview, preview(text, 24), in_tok, out_tok,
                    f"{elapsed:.1f}", f"{tps:.1f}" if tps else "-", cost_str], tps
        except Exception as exc:
            return [index, q_preview, f"ERROR: {preview(str(exc), 24)}", *["-"] * 5], None

    # 逐个串行执行：完成一个立即打印该行结果。
    tasks = list(QUESTIONS)

    rows = []
    tps_values = []
    # 支持 ANSI 时保存表格起始位置，后续回到这里原地重绘；否则结束后一次性打印。
    if use_ansi:
        print("\033[s", end="", flush=True)
    for index, question in enumerate(tasks, start=1):
        row, tps = run_one(index, question)
        rows.append(row)
        if tps is not None:
            tps_values.append(tps)
        if use_ansi:
            # 恢复到表格起始位置，清除旧表格，再绘制累计结果。
            print("\033[u\033[J", end="")
            print(render_table(headers, rows, aligns), flush=True)
    if not use_ansi:
        print(render_table(headers, rows, aligns), flush=True)

    if tps_values:
        avg = sum(tps_values) / len(tps_values)
        print(f"\nMeasured {len(tps_values)}/{len(tasks)} runs  "
              f"avg TPS = {avg:.1f} tok/s")
    else:
        print(f"\nMeasured 0/{len(tasks)} runs")


if __name__ == "__main__":
    main()
