# Coding Agent Benchmark: 从机制验证到多模型诊断

一个用于验证 Agent 架构设计假设、评估多模型 Agent 能力的实验框架。

## 项目背景

在研究 Claude Code、Codex CLI、OpenClaw 等产品的 runtime 机制后，形成了几个核心判断：
1. **上下文治理的本质是注意力管理**——压缩机制让 Agent 保持专注，避免在长任务中迷失
2. **工具是过滤器，不只是功能按钮**——搜索结果过滤控制信息流入量，减少模型幻觉风险
3. **模型能力和 harness 复杂度存在分层关系**——弱模型的瓶颈在基础工具使用，强模型才到信息过滤这一层

这些判断光靠读文章无法验证，需要自己搭建一个最小 coding agent 跑实验。

## 架构概览

```
┌─────────────────────────────────────────────────┐
│                   main.py                        │
│          (实验开关 & 组件装配)                      │
│  ENABLE_COMPRESSION = True/False                 │
│  SEARCH_FILTER_MODE = "filtered"/"unfiltered"    │
└────────────────────┬────────────────────────────┘
                     │
          ┌──────────▼──────────┐
          │  ClaudeStyleAgent   │
          │    (agent.py)       │
          │  Tool Loop + Trace  │
          └──┬────┬────┬────┬──┘
             │    │    │    │
    ┌────────▼┐ ┌─▼──┐ ▼   └──────────┐
    │ToolReg. │ │Ctx │Model   NoteManager
    │(tools.py│ │Mgr │Client  (notes.py)
    │ sandbox)│ │    │(多模型)
    └─────────┘ └────┘
```

**核心 Tool Loop**：循环调用模型 → 解析决策（TOOL/FINAL）→ 执行工具 → 追加结果 → 判断是否压缩 → 下一轮

## 目录结构

```
.
├── main.py                 # 入口，实验开关，组件装配
├── run_experiment.sh       # 一键运行实验脚本
├── reset_workspace.sh      # 恢复 workspace 到有 bug 的初始状态
├── agent/                  # Agent 核心模块
│   ├── __init__.py         # 包初始化
│   ├── agent.py            # 核心 Agent：Tool Loop、Trace 记录
│   ├── agent_types.py      # 数据结构：Message, ToolCall, TraceEntry 等
│   ├── models.py           # 多模型 API 客户端（Claude/GPT/DeepSeek/GLM/Kimi/MiniMax）
│   ├── tools.py            # 工具注册表：search_code, read_file, write_patch, run_command 等
│   ├── context_manager.py  # 上下文治理：历史压缩、长输出外存
│   ├── prompts.py          # System Prompt & Agent Prompt 模板
│   └── notes.py            # Agent 工作笔记管理
├── workspace/              # Agent 操作的目标代码库（用户管理系统）
│   ├── auth.py             # 认证模块
│   ├── services.py         # 会话管理服务层
│   ├── utils.py            # 工具函数
│   ├── db.py               # 数据库模拟层
│   ├── routes.py           # 路由处理（含植入 bug）
│   ├── config.py           # 配置常量
│   └── test_all.py         # 测试用例
├── *_original.py           # workspace 各文件的基准备份（供 reset 使用）
├── traces/                 # 实验记录
│   ├── experiment1_compression/  # 上下文压缩实验 trace
│   ├── experiment2_filter/       # 搜索过滤实验 trace
│   └── benchmark/               # 多模型 benchmark trace
└── results.md              # 多模型 benchmark 详细结果分析
```

## 实验一：上下文压缩验证

**假设**：上下文治理是必要的——压缩机制让 Agent 保持专注。

**方法**：相同任务（修复 workspace 中的 bug），分别在 `ENABLE_COMPRESSION=True` 和 `False` 下各跑多次，观察成功率和步数。

**结果**：

| 条件 | moonshot-v1-8k | kimi-k2.5 |
|------|---------------|-----------|
| 压缩 ON | **2/3 成功** (6-16步) | **3/3 成功** (6-8步) |
| 压缩 OFF | **0/3 成功** (全部 20 步超限) | 2/3 成功 (1次幻觉) |

