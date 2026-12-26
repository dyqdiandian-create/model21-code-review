# Changelog

署名：**wdd**

## v0.3 — 2026-12-26 (wdd)
- 新增离线静态检查层 `static_check.py`：零依赖 Python AST 规则 CR000–CR013
  （裸 except、可变默认参、eval/exec 含别名、SQL 拼接含变量污点/`+=`、
  shell 执行、不安全反序列化、硬编码密钥、None 等值、吞异常、弱哈希、
  verify=False、通配导入、重复 dict 键、语法错误），只解析不执行被查代码；
  误报控制（sink 限定、占位符/安全变体豁免、`# noqa: CRxxx` 抑制）。
- 新增 `review_schema.json`（JSON Schema draft 2020-12）与零依赖校验器
  `validate.py` 升级：additionalProperties/enum/范围/pattern 校验、
  confidence<0.8 清单、同根因重复拦截；拦截 v0.2 多余字段类结构缺陷。
- 新增合成评测 `eval_synthetic.py` + `docs/eval-v03.json`：52 片段实测
  AST 检出 28/29（96.6%）、误报 0/24 干净样本、F1 0.983；
  正则基线检出 72.4%、干净样本误报率 29.2%。唯一漏检为 getattr 间接 eval。
  JSON 门 15/15，json.loads 基线 5/15。合成题自著，非真实基准。
- 方法参考 Ruff（MIT）/Bandit（Apache-2.0）规则分类，只学方法未复制代码；
  Semgrep（LGPL）未引入。MIT 授权不变，署名 wdd。

## v0.2 — 2026-12-15 (wdd)
- confidence 门槛 + 同根因去重，`validate.py` 校验 JSON 结构与置信度。

## v0.1 — 2026-12-15 (wdd)
- 严格 JSON 系统提示词 + 运行器 + JSON 修复 + 沙箱验证脚本，MIT 发布。
