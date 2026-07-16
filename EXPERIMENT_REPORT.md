# 购物 Agent 实验报告

## 摘要

本项目实现了一个基于 DeepSeek API 的单 Agent 购物系统。系统采用 DeepSeek 官方 Tool Calls 接口：DeepSeek 负责理解用户自然语言需求、规划工具调用、观察候选商品并选择商品；本地 Python 工具负责商品库读取、约束检查、商品检索、候选排序证据和最终硬约束校验。

当前版本支持命令行单次运行、公开任务批量运行、多轮对话脚本和 Flask Web 页面。公开 50 条任务已完成全量运行与评价，结果均通过本地 oracle 检查。

## 任务理解

系统输入是一条自然语言购物需求，输出至少包含：

```json
{
  "instruction": "原始用户需求",
  "purchased_product_id": "商品 ID 或 null",
  "trace": [],
  "summary": "结果说明"
}
```

这里的购买是模拟购买决策，只需要从 `data/products.jsonl` 的离线商品库中选择商品 ID；没有符合条件的商品时返回 `null`。

## 数据集分析

商品库位于 `data/products.jsonl`，公开任务位于 `data/tasks.jsonl`。商品库共 96 个商品，商品类型包括 `shirt` 和 `mug`。公开任务共 50 条，主要包括三类模板：

1. 商品类型、标签、制造商和价格上限均为硬约束。
2. 商品类型、标签和价格上限为硬约束。
3. 商品类型和标签为硬约束，制造商偏好和低价为软偏好。

## 总体架构

```text
用户需求
-> DeepSeek 官方 Tool Calls
-> 本地约束检查
-> 本地商品搜索
-> 本地候选排序证据
-> DeepSeek 观察候选并选择商品
-> 本地最终校验
-> 输出购买结果和解释
```

该流程可以概括为工程化的 ReAct-like / Plan-Act-Observe-Verify 工作流：

- Plan：DeepSeek 解析购物目标，并决定调用哪些工具。
- Act：本地执行 `check_constraints`、`search_products`、`rank_candidates` 等工具。
- Observe：DeepSeek 读取工具返回的候选商品、排序和验证信息。
- Verify：本地 `validate_product` 校验模型选择，防止违反硬约束。

工具调用顺序主要由系统提示词和工具 Schema 引导；本地程序强制保障最终选择必须来自当前候选集合，并且通过商品类型、标签、制造商和价格等硬约束校验。

## 大模型使用方式

模型通过 DeepSeek OpenAI-compatible Chat Completions API 调用。默认配置如下：

- `DEEPSEEK_MODEL=deepseek-v4-flash`
- `DEEPSEEK_BASE_URL=https://api.deepseek.com`
- `DEEPSEEK_TEMPERATURE=0`
- `DEEPSEEK_TIMEOUT_SECONDS=60`
- `DEEPSEEK_MAX_RETRIES=3`
- `DEEPSEEK_THINKING=disabled`
- 最大工具调用轮数：8
- 最大模型选择重试次数：2

API Key 通过本地 `.env` 或系统环境变量读取，不写入源码和运行结果。`.env` 仅用于本地运行，不应提交到 GitHub；项目只提交 `.env.example` 作为配置模板。

系统默认使用 DeepSeek 官方 Tool Calls。如果 Tool Calls 请求或响应解析出现预期异常，系统会尝试进入旧版 JSON 工作流，并在 `metadata.agent_mode` 和 trace 中标记 `legacy_json_fallback`。本次 50 条正式实验中未发生 fallback。

## 提示词与工具设计

系统提示词重点约束以下规则：

- `from X` 表示制造商硬约束。
- `prefer X if available` 表示制造商软偏好，不是硬约束。
- `under $17` 和 `less than $17` 表示价格严格小于 17。
- `about X`、`X themed`、`related to X` 都可以表示商品标签。
- 不能虚构商品 ID、价格、标签或制造商。
- 必须先调用工具观察真实商品，再选择商品。
- 信息不足或条件冲突时应调用 `ask_clarification`。
- 没有商品满足要求时应调用 `decline_purchase`。

暴露给 DeepSeek 的工具包括：

- `check_constraints`：检查缺失字段、冲突和非法约束。
- `search_products`：按硬约束检索真实商品。
- `rank_candidates`：按偏好制造商、价格和 `product_id` 生成稳定排序证据。
- `get_product_details`：读取候选商品详情。
- `select_product`：DeepSeek 在观察候选后选择商品。
- `decline_purchase`：没有合适商品时拒绝购买。
- `ask_clarification`：信息缺失或冲突时主动追问。

## 约束与偏好处理

硬约束包括商品类型、必需标签、指定制造商和价格上下界。任何硬约束不满足时，系统不会购买该商品。

软偏好包括偏好制造商和低价偏好。当前排序规则为：

```text
满足硬约束的候选
-> 若偏好制造商存在有效候选，则优先偏好制造商
-> 价格升序
-> product_id 升序
```

`affordable` 会被解析为低价偏好，但当前系统在所有候选排序中均默认使用价格升序作为稳定排序依据。因此，`prefer_lowest_price` 更多用于 trace 和提示词表达用户偏好，不会改变当前排序规则是否考虑价格。

DeepSeek 可以选择商品，但只能从本地工具返回的候选集合中选择。模型选择后，本地校验器会重新检查商品是否存在、是否属于候选集合、是否满足硬约束。校验失败时不会执行购买。

## 多轮对话与主动追问

项目实现了 `DialogueManager` 和 `Agent.run_turn(session_id, user_message)`。多轮模式会保存：

- session ID；
- 当前结构化约束；
- 上一轮问题；
- 对话历史；
- 当前 Agent 状态。

命令行入口：

