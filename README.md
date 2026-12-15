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
