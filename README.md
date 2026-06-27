# Codex / Claude Code 降智测试

用本地 CLI 批量测试一道糖果数学题（抽屉原理），统计 tokens、TPS 与正确率。

支持 [Codex CLI](https://github.com/openai/codex) 和 [Claude Code CLI](https://github.com/anthropics/claude-code)（含第三方兼容 CLI）两套工具。

![example](./example.png)

## 前置条件

- Python 3.10+（无第三方依赖）
- 已安装并登录以下任一 CLI：
  - [Codex CLI](https://github.com/openai/codex)：`npm install -g @openai/codex`
  - [Claude Code CLI](https://github.com/anthropics/claude-code)：`npm install -g @anthropic-ai/claude-code`

## 项目结构

```
├── common/                  # 公共模块（终端、表格渲染）
│   ├── console.py
│   └── table.py
├── claude/                  # Claude Code 版评测脚本
│   ├── candy_eval.py        # 糖果题正确率测试
│   └── tps_eval.py          # TPS 吞吐量测试
├── codex_candy_eval.py      # Codex 版糖果题正确率测试
└── codex_tps_eval.py        # Codex 版 TPS 吞吐量测试
```

## 测试说明

项目包含两类测试：

| 测试类型 | 说明 |
|---|---|
| **candy_eval**（糖果题） | 用同一道数学题反复测试，统计正确率。正确答案为 **21**。 |
| **tps_eval**（TPS 测试） | 用 5 道不同的编程题测量模型吞吐量（tokens/second）。 |

## Codex 版用法

### 糖果题正确率测试

```bash
# 基本用法（默认模型，medium 推理力度，测试 1 次）
python codex_candy_eval.py

# gpt-5.5 + low 推理力度，测试 3 次
python codex_candy_eval.py -m gpt-5.5 -r low -n 3

# gpt-5.5 + medium 推理力度，测试 5 次
python codex_candy_eval.py -m gpt-5.5 -r medium -n 5

# gpt-5.5 + high 推理力度，测试 5 次
python codex_candy_eval.py -m gpt-5.5 -r high -n 5

# gpt-5.5 + xhigh（最高）推理力度，测试 10 次
python codex_candy_eval.py -m gpt-5.5 -r xhigh -n 10

# 其他模型示例
python codex_candy_eval.py -m o3 -r high -n 5
python codex_candy_eval.py -m o4-mini -r medium -n 3
```

### TPS 吞吐量测试

```bash
# 基本用法
python codex_tps_eval.py

# gpt-5.5 各推理力度
python codex_tps_eval.py -m gpt-5.5 -r low
python codex_tps_eval.py -m gpt-5.5 -r medium
python codex_tps_eval.py -m gpt-5.5 -r high
python codex_tps_eval.py -m gpt-5.5 -r xhigh

# 其他模型
python codex_tps_eval.py -m o3 -r high
```

### 参数

| 参数 | 说明 | 默认值 |
|---|---|---|
| `-m, --model` | Codex 模型名 | 本地默认 |
| `-r, --reasoning-effort` | 推理力度：`low` / `medium` / `high` / `xhigh` | `medium` |
| `-n, --tests` | 测试次数（仅 candy_eval） | `1` |

## Claude Code 版用法

### 糖果题正确率测试

```bash
# 基本用法（默认模型，medium 推理力度，测试 1 次）
python claude/candy_eval.py

# sonnet + low 推理力度，测试 3 次
python claude/candy_eval.py -m sonnet -r low -n 3

# sonnet + medium 推理力度，测试 5 次
python claude/candy_eval.py -m sonnet -r medium -n 5

# sonnet + high 推理力度，测试 5 次
python claude/candy_eval.py -m sonnet -r high -n 5

# opus + xhigh 推理力度，测试 10 次
python claude/candy_eval.py -m opus -r xhigh -n 10

# opus + max（最高）推理力度，测试 10 次
python claude/candy_eval.py -m opus -r max -n 10

# 使用完整模型 ID
python claude/candy_eval.py -m claude-sonnet-4-6 -r high -n 3

# 其他模型示例
python claude/candy_eval.py -m haiku -r medium -n 5
```

### TPS 吞吐量测试

```bash
# 基本用法
python claude/tps_eval.py

# sonnet 各推理力度
python claude/tps_eval.py -m sonnet -r low
python claude/tps_eval.py -m sonnet -r medium
python claude/tps_eval.py -m sonnet -r high
python claude/tps_eval.py -m sonnet -r xhigh

# opus + max 推理力度
python claude/tps_eval.py -m opus -r max

# haiku
python claude/tps_eval.py -m haiku -r medium
```

### 参数

| 参数 | 说明 | 默认值 |
|---|---|---|
| `-m, --model` | Claude 模型名（`sonnet` / `opus` / `haiku` 或完整模型 ID） | 本地默认 |
| `-r, --reasoning-effort` | 推理力度：`low` / `medium` / `high` / `xhigh` / `max` | `medium` |
| `-n, --tests` | 测试次数（仅 candy_eval） | `1` |

### CLI 可执行文件

脚本会自动按以下顺序查找 CLI：`claude` → `cli`。

如需手动指定（例如使用第三方兼容 CLI），设置环境变量 `CLAUDE_CLI`：

```bash
# Linux / macOS
export CLAUDE_CLI=cli

# Windows CMD
set CLAUDE_CLI=cli

# Windows PowerShell
$env:CLAUDE_CLI = "cli"
```

## 致谢

- [LINUX DO](https://linux.do/) - 新的理想型社区