```powershell
python scripts\chat_agent.py
```

当商品类型缺失、价格条件冲突、标签或制造商无法映射时，Agent 可以通过 `ask_clarification` 主动追问。多轮状态目前采用单进程内存存储，适合原型演示；服务重启后状态不会保留，也尚未实现会话鉴权、过期清理和持久化存储。

## Web 交互界面

项目新增 Flask Web 页面，后端复用同一个 `Agent.run()` 和 `Agent.run_turn()`，不改变核心决策逻辑。

启动命令：

```powershell
python -m webapp.app
```

浏览器访问：

```text
http://127.0.0.1:5000
```

页面支持单轮购物需求、多轮对话、示例任务按钮、最终购买结果、summary、trace timeline 和原始 JSON 展示。Web 验证使用 Flask test client 检查首页、健康接口和基础错误处理；未做完整浏览器端到端自动化测试。

## 实验方法

实际执行过的验证命令包括：

```powershell
python -m compileall -q shopping_agent scripts starter webapp
python -m pytest -q -m "not integration"
python -c "from webapp.app import create_app; app=create_app(); c=app.test_client(); print(c.get('/').status_code); print(c.get('/api/health').json)"
python starter\simulate_agent.py --limit 50 --out outputs\all_tasks_tool_calls.jsonl
python scripts\evaluate_public.py --results outputs\all_tasks_tool_calls.jsonl --report outputs\evaluation_tool_calls.json
python scripts\generate_representative_runs.py --results outputs\all_tasks_tool_calls.jsonl
python scripts\generate_extension_runs.py
```

离线测试结果：

```text
11 passed, 1 deselected
```

其中 11 项为离线测试，覆盖商品库、检索、排序、约束校验、模拟 Tool Calls 和公开结果 oracle；1 项真实 API 集成测试在离线测试命令中被排除。

## 评价指标

新版评价脚本对指标做了拆分，避免把不同含义混在一起：

- `required_fields_present`：结果是否包含题目要求的四个基本字段。
- `result_shape_valid`：基本字段类型是否有效，且 starter 格式校验无错误。
- `valid_product_id_count`：返回的商品 ID 是否真实存在于商品库。
- `hard_constraint_valid`：最终商品是否通过本地硬约束校验。
- `local_ranking_top1_match`：最终商品是否等于本地排序规则下的第一名。
- `oracle_correct`：最终商品是否与公开任务 oracle 计算结果一致。
- `missing_trace_constraints_count`：trace 中是否缺少可验证的结构化约束。
- `tool_calling_fallback_count`：是否从 Tool Calls 流程回退到旧版 JSON 流程。
- `recorded_llm_error_count`：运行记录中是否出现模型调用或工具观察错误。
- `legacy_local_parse_cache_hit_rows`：旧版本地解析缓存命中条数，不代表 DeepSeek 服务端 prompt cache。
- `usage_totals`：从 trace 中汇总的 DeepSeek token 用量和服务端 prompt cache token。

## 公开任务结果

当前 50 条公开任务 Tool Calls 评估结果如下：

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

完整运行结果位于 `outputs/all_tasks_tool_calls.jsonl`，评估报告位于 `outputs/evaluation_tool_calls.json`，代表性运行记录位于 `outputs/representative_runs.jsonl` 和 `outputs/REPRESENTATIVE_RUNS.md`。

可扩展功能运行记录位于 `outputs/extension_runs.jsonl` 和 `outputs/EXTENSION_RUNS.md`，包括主动追问、多轮补充、冲突处理和无匹配拒绝购买四类案例。

## 结果解释与局限性

50 条公开任务均得到有效商品 ID，并且全部通过硬约束校验、匹配本地排序第一名和公开任务 oracle。该结果说明系统能够正确处理当前公开数据集中的三类模板化需求。

但该结果不能直接表述为“通用自然语言购物准确率 100%”。原因是公开任务仅包含三类固定语言模板，oracle 也基于这些模板和本地搜索排序规则计算。因此，`oracle_correct=50` 主要验证当前数据集上的需求解析、工具调用、商品选择和约束校验流程正确，不代表系统对未知表达方式和复杂长对话具有 100% 泛化能力。

DeepSeek 服务端 prompt cache 与项目旧版 `ParseCache` 不是同一概念。本次 `legacy_local_parse_cache_hit_rows=0` 表示没有使用旧版本地解析缓存；`usage_totals.prompt_cache_hit_tokens` 则来自 DeepSeek API 返回的服务端缓存 token 统计。

## 失败处理

系统包含以下失败处理和安全兜底：

- DeepSeek API 请求超时和临时错误有限重试；
- 模型未调用工具时返回错误；
- 工具参数不是合法 JSON 时拒绝执行；
- 未知工具返回错误；
- 超过最大工具调用轮数时拒绝购买；
- 模型选择候选集外商品时本地校验拒绝；
- 模型选择违反硬约束商品时本地校验拒绝；
- 多次选择失败后返回不购买；
- 无匹配商品时调用 `decline_purchase`；
- Tool Calls 失败时进入带标记的 legacy JSON fallback。

## 结论

本项目完成了题目要求的购物 Agent 主干流程：大模型参与需求理解和候选决策，本地工具完成商品检索、排序证据和最终约束校验，系统能够返回 `purchased_product_id`、trace 和 summary。

在可扩展方向上，项目实现了主动追问、多轮对话、需求冲突处理、对话状态管理、无匹配拒绝购买和决策解释，并提供 Web 页面和正式运行记录。

提交前仍需注意：`.env` 仅用于本地运行，不应提交到 GitHub 或压缩包；最终提交材料中的 GitHub 仓库链接为 `https://github.com/longpersistence/shopping-agent`。
