#!/usr/bin/env python3
"""wdd: synthetic evaluation for the offline AST layer + schema gate.

Labeled snippets (positive = expected rule ids, negative = clean but tricky).
Baseline = naive regex rules over raw text (the obvious pre-AST approach).
Also scores the JSON schema gate against a json.loads-only baseline.
Writes docs/eval-v03.json next to this file's repo root and prints a table.
No network; analysed snippets are parsed, never executed.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from static_check import check_source  # noqa: E402
import validate as validator  # noqa: E402

# (name, source, expected rule ids)
CASES = [
    # positives
    ("bare-except", "try:\n    f()\nexcept:\n    log()\n", {"CR001"}),
    ("bare-except-pass", "try:\n    f()\nexcept:\n    pass\n", {"CR001", "CR009"}),
    ("mutable-list", "def f(x, acc=[]):\n    acc.append(x)\n", {"CR002"}),
    ("mutable-kwonly-set", "def f(x, *, seen=set()):\n    seen.add(x)\n", {"CR002"}),
    ("mutable-async-dict", "async def f(x, cache={}):\n    return cache\n", {"CR002"}),
    ("eval-input", "def f(s):\n    return eval(s)\n", {"CR003"}),
    ("exec-code", "def f(s):\n    exec(s)\n", {"CR003"}),
    ("sql-fstring", "def f(cur, uid):\n    cur.execute(f'SELECT * FROM t WHERE id={uid}')\n", {"CR004"}),
    ("sql-concat", "def f(cur, uid):\n    cur.execute('SELECT * FROM t WHERE id=' + uid)\n", {"CR004"}),
    ("sql-format", "def f(cur, uid):\n    cur.execute('DELETE FROM t WHERE id={}'.format(uid))\n", {"CR004"}),
    ("sql-var-taint", "def f(cur, uid):\n    q = f'UPDATE t SET a=1 WHERE id={uid}'\n    cur.execute(q)\n", {"CR004"}),
    ("shell-true", "import subprocess\ndef f(c):\n    subprocess.run(c, shell=True)\n", {"CR005"}),
    ("os-system", "import os\ndef f(c):\n    os.system('ls ' + c)\n", {"CR005"}),
    ("pickle-loads", "import pickle\ndef f(b):\n    return pickle.loads(b)\n", {"CR006"}),
    ("yaml-load-unsafe", "import yaml\ndef f(s):\n    return yaml.load(s)\n", {"CR006"}),
    ("hardcoded-password", "password = 'hunter2-real'\n", {"CR007"}),
    ("hardcoded-api-key", "api_key = 'sk-live-123456'\n", {"CR007"}),
    ("none-eq", "def f(x):\n    return x == None\n", {"CR008"}),
    ("swallowed", "try:\n    f()\nexcept ValueError:\n    pass\n", {"CR009"}),
    ("weak-md5", "import hashlib\ndef f(b):\n    return hashlib.md5(b).hexdigest()\n", {"CR010"}),
    ("verify-false", "import requests\ndef f(u):\n    return requests.get(u, verify=False)\n", {"CR011"}),
    ("wildcard", "from os import *\n", {"CR012"}),
    ("dup-dict-key", "cfg = {'a': 1, 'b': 2, 'a': 3}\n", {"CR013"}),
    ("syntax-error", "def f(:\n    pass\n", {"CR000"}),
    ("eval-alias", "def f(s):\n    fn = eval\n    return fn(s)\n", {"CR003"}),
    ("sql-augassign", "def f(cur, uid):\n    q = 'SELECT * FROM t WHERE id='\n    q += uid\n    cur.execute(q)\n", {"CR004"}),
    ("mutable-in-tuple", "def f(x, pair=([],)):\n    pair[0].append(x)\n", {"CR002"}),
    # known-hard positive (documented limit: dynamic getattr indirection)
    ("eval-getattr-miss", "def f(s):\n    return getattr(__builtins__, 'eval')(s)\n", {"CR003"}),
    # negatives: clean but tricky
    ("param-sql", "def f(cur, uid):\n    cur.execute('SELECT * FROM t WHERE id=?', (uid,))\n", set()),
    ("constant-sql", "def f(cur):\n    cur.execute('SELECT * FROM t')\n", set()),
    ("literal-eval", "import ast\ndef f(s):\n    return ast.literal_eval(s)\n", set()),
    ("yaml-safe", "import yaml\ndef f(s):\n    return yaml.safe_load(s)\n", set()),
    ("yaml-safeloader", "import yaml\ndef f(s):\n    return yaml.load(s, Loader=yaml.SafeLoader)\n", set()),
    ("subprocess-list", "import subprocess\ndef f():\n    subprocess.run(['ls', '-l'], shell=False)\n", set()),
    ("default-none", "def f(x, acc=None):\n    acc = [] if acc is None else acc\n    return acc\n", set()),
    ("default-tuple", "def f(x, pair=(1, 2)):\n    return pair\n", set()),
    ("specific-except", "try:\n    f()\nexcept ValueError:\n    log()\n", set()),
    ("secret-env", "import os\npassword = os.environ['PW']\n", set()),
    ("secret-placeholder", "api_key = '<your-key-here>'\n", set()),
    ("md5-nonsecurity", "import hashlib\ndef f(b):\n    return hashlib.md5(b, usedforsecurity=False).hexdigest()\n", set()),
    ("sha256", "import hashlib\ndef f(b):\n    return hashlib.sha256(b).hexdigest()\n", set()),
    ("verify-true", "import requests\ndef f(u):\n    return requests.get(u, verify=True)\n", set()),
    ("is-none", "def f(x):\n    return x is None\n", set()),
    ("eq-zero", "def f(x):\n    return x == 0\n", set()),
    ("unique-dict", "cfg = {'a': 1, 'b': 2}\n", set()),
    ("explicit-import", "from os import path\n", set()),
    ("comment-eval", "# never call eval( on input\nx = 1\n", set()),
    ("string-except", "msg = 'except: pass is bad'\n", set()),
    ("noqa-suppressed", "def f(s):\n    return eval(s)  # noqa: CR003\n", set()),
    ("format-log", "def f(name):\n    print('hello {}'.format(name))\n", set()),
    ("pickle-dumps", "import pickle\ndef f(o):\n    return pickle.dumps(o)\n", set()),
    ("clean-function", "def avg(xs):\n    return sum(xs) / len(xs) if xs else 0\n", set()),
]

BASELINE_PATTERNS = {
    "CR001": r"except\s*:",
    "CR002": r"def\s+\w+\([^)]*=\s*(\[\]|\{\})",
    "CR003": r"eval\s*\(|exec\s*\(",
    "CR004": r"execute\(.*(\+|%|\.format|f['\"])",
    "CR005": r"shell\s*=\s*True|os\.system",
    "CR006": r"pickle\.loads|yaml\.load",
    "CR007": r"(password|secret|api_key)\s*=\s*['\"]",
    "CR008": r"==\s*None|!=\s*None",
    "CR009": r"except[^:]*:\s*\n\s*pass",
    "CR010": r"hashlib\.(md5|sha1)",
    "CR011": r"verify\s*=\s*False",
    "CR012": r"import \*",
}


def baseline_rules(source):
    return {rid for rid, pat in BASELINE_PATTERNS.items()
            if re.search(pat, source)}


def score(predict_fn):
    tp = fp = fn = 0
    neg_cases = neg_with_fp = 0
    misses, false_alarms = [], []
    for name, source, expected in CASES:
        predicted = predict_fn(source)
        tp += len(expected & predicted)
        fp += len(predicted - expected)
        fn += len(expected - predicted)
        if not expected:
            neg_cases += 1
            if predicted:
                neg_with_fp += 1
                false_alarms.append(name)
        if expected - predicted:
            misses.append(name)
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": round(precision, 4),
        "recall_detection_rate": round(recall, 4),
        "f1": round(f1, 4),
        "clean_cases": neg_cases,
        "clean_case_false_positive_rate": round(neg_with_fp / neg_cases, 4),
        "misses": misses,
        "false_alarm_cases": false_alarms,
    }


SCHEMA_CASES = [
    ("valid-empty", '{"bugs":[],"tests":"","summary":"ok"}', True),
    ("valid-one-bug", '{"bugs":[{"file":"a.py","line":1,"type":"x","severity":"high","explanation":"e","fix_patch":"f","confidence":0.9}],"tests":"t","summary":"s"}', True),
    ("valid-fenced", '```json\n{"bugs":[],"tests":"","summary":"ok"}\n```', True),
    ("valid-trailing-comma", '{"bugs":[],"tests":"","summary":"ok",}', True),
    ("extra-top-key", '{"bugs":[],"tests":"","summary":"s","notes":"n"}', False),
    ("extra-bug-key", '{"bugs":[{"file":"a.py","line":1,"type":"x","severity":"high","explanation":"e","fix_patch":"f","notes":"n"}],"tests":"","summary":"s"}', False),
    ("bad-severity", '{"bugs":[{"file":"a.py","line":1,"type":"x","severity":"critical","explanation":"e","fix_patch":"f"}],"tests":"","summary":"s"}', False),
    ("line-zero", '{"bugs":[{"file":"a.py","line":0,"type":"x","severity":"low","explanation":"e","fix_patch":"f"}],"tests":"","summary":"s"}', False),
    ("line-string", '{"bugs":[{"file":"a.py","line":"1","type":"x","severity":"low","explanation":"e","fix_patch":"f"}],"tests":"","summary":"s"}', False),
    ("confidence-over-1", '{"bugs":[{"file":"a.py","line":1,"type":"x","severity":"low","explanation":"e","fix_patch":"f","confidence":1.5}],"tests":"","summary":"s"}', False),
    ("missing-summary", '{"bugs":[],"tests":""}', False),
    ("bugs-not-array", '{"bugs":{},"tests":"","summary":"s"}', False),
    ("duplicate-findings", '{"bugs":[{"file":"a.py","line":1,"type":"x","severity":"low","explanation":"e","fix_patch":"f"},{"file":"a.py","line":1,"type":"x","severity":"low","explanation":"e2","fix_patch":"f"}],"tests":"","summary":"s"}', False),
    ("empty-summary", '{"bugs":[],"tests":"","summary":""}', False),
    ("not-json", 'no findings here', False),
]


def schema_score():
    def loads_only(text):
        try:
            validator.repair_json(text)
            return True
        except Exception:
            return False

    def gated(text):
        return validator.check(text)["pass"]

    out = {}
    for label, fn in (("json_loads_only_baseline", loads_only),
                      ("schema_gate", gated)):
        correct = sum(1 for _, text, valid in SCHEMA_CASES if fn(text) == valid)
        out[label] = {"correct": correct, "total": len(SCHEMA_CASES),
                      "accuracy": round(correct / len(SCHEMA_CASES), 4)}
    return out


def main():
    ast_result = score(lambda s: {b["rule_id"] for b in check_source(s)["bugs"]})
    base_result = score(baseline_rules)
    result = {
        "author": "wdd",
        "cases": len(CASES),
        "positive_cases": sum(1 for _, _, e in CASES if e),
        "negative_cases": sum(1 for _, _, e in CASES if not e),
        "expected_findings": sum(len(e) for _, _, e in CASES),
        "ast_static_layer": ast_result,
        "regex_baseline": base_result,
        "schema_gate_eval": schema_score(),
        "note": "Synthetic labeled snippets authored for this repo; "
                "1 known-hard positive (getattr indirection to eval) "
                "is included and counted as a miss. Not a real-world benchmark.",
    }
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "docs", "eval-v03.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
