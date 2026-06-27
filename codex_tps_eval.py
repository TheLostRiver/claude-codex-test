#!/usr/bin/env python3
"""用本地 codex 跑 5 个问题测量 codex 的 TPS（tokens per second）。

    python codex_tps_eval.py -m gpt-5.5 -r high
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time

from common.console import setup_console
from common.table import render_table, preview

# 统一的前缀：明确禁止读写文件 / 调用工具，要求把完整解答直接写进回答里。
PROMPT_PREFIX = (
    "不使用任何外部工具，也不要读取、创建或修改任何文件，直接在回答中给出完整、"
    "详细的解答（包含完整可运行代码、复杂度分析以及边界情况讨论）：\n\n"
)

# 5 个不同的问题：都偏 coding agent 场景，且解答需要较大的推理 + 输出 token 量，
# 但本身是“纯思考 + 纯输出”，不依赖文件系统或网络。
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


def run_codex(prompt: str, model: str | None, effort: str):
    # Windows 上 codex 多是 npm 安装的 codex.cmd 包装脚本，裸名字 CreateProcess 找
    # 不到（PATH 搜索只补 .exe），用 shutil.which 解析出带扩展名的完整路径再执行。
    exe = shutil.which("codex")
    if not exe:
        raise RuntimeError("找不到 codex 可执行文件，请确认已安装并加入 PATH。")

    cmd = [
        exe, "exec", "--json",
        "--skip-git-repo-check",
        "--ephemeral",
        "-s", "read-only",
        # 关闭 codex 的跨会话记忆（~/.codex/memories），避免历史记忆注入提示词、污染
        # 评测结果，保证不同机器/不同记忆状态下结果可复现。等价于 -c features.memories=false。
        "--disable", "memories",
        "-c", f"model_reasoning_effort={effort}",
    ]
    if model:
        cmd += ["-m", model]

    # 多行题目通过 stdin 传入：作为命令行参数时，经 cmd.exe/codex.cmd 包装后换行会被
    # 吞掉，而管道里的内容能完整保留。codex exec 在无位置参数且 stdin 非 TTY 时读 stdin。
    proc = subprocess.run(
        cmd,
        input=prompt,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "codex exec failed")

    # codex --json emits one JSON event per line. The final answer is the last
    # `agent_message` item; token usage (incl. reasoning) is in `turn.completed`.
    final_text = ""
    usage: dict = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("type") == "item.completed":
            item = event.get("item", {})
            if item.get("type") == "agent_message":
                final_text = item.get("text", final_text)
        elif event.get("type") == "turn.completed":
            usage = event.get("usage") or {}

    return (
        final_text,
        usage.get("input_tokens"),
        usage.get("output_tokens"),
        usage.get("reasoning_output_tokens"),
    )


def main() -> None:
    use_ansi = setup_console()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-m", "--model", help="Codex model name; omit for the local default.")
    parser.add_argument(
        "-r", "--reasoning-effort", default="medium",
        choices=["low", "medium", "high", "xhigh"],
    )
    args = parser.parse_args()

    headers = ["Run", "Question", "Answer", "In Tok", "Out Tok", "Reason Tok", "Time(s)", "TPS"]
    aligns = ["right", "left", "left", "right", "right", "right", "right", "right"]

    def run_one(index: int, question: str) -> tuple[list, float | None]:
        q_preview = preview(question, 24)
        try:
            start = time.perf_counter()
            text, in_tok, out_tok, rea_tok = run_codex(
                PROMPT_PREFIX + question, args.model, args.reasoning_effort)
            elapsed = time.perf_counter() - start
            tps = out_tok / elapsed if out_tok and elapsed > 0 else None
            return [index, q_preview, preview(text, 24), in_tok, out_tok, rea_tok,
                    f"{elapsed:.1f}", f"{tps:.1f}" if tps else "-"], tps
        except Exception as exc:
            return [index, q_preview, f"ERROR: {preview(str(exc))}", *["-"] * 5], None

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