**结论**：
- OFF 组全部失败，agent 陷入死循环，20 步里 18 步在重复相同的失败操作
- ON 组路径干净，messages 堆积导致有效信息密度下降，模型注意力被淹没
- **核心判断得到验证：上下文治理是注意力管理**

## 实验二：搜索过滤验证

**假设**：工具是过滤器——搜索结果过滤控制信息流入量，减少幻觉风险。

**方法**：`search_code` 工具在 `filtered` 模式下只返回 top 5 结果并附摘要，在 `unfiltered` 模式下返回全部匹配（最多 100 条）。

**结果**：

| 条件 | moonshot-v1-8k | kimi-k2.5 |
|------|---------------|-----------|
| Filtered (top 5) | 1/3 成功 | **3/3 成功** |
| Unfiltered (全部) | 1/3 成功 | 2/3 成功 (1次幻觉) |

**结论**：
- 弱模型：两组都受限于 `write_patch` 工具使用能力，过滤差异被掩盖
- 强模型：Filtered 100% vs Unfiltered 67%，unfiltered 组因上下文膨胀引发幻觉
- **模型能力和 harness 复杂度是分层关系——弱模型的瓶颈在基础工具使用，强模型才到信息过滤这一层**

## Benchmark：多模型 Agent 能力诊断

### 升级动机

实验二发现 kimi-k2.5 太强，当前 bug 难度不够，无法区分模型能力的上限。于是：
1. 将 bug 从简单的类型不匹配升级为**跨模块共享状态污染**
2. 加入完整的 trace 记录系统
3. 将测试模型扩展到五个，每个跑 5 次取分布

### 植入的 Bug

在 `workspace/routes.py` 的 `handle_batch_users` 函数中：
```python
import datetime
next_day = datetime.datetime.now() + datetime.timedelta(days=1)
utils._time_snapshot = int(next_day.timestamp())
```
该函数为批量操作设置了一个"明天"的时间快照，但 **函数结束后没有重置 `utils._time_snapshot = None`**。这导致后续所有 `utils.current_timestamp()` 调用都返回明天的时间戳，使得 `auth.verify_token` 中的 token 过期判断失效。

表面 traceback 指向 auth.py，但 auth.py 逻辑完全正确，根因在 routes.py 篡改了全局状态后未恢复。

### 测试模型

| 模型 | API | 说明 |
|------|-----|------|
| Claude Opus 4.6 | Anthropic 原生 API | `claude-opus-4-20250514` |
| GPT 5.4 | OpenAI API | `gpt-5.4` |
| DeepSeek-V3.2 Reasoner | DeepSeek API | 推理模型 |
| DeepSeek-V3.2 Chat | DeepSeek API | 对话模型 |
| GLM-5 Turbo | 智谱 API | `glm-5-turbo` |

### 结果排序

**Opus 4.6 > DS-V3.2 Chat > GLM5-Turbo > DS-V3.2 Reason > GPT 5.4**

| 模型 | 成功率 | 成功平均步数 | 诊断正确率 | 核心特征 |
|------|--------|-------------|-----------|---------|
| Opus 4.6 | 4/5 | 13.75 | 4/5 | 稳定高效，推理-执行-推进三项均衡 |
| DS-V3.2 Chat | 4/5 | 21.75 | 5/5 | 成功率并列但效率低一档，决策阈值偏高 |
| GLM5-Turbo | 2/5 | 16 | 5/5 | 底层能力够用，但工具参数幻觉是系统性缺陷 |
| DS-V3.2 Reason | 1/5 | 17 | 5/5 | 诊断全对但几乎不执行，典型的执行幻觉 |
| GPT 5.4 | 0/5 | — | 4/5 | 诊断正确但系统性等待用户确认，行为范式错位 |

详细结果见 [results.md](./results.md)。

## 核心发现

### 1. Agent 能力 ≠ 推理能力

这是最重要的结论。DS-V3.2 Reason 诊断正确率 100% 但完成率仅 20%；GPT 5.4 诊断正确率 80% 但完成率 0%。推理能力与任务完成率之间是非线性关系。

**Agent 能力至少由三个独立维度构成**：
- 跨文件重建因果链的**推理能力**
- 把方案可靠序列化为工具调用的**执行能力**
- 无需用户确认时持续推进的**行为范式**

三项缺一不可，且未表现出稳定正相关。

