# Claude Code 版本开发计划

## 目标

在保留现有 Codex 评测脚本的前提下，新增 Claude Code 版本的糖果题正确率测试和 TPS 吞吐量测试。同时抽取两套脚本的公共代码为 `common/` 模块，并将现有 Codex 脚本迁移到使用该模块。

## 最终目录结构

```
codex-candy-eval/
├── common/                     # 公共模块（新建）
│   ├── __init__.py
│   ├── console.py              # 终端设置、Windows ANSI 兼容
│   └── table.py                # 表格渲染、宽字符对齐、文本预览
├── claude/                     # Claude Code 评测脚本（新建）
│   ├── candy_eval.py           # 糖果题正确率测试
│   └── tps_eval.py             # TPS 吞吐量测试
├── codex_candy_eval.py         # 现有脚本（迁移到使用 common/）
├── codex_tps_eval.py           # 现有脚本（迁移到使用 common/）
├── README.md
└── example.png
```

## 公共模块拆分

### `common/console.py`

从两个现有脚本中提取完全相同的代码：

| 函数 | 来源行号 | 说明 |
|---|---|---|
| `char_width(char)` | candy:91, tps:109 | 终端字符显示宽度 |
| `display_width(text)` | candy:98, tps:116 | 字符串显示宽度 |
| `_enable_windows_ansi()` | candy:148, tps:166 | Windows VT100 处理 |
| `setup_console()` | candy:171, tps:189 | UTF-8 + ANSI 探测 |

### `common/table.py`

| 函数 | 来源行号 | 说明 |
|---|---|---|
| `pad(text, width, align)` | candy:102, tps:120 | 宽字符对齐补空格 |
| `render_table(headers, rows, aligns)` | candy:115, tps:133 | 表格渲染 |
| `preview(text, limit)` | candy:132, tps:150 | 文本截断预览（注意：两处默认 limit 不同，candy=40, tps=24，提取时参数化） |

`table.py` 会 import `common.console` 中的 `display_width` 和 `char_width`。

## Codex 脚本迁移

**改动范围**：仅修改 import，删除重复函数定义，功能和行为完全不变。

```python
# codex_candy_eval.py 迁移后的 import
from common.console import setup_console
from common.table import render_table, preview
```

删除两个脚本中各自定义的 `char_width`、`display_width`、`pad`、`render_table`、`preview`、`_enable_windows_ansi`、`setup_console`（约 80 行/脚本）。

`run_codex()` 和 `main()` 保留在原文件中不动。

## Claude Code 版本设计

### CLI 调用差异对比

| 维度 | Codex CLI | Claude Code CLI |
|---|---|---|
| 可执行文件 | `codex` | `claude` |
| 非交互模式 | `codex exec` | `claude -p` |
| JSON 输出 | `--json`（NDJSON 事件流） | `--output-format json`（单个 JSON 对象） |
| 模型指定 | `-m <model>` | `--model <model>` |
| 推理力度 | `-c model_reasoning_effort=<effort>` | `--effort <effort>` |
| 隔离环境 | `--ephemeral --disable memories` | `--bare --no-session-persistence` |
| 禁用工具 | `-s read-only` | `--tools ""` |
| 跳过 git 检查 | `--skip-git-repo-check` | `--bare` 已包含 |
| 限制回合 | 无（exec 天然单轮） | `--max-turns 1` |

### `claude/` 脚本 import 路径处理

