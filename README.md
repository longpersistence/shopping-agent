# 购物 Agent 工作流项目

本项目基于材料包中的离线商品库和公开购物需求，实现了一个可运行的购物 Agent 原型系统。系统使用 DeepSeek 在线 API 作为大模型，结合本地商品检索、候选排序和最终约束校验工具，完成自然语言购物需求理解、商品搜索、候选比较、购买决策和结果解释。

## 一、项目功能

系统支持：

- 单条购物需求运行；
- 50 条公开任务批量运行；
- DeepSeek 官方 Tool Calls；
- 本地商品搜索、排序和校验；
- 多轮对话；
- 主动追问；
- 需求冲突处理；
- 无匹配商品拒绝购买；
- Web 页面交互；
- 代表性运行记录和扩展功能运行记录生成。

## 二、系统架构

```text
用户购物需求
-> DeepSeek 官方 Tool Calls
-> 本地约束检查工具
-> 本地商品搜索工具
-> 本地候选排序工具
-> DeepSeek 观察候选并选择商品
-> 本地最终约束校验
-> 返回 purchased_product_id、trace 和 summary
```

职责划分：

- DeepSeek：理解用户需求、规划工具调用、观察候选商品、选择候选商品、生成解释。
- 本地工具：读取商品库、检查硬约束、搜索商品、候选排序、最终校验。
- 本地状态机：记录执行阶段、多轮会话状态和关键 trace。

这种设计让大模型参与 Agent 决策，同时避免模型绕过商品库或违反硬约束。

## 三、项目目录

```text
data/                         原始商品库和公开任务
shopping_agent/               Agent 核心代码
shopping_agent/agent.py       Agent 对外接口
shopping_agent/tool_schemas.py
shopping_agent/tool_executor.py
shopping_agent/tool_calling_agent.py
shopping_agent/dialogue.py    多轮对话状态管理
starter/                      题目提供的兼容入口
scripts/                      单条运行、批量运行、评估和记录生成脚本
webapp/                       Flask Web 页面
tests/                        离线测试和集成测试
outputs/                      实验结果和运行记录
requirements.txt              Python 依赖
.env.example                  API Key 配置模板
EXPERIMENT_REPORT.md          实验报告
SUBMISSION_CHECKLIST.md       提交检查清单
```

## 四、环境配置

建议使用 Python 3.11 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\activate
python -m pip install -r requirements.txt
```

## 五、DeepSeek API 配置

复制配置模板：

```powershell
copy .env.example .env
```

在 `.env` 中填写：

```text
DEEPSEEK_API_KEY=你的DeepSeek API Key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
DEEPSEEK_THINKING=disabled
```

注意：

- 不要把真实 API Key 写入源码。
- 不要提交 `.env`。
- `.gitignore` 已忽略 `.env`。
- 提交 GitHub 前建议重新检查是否泄露密钥。

## 六、运行单条购物需求

```powershell
python -m shopping_agent.cli --instruction 'Find a shirt about Barn from Konopelski-Inc with price under $17.'
```

返回结果包含：

```text
instruction
purchased_product_id
trace
summary
metadata
```

## 七、多轮命令行交互

```powershell
python scripts\chat_agent.py
```

示例：

```text
User > I want something Nature themed.
Agent > Would you like a mug or a shirt with a Nature theme?
User > Make it a mug under $24.
Agent > Selected P0033 ...
```

## 八、Web 页面运行

启动 Web 服务：

```powershell
python -m webapp.app
```

浏览器打开：

```text
http://127.0.0.1:5000
```

Web 页面支持：

- 单轮购物需求运行；
- 多轮对话；
- 示例任务按钮；
- 最终商品 ID 展示；
- 结果说明展示；
- Agent trace 时间线展示；
- 原始 JSON 展示。

## 九、运行公开任务

运行前 5 条：

```powershell
python starter\simulate_agent.py --limit 5 --out outputs\agent_simulation.jsonl
```

运行全部 50 条：

```powershell
python starter\simulate_agent.py --limit 50 --out outputs\all_tasks_tool_calls.jsonl
```

## 十、评估公开任务结果

```powershell
python scripts\evaluate_public.py --results outputs\all_tasks_tool_calls.jsonl --report outputs\evaluation_tool_calls.json
```

当前最新全量评估结果：

```json
{
  "total_tasks": 50,
  "required_fields_present": 50,
  "result_shape_valid": 50,
  "valid_product_id_count": 50,
  "hard_constraint_valid": 50,
  "local_ranking_top1_match": 50,
  "oracle_correct": 50,
  "missing_trace_constraints_count": 0,
  "tool_calling_fallback_count": 0,
  "recorded_llm_error_count": 0,
  "legacy_local_parse_cache_hit_rows": 0,
  "usage_totals": {
    "llm_response_count": 236,
    "prompt_tokens": 695312,
    "completion_tokens": 35365,
    "total_tokens": 730677,
    "prompt_cache_hit_tokens": 625664,
    "prompt_cache_miss_tokens": 69648
  },
  "errors": []
}
```

## 十一、生成代表性运行记录

```powershell
python scripts\generate_representative_runs.py --results outputs\all_tasks_tool_calls.jsonl
```

输出文件：

```text
outputs/representative_runs.jsonl
outputs/REPRESENTATIVE_RUNS.md
```

其中 `REPRESENTATIVE_RUNS.md` 是中文可读版，适合提交查看；`representative_runs.jsonl` 保留完整原始 trace。

## 十二、生成可扩展功能运行记录

```powershell
python scripts\generate_extension_runs.py
```

输出文件：

```text
outputs/extension_runs.jsonl
outputs/EXTENSION_RUNS.md
```

包含：

- 主动追问；
- 多轮补充后购买；
- 条件冲突处理；
- 无匹配商品拒绝购买。

## 十三、运行测试

```powershell
python -m pytest -q -m "not integration"
```

当前离线测试结果：

```text
11 passed, 1 deselected
```

## 十四、提交材料对应关系

题目要求的三项材料对应如下：

```text
GitHub 仓库链接：
https://github.com/longpersistence/shopping-agent

Agent 代表性运行记录：
outputs/REPRESENTATIVE_RUNS.md
outputs/representative_runs.jsonl

实验报告：
EXPERIMENT_REPORT.md
```

建议额外提交：

```text
outputs/EXTENSION_RUNS.md
outputs/extension_runs.jsonl
```

用于展示可选拓展功能。

## 十五、GitHub 提交前检查

提交前确认：

- `.env` 不在仓库中；
- API Key 没有出现在源码、README、输出文件或 Git 历史中；
- `__pycache__/` 和 `.pytest_cache/` 不提交；
- `requirements.txt` 已包含所有依赖；
- `README.md` 中的命令可以复制运行；
- 50 条公开任务结果和评估文件已生成；
- 代表性运行记录和实验报告已生成。
