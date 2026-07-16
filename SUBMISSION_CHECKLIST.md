# 提交前检查清单

本文件用于提交 GitHub 仓库前的最后检查。

## 一、必须提交的材料

题目要求的三项材料对应如下：

1. GitHub 仓库链接  
   https://github.com/longpersistence/shopping-agent

2. Agent 代表性运行记录  
   对应文件：

   ```text
   outputs/REPRESENTATIVE_RUNS.md
   outputs/representative_runs.jsonl
   ```

3. 实验报告  
   对应文件：

   ```text
   EXPERIMENT_REPORT.md
   ```

建议额外保留可扩展功能运行记录：

```text
outputs/EXTENSION_RUNS.md
outputs/extension_runs.jsonl
```

## 二、提交前安全检查

确认以下内容：

- `.env` 不提交到 GitHub；
- `.env.example` 可以提交；
- 源码、README、实验报告和输出文件中没有真实 API Key；
- 如果 API Key 曾经在聊天、压缩包或 Git 历史中泄露，应先在 DeepSeek 平台撤销或重置；
- 不提交 `.venv/`、`__pycache__/`、`.pytest_cache/`、`*.pyc`。

可运行以下命令做简单密钥扫描：

```powershell
rg -n "sk-[A-Za-z0-9]|DEEPSEEK_API_KEY=.*[A-Za-z0-9]{8}" -g "!.env" -g "!outputs/deepseek_parse_cache.jsonl"
```

只允许出现 `.env.example` 或 README 中的占位说明，不应出现真实 Key。

## 三、最终验证命令

运行离线测试：

```powershell
python -m pytest -q -m "not integration"
```

检查 Web 页面和健康接口：

```powershell
python -c "from webapp.app import create_app; app=create_app(); c=app.test_client(); print(c.get('/').status_code); print(c.get('/api/health').json)"
```

运行 50 条公开任务：

```powershell
python starter\simulate_agent.py --limit 50 --out outputs\all_tasks_tool_calls.jsonl
```

评估 50 条结果：

```powershell
python scripts\evaluate_public.py --results outputs\all_tasks_tool_calls.jsonl --report outputs\evaluation_tool_calls.json
```

生成代表性运行记录：

```powershell
python scripts\generate_representative_runs.py --results outputs\all_tasks_tool_calls.jsonl
```

生成可扩展功能运行记录：

```powershell
python scripts\generate_extension_runs.py
```

## 四、当前最新验证结果

当前项目已完成以下验证：

```text
50 条公开任务全部通过评估：
total_tasks = 50
required_fields_present = 50
result_shape_valid = 50
valid_product_id_count = 50
hard_constraint_valid = 50
local_ranking_top1_match = 50
oracle_correct = 50
missing_trace_constraints_count = 0
tool_calling_fallback_count = 0
recorded_llm_error_count = 0
errors = []

离线测试：
11 passed, 1 deselected
```

## 五、GitHub 初始化和推送命令

如果当前目录还不是 Git 仓库，可以执行：

```powershell
git init
git add .
git commit -m "Implement DeepSeek shopping agent"
git branch -M main
git remote add origin https://github.com/longpersistence/shopping-agent.git
git push -u origin main
```

如果已经是 Git 仓库，只需要：

```powershell
git status
git add .
git commit -m "Update DeepSeek shopping agent"
git push
```

注意：最终提交材料中的 GitHub 仓库链接为 `https://github.com/longpersistence/shopping-agent`。
