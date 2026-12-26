# Code Review & Test Assistant — Model 21 代码审查与补测

仓库级代码审查：只输出严格 JSON（字段固定 bugs/tests/summary），只报确凿 bug 降误报，
附最小复现测试。内置本地 JSON 修复函数（去代码围栏、截取对象、去尾随逗号）兜底解析。

> **基座说明（重要）**：设计基座为 **DeepSeek-R1-Distill-Qwen-32B**；2026-12-15 试跑实际使用的是
> 天翼 Xing4.1-Preview 近似通道（关深度思考）。本仓是提示词 + 工具原型，**不是训练好的模型权重**，
> 不冒充设计基座已跑通。

## 实测

- 首跑：真 bug 定位 5/5，JSON 可解析 4/5，有额外误报，沙箱未跑。
- 强化系统提示 + JSON 修复 + 沙箱验证后复测原 5 题（2026-12-15，合成题目，消耗 3,570 Token）：
  真 bug 定位 **5/5**（可变默认参数/async forEach 未等待/路径穿越/竞态/浮点舍入），
  沙箱最小复现逐一证实 5 个真 bug 真实存在（见 [sandbox_verify.py](sandbox_verify.py) 与
  [sandbox_verify.js](sandbox_verify.js)）；JSON 原始可解析 4/5（Q4 带代码围栏），经修复函数 **5/5**。
  误报仍有 2 条（共 7 条报告）：Q2 误报 async 函数未返回 Promise、Q3 误报 safe_ext 空字节绕过，
  沙箱均证伪，使用时建议保留人工复核。Q2/Q3 主 bug 行号各差 1 行。
明细见 [docs/grading-retrial.md](docs/grading-retrial.md) 与 [docs/results21-retrial.json](docs/results21-retrial.json)。

## 用法

```bash
MODEL_API_BASE=https://<openai-compatible-endpoint>/v1 MODEL_NAME=<model> MODEL_API_KEY=<key> \
  python3 run.py "待审查代码与预期行为"
```

输出经 JSON 修复后以格式化 JSON 打印；加 `--raw` 输出模型原文。
Key 只走环境变量，不进仓库。系统提示词见 [system_prompt.txt](system_prompt.txt)。

## 目标客户 / 交付形态 / 变现路径

- 目标客户：开发团队、独立开发者、代码外包交付方
- 交付形态：提示词包 + 单文件工具（含 JSON 修复与沙箱验证脚本）→ CI/PR 集成、API 服务
- 变现路径：按量 API、团队版私有部署、审查规则定制（模型通道成本自理）

## 作者与版权 / Authors & Copyright

**wdd** — 设计、试跑、实测与维护。

Copyright (c) 2026 wdd。本项目按 [MIT License](LICENSE) 授权；
再分发须保留版权与许可声明并署名原作者。基座模型权重归其权利人，本仓不含权重，见 [NOTICE](NOTICE)。
## v0.2 独立升级 (2026-12-15, wdd)
参考代码审查降误报实践（只学方法），独立差异：confidence门槛+同根因去重，针对首跑2/7误报；`validate.py`校验JSON结构与置信度。


## v0.3 离线静态层 + JSON Schema 门 (2026-12-26, wdd)

在 LLM 审查之外加一层确定性离线检查（混合 SAST+LLM 是当前降误报主流做法）：
先跑静态层拿到确凿问题，再让模型补业务逻辑类问题，模型输出过 schema 门才算数。

- `static_check.py`：零依赖 Python AST 规则 CR000–CR013（语法错误/裸 except/
  可变默认参含 kw-only 与元组内嵌/eval-exec 含别名/SQL 拼接含变量污点与 `+=`/
  shell 执行/不安全反序列化/硬编码密钥/None 等值比较/吞异常/弱哈希/
  TLS verify=False/通配导入/重复 dict 键）。只 `ast.parse`，不导入、不执行被查代码，
  无网络。误报控制：SQL 只在 execute 类 sink 触发、参数化查询/`ast.literal_eval`/
  `yaml.safe_load`/列表式 subprocess/密钥占位符与环境变量/`usedforsecurity=False`
  不报；行内 `# noqa: CR003` 可抑制。输出与模型相同的严格 JSON
  （bugs/tests/summary，bug 含 rule_id 与 confidence），可直接合并/交叉核对。
- `review_schema.json` + `validate.py`：JSON Schema draft 2020-12 契约
  （required/additionalProperties:false/enum/minimum/maximum/pattern），
  零依赖校验器实现其子集，schema 文件也可直接给 python-jsonschema/Ajv 用；
  另加 confidence<0.8 清单与同 file/line/type 重复拦截。解析成功 ≠ 结构正确，
  v0.2 的多余 `notes` 字段即被此门拦截。
- `eval_synthetic.py`：合成标注评测真跑（见 `docs/eval-v03.json`）。

### v0.3 合成评测分数（2026-12-26 实测，wdd）

52 个标注片段（28 正例/24 干净但易误报负例，共 29 条期望发现）：

| 方法 | 检出率 recall | 精确率 precision | F1 | 干净样本误报率 |
|---|---|---|---|---|
| AST 静态层 | **28/29 = 96.6%** | **100%**（FP 0） | **0.983** | **0/24 = 0%** |
| 正则基线 | 21/29 = 72.4% | 75.0%（FP 7） | 0.737 | 7/24 = 29.2% |

唯一漏检：`getattr(__builtins__, 'eval')(s)` 动态间接调用（已知限制，如实计数）。
JSON 门：15 个结构样本 schema 门 15/15，仅 `json.loads` 基线 5/15。
合成题为本仓自著，非真实世界基准；静态层只覆盖模式类问题，
业务逻辑 bug 仍靠模型审查 + 人工复核。

```bash
python3 static_check.py path/to/file.py        # 离线静态层，输出严格 JSON
python3 validate.py < review-output.json       # schema 门，pass 才算结构合格
python3 eval_synthetic.py                      # 复跑合成评测，写 docs/eval-v03.json
```

方法来源与许可证：规则家族参考 Ruff（MIT）/Bandit（Apache-2.0）的公开规则分类，
只学方法、未复制代码；Semgrep（LGPL-2.1，规则另有条款）未引入。
本仓代码为 wdd 原创，MIT 授权不变。