`claude/` 下的脚本需要 import `common/` 模块，但 Python 默认不会把项目根目录加入 `sys.path`。
每个 `claude/*.py` 脚本顶部加入：

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
```

### `claude/candy_eval.py` — 命令构造

```python
def run_claude(model: str | None, effort: str):
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("找不到 claude 可执行文件，请确认已安装并加入 PATH。")

    cmd = [
        exe, "-p", "请回答以下问题",
        "--output-format", "json",
        "--bare",
        "--no-session-persistence",
        "--tools", "",          # 禁用所有工具，纯推理
        "--max-turns", "1",     # 单轮对话
        "--effort", effort,
    ]
    if model:
        cmd += ["--model", model]

    # 多行题目通过 stdin 传入，与 Codex 版同理：Windows 上 .cmd 包装脚本会吞掉
    # 命令行参数中的换行。claude -p 的 stdin 会作为附加上下文传给模型。
    proc = subprocess.run(cmd, input=CANDY_PROMPT,
                          capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    ...
```

### 输出解析差异

Codex 返回 **NDJSON 事件流**，需逐行解析找 `item.completed` 和 `turn.completed`。

Claude Code 返回 **单个 JSON 对象**，直接解析：

```python
result = json.loads(proc.stdout)
final_text = result.get("result", "")
usage = result.get("usage", {})
input_tokens = usage.get("input_tokens")
output_tokens = usage.get("output_tokens")
# Claude Code 目前不单独报告 reasoning tokens，该列显示 "-"
reasoning_tokens = None
# Claude Code 自带耗时统计（毫秒）
duration_ms = result.get("duration_ms")
```

### `claude/tps_eval.py`

与 candy_eval 的区别仅在于：
- 使用 5 道编程题而非糖果题（题目与 Codex 版完全相同）
- 不做正确率判分，只统计 TPS
- `preview()` 的 limit 默认为 24

### effort 级别差异

Codex 支持 `low/medium/high/xhigh`，Claude Code 支持 `low/medium/high/xhigh/max`。
Claude 版脚本的 argparse choices 需新增 `max`。

### 表头调整

由于 Claude Code 不报告 reasoning tokens，但提供 `duration_ms` 和 `total_cost_usd`，表头可调整为：

**candy_eval:**
```
Run | Claude | In Tok | Out Tok | Time(s) | TPS | Cost($) | OK
```

**tps_eval:**
```
Run | Question | Answer | In Tok | Out Tok | Time(s) | TPS | Cost($)
```

> 保留 Reason Tok 列但始终显示 "-" 也可以，保持与 Codex 版一致便于横向对比。这个可以后续讨论。

### 计时策略

Codex 版用 `time.perf_counter()` 外部计时。Claude Code 的 JSON 输出自带 `duration_ms`（总耗时）和 `duration_api_ms`（API 耗时）。

建议：**同时保留两种计时**。TPS 计算用 `duration_api_ms`（更准确反映模型速度，排除 CLI 启动开销），展示用外部计时的 `elapsed`（与 Codex 版口径一致）。

## 实施步骤

### Step 1：创建 `common/` 模块
1. 新建 `common/__init__.py`
2. 新建 `common/console.py`，提取 `char_width`、`display_width`、`_enable_windows_ansi`、`setup_console`
3. 新建 `common/table.py`，提取 `pad`、`render_table`、`preview`

### Step 2：迁移现有 Codex 脚本
1. 修改 `codex_candy_eval.py`：替换 import，删除重复函数
2. 修改 `codex_tps_eval.py`：替换 import，删除重复函数
3. 验证：确保迁移后行为完全不变（可手动 diff 检查 `run_codex` 和 `main` 未被修改）

### Step 3：开发 Claude Code 版本
1. 新建 `claude/candy_eval.py`：实现 `run_claude()`，复用 `common/` 模块
2. 新建 `claude/tps_eval.py`：实现 `run_claude()`，复用 `common/` 模块
3. 两个脚本的 `main()` 结构与 Codex 版保持一致

### Step 4：更新 README
1. 新增 Claude Code 版本的使用说明
2. 保留原有 Codex 版本说明

## 风险与待确认项

1. **reasoning tokens**：Claude Code 的 `--output-format json` 是否会返回 extended thinking 的 token 数？目前调研结果是 `usage` 中只有 `input_tokens` 和 `output_tokens`。若后续版本新增，代码已预留位置。

2. **stdin 语义差异**：Codex 的 stdin 直接作为提示词（无位置参数时读 stdin）。Claude Code 的 stdin 是附加上下文，`-p` 参数是指令。因此我们用 `-p "请回答以下问题"` 作为指令 + stdin 传入题目正文，模型会看到两者的组合。需确认这种方式下模型理解无误。

3. **`--tools ""`**：空字符串是否能正确禁用所有工具？文档写的是 `""`，如测试中发现问题可改用 `--disallowedTools "*"`。

4. **TPS 精度**：`duration_api_ms` 是否准确反映模型推理时间，还是包含了序列化等开销？建议初版先用外部计时，后续可对比两种计时的差异。