### 2. 同底座模型，Chat 显著优于 Reason

DS-V3.2 Chat 80% vs Reason 20%，差距 4 倍。Reason 更长的推理链不仅没带来更高完成率，反而导致格式冲突和执行幻觉。

### 3. 四种失败模式

| 失败模式 | 描述 | 典型模型 |
|---------|------|---------|
| 探索策略失误 | 推理和工具正常但读取策略不当 | Opus (Run2) |
| 行为范式错位 | 诊断正确但等待确认 | GPT 5.4 |
| 执行幻觉 | 诊断正确且声称已修复但未实际调用工具 | DS-V3.2 Reason |
| 工具参数幻觉 | 参数注入垃圾内容导致上下文膨胀 | GLM5-Turbo |

## 快速开始

### 环境要求

- Python 3.10+
- 依赖：`openai`, `anthropic`

```bash
pip install openai anthropic
```

### 设置 API Key

```bash
export MOONSHOT_API_KEY="your-key"      # Kimi 模型
export ANTHROPIC_API_KEY="your-key"     # Claude 模型
export OPENAI_API_KEY="your-key"        # GPT 模型
export DEEPSEEK_API_KEY="your-key"      # DeepSeek 模型
export GLM_API_KEY="your-key"           # GLM 模型
```

### 运行实验

```bash
# 运行指定模型
bash run_experiment.sh test_opus claude-opus-4-20250514
bash run_experiment.sh test_gpt gpt-5.4
bash run_experiment.sh test_ds_chat deepseek-chat
bash run_experiment.sh test_ds_reason deepseek-reasoner
bash run_experiment.sh test_glm glm-5-turbo

# 手动运行
bash reset_workspace.sh
MODEL=deepseek-chat python3 main.py "请找到并修复 workspace 中的 bug，使得 test_all.py 的所有测试都能通过"
```

### 切换实验参数

在 `main.py` 中修改：

```python
# ===== 实验开关 =====
ENABLE_COMPRESSION = True       # 改为 False 关闭上下文压缩
SEARCH_FILTER_MODE = "filtered" # 改为 "unfiltered" 关闭搜索过滤
MAX_STEPS = 25                  # Agent 最大步数
# ====================
```

## 未解决的问题：Chat vs Reason 的归因模糊

DS-V3.2 Reason 完成率只有 20%，表面上看是执行幻觉——模型推理到了正确答案却没有正确调用工具。但 system prompt 要求输出必须以 `TOOL:` 或 `FINAL:` 开头，这与 Reason 模型先输出内部推理链再输出行动的原生格式直接冲突。

格式遵循本身确实是模型能力的一部分，但问题是：**如果换一种对 Reason 更友好的格式约束（比如允许先输出 thinking 再输出 action），完成率会不会大幅提升？**

- 如果会，那 20% 的低完成率有很大一部分是 harness 设计导致的
- 如果换了格式完成率依然很低，才能下"Reason 不适合 agent 场景"的结论

**目前的实验数据无法区分这两种情况。**

这个归因问题背后指向一个更深层的产品设计权衡：**agent 的 runtime 应该适配模型的原生行为模式，还是要求模型适配统一的格式规范？**

## Agent 可用工具

| 工具 | 功能 |
|------|------|
| `list_dir(path)` | 列出目录内容 |
| `search_code(query, path)` | 在文件中搜索文本，返回至多 20 条匹配 |
| `read_file(path, start_line, end_line)` | 读取文件片段，至多 150 行 |
| `write_patch(path, old_snippet, new_snippet)` | 对文件做片段替换（最小化补丁） |
| `run_command(cmd)` | 在 workspace 内执行白名单命令 |
| `save_note(text)` | 保存一条工作笔记，后续步骤可见 |

## Trace 格式

每步输出一个 JSON 对象：

```json
{
  "step": 1,
  "action": "tool",
  "tool_name": "run_command",
  "tool_args": {"cmd": "python3 test_all.py"},
  "tool_summary": "Command failed with exit code 1.",
  "messages_count": 4,
  "messages_total_chars": 3758,
  "compressed": false,
  "input_tokens": 1200,
  "output_tokens": 150,
  "format_retries": 0
}
```

## License

MIT
