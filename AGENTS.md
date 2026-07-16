# 项目开发说明

本文件用于说明本项目的开发约束和协作规则，方便后续继续修改代码时保持接口、架构和提交规范一致。

## 项目目标

本项目实现一个基于 DeepSeek API 的购物 Agent。Agent 需要根据用户自然语言购物需求，调用本地商品工具，完成商品检索、候选比较、约束校验、购买决策和结果解释。

当前核心方案为：

```text
DeepSeek 官方 Tool Calls
+ 本地商品检索工具
+ 本地候选排序工具
+ DeepSeek 候选商品选择
+ 本地最终硬约束校验
+ 多轮对话状态管理
```

## 必须保持的公共接口

必须保持 starter 兼容接口：

```python
agent = Agent(data_dir)
result = agent.run(instruction)
```

`Agent.run()` 至少返回：

```python
{
    "instruction": str,
    "purchased_product_id": str | None,
    "trace": list,
    "summary": str,
}
```

不要破坏以下命令：

```powershell
python starter\simulate_agent.py --limit 5
python starter\simulate_agent.py --limit 50 --out outputs\all_tasks_tool_calls.jsonl
```

## 大模型和本地工具职责

DeepSeek 负责：

- 理解自然语言需求；
- 通过官方 Tool Calls 调用本地工具；
- 观察工具返回的候选商品；
- 从合法候选中选择商品；
- 生成选择理由或追问内容。

本地程序负责：

- 读取商品库；
- 检查硬约束；
- 搜索商品；
- 候选排序；
- 对 DeepSeek 选择的商品做最终校验；
- 维护多轮对话状态；
- 防止模型返回不存在或违反约束的商品。

不要让模型绕过本地商品库直接购买商品。

## 安全要求

- 不要提交 `.env`。
- 不要把 DeepSeek API Key 写入源码、README、实验报告或运行记录。
- 提交 GitHub 前必须检查是否泄露密钥。
- 如果密钥曾经暴露，应在 DeepSeek 平台撤销或重置。

## 修改后建议运行的验证命令

普通代码修改后运行：

```powershell
python -m pytest -q -m "not integration"
```

修改 Web 页面后运行：

```powershell
python -c "from webapp.app import create_app; app=create_app(); c=app.test_client(); print(c.get('/').status_code); print(c.get('/api/health').json)"
```

修改 Agent 行为后先运行前 5 条：

```powershell
python starter\simulate_agent.py --limit 5 --out outputs\agent_simulation.jsonl
python scripts\evaluate_public.py --results outputs\agent_simulation.jsonl --report outputs\evaluation_smoke5.json
```

最终提交前运行 50 条：

```powershell
python starter\simulate_agent.py --limit 50 --out outputs\all_tasks_tool_calls.jsonl
python scripts\evaluate_public.py --results outputs\all_tasks_tool_calls.jsonl --report outputs\evaluation_tool_calls.json
```

生成运行记录：

```powershell
python scripts\generate_representative_runs.py --results outputs\all_tasks_tool_calls.jsonl
python scripts\generate_extension_runs.py
```

## 代码风格

- 使用 `pathlib` 处理路径。
- 保持函数职责清晰。
- 商品搜索、排序和校验逻辑应放在本地工具中。
- 不要硬编码 50 条公开任务答案。
- trace 中只记录可验证的工具调用和结果，不记录模型私有思维链。
