#!/usr/bin/env python3
"""wdd: offline Python AST static-check layer for model21 code review.

Zero dependencies, no network, never imports or executes the analysed code
(ast.parse only). Output is the strict review JSON shape
{"bugs": [...], "tests": str, "summary": str} so it can be merged with /
used to cross-check LLM findings before they are reported.

False-positive controls (method only, inspired by Ruff/Bandit rule families;
no third-party code copied):
- SQL rule fires only at execute-like sinks, or on a variable that was
  assigned a dynamically built string containing SQL keywords.
- Secret rule ignores placeholders and environment lookups.
- `ast.literal_eval`, parameterised SQL, `yaml.safe_load`, list-form
  subprocess and `shell=False` are not flagged.
- Per-line suppression: `# noqa: CR003` or `# review-ignore: CR003`
  (comma-separated rule ids, or bare `# noqa` for all rules on that line).
"""
import ast
import json
import re
import sys

RULES = {
    "CR000": ("syntax-error", "high", 0.99, "Fix the syntax error so the file parses."),
    "CR001": ("bare-except", "medium", 0.95, "Catch a specific exception type instead of bare except:."),
    "CR002": ("mutable-default-argument", "high", 0.97, "Use None as the default and create the mutable value inside the function."),
    "CR003": ("eval-exec", "high", 0.95, "Remove eval/exec; parse data with ast.literal_eval or a real parser."),
    "CR004": ("sql-string-construction", "high", 0.92, "Use parameterised queries (placeholders + parameters), never string-built SQL."),
    "CR005": ("shell-execution", "high", 0.93, "Pass an argument list with shell=False; avoid os.system/os.popen."),
    "CR006": ("unsafe-deserialization", "high", 0.93, "Do not unpickle/marshal untrusted data; use yaml.safe_load / JSON."),
    "CR007": ("hardcoded-secret", "high", 0.85, "Load the secret from the environment or a secret store, not source code."),
    "CR008": ("none-equality-comparison", "low", 0.90, "Use `is None` / `is not None` instead of == / !=."),
    "CR009": ("swallowed-exception", "medium", 0.90, "Handle, log, or re-raise the exception instead of silently passing."),
    "CR010": ("weak-hash", "medium", 0.88, "Use hashlib.sha256+ (or a password KDF for passwords), not md5/sha1."),
    "CR011": ("tls-verify-disabled", "high", 0.95, "Remove verify=False; keep TLS certificate verification on."),
    "CR012": ("wildcard-import", "low", 0.90, "Import names explicitly instead of `from x import *`."),
    "CR013": ("duplicate-dict-key", "medium", 0.97, "Remove the duplicated dict key; the later value silently wins."),
}

SQL_KEYWORDS = re.compile(
    r"\b(select|insert|update|delete|drop|create|alter|replace)\b", re.I)
SECRET_NAME = re.compile(r"(password|passwd|secret|api[_-]?key|access[_-]?token|private[_-]?key)", re.I)
PLACEHOLDER = re.compile(r"^(\s*|x+|\*+|<[^>]*>|\$\{[^}]*\}|changeme|example|placeholder|your[-_ ].*|none|null)$", re.I)
SQL_SINKS = {"execute", "executemany", "executescript", "raw", "execute_sql"}
MUTABLE_CALLS = {"list", "dict", "set", "bytearray"}


def _suppressed(lines, lineno, rule_id):
    if not (1 <= lineno <= len(lines)):
        return False
    line = lines[lineno - 1]
    m = re.search(r"#\s*(?:noqa|review-ignore)\b(?::\s*([A-Za-z0-9_,\s]+))?", line)
    if not m:
        return False
    if not m.group(1):
        return True
    ids = {s.strip().upper() for s in m.group(1).split(",")}
    return rule_id in ids


def _is_dynamic_string(node):
    """True for f-strings / concatenation / % / .format() building a string."""
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(v, ast.FormattedValue) for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr in ("format", "format_map"):
        return True
    return False


def _string_parts(node):
    parts = []
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            parts.append(child.value)
    return " ".join(parts)


def _dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


class Checker(ast.NodeVisitor):
    def __init__(self, filename, lines):
        self.filename = filename
        self.lines = lines
        self.bugs = []
        self.sql_vars = set()  # names assigned dynamically-built SQL
        self.sql_text_vars = set()  # names holding SQL-looking text
        self.eval_aliases = set()  # names bound to eval/exec

    def add(self, rule_id, node, detail=""):
        lineno = getattr(node, "lineno", 1)
        if _suppressed(self.lines, lineno, rule_id):
            return
        type_name, severity, confidence, fix = RULES[rule_id]
        explanation = detail or type_name.replace("-", " ")
        self.bugs.append({
            "file": self.filename,
            "line": lineno,
            "type": type_name,
            "rule_id": rule_id,
            "severity": severity,
            "explanation": explanation,
            "fix_patch": fix,
            "confidence": confidence,
        })

    # -- assignments: SQL taint + hardcoded secrets -------------------------
    def _check_assign(self, targets, value, node):
        names = [t.id for t in targets if isinstance(t, ast.Name)]
        for name in names:
            if SQL_KEYWORDS.search(_string_parts(value)):
                self.sql_text_vars.add(name)
            if _is_dynamic_string(value) and SQL_KEYWORDS.search(_string_parts(value)):
                self.sql_vars.add(name)
            elif name in self.sql_vars and isinstance(value, ast.Constant):
                self.sql_vars.discard(name)
            if isinstance(value, ast.Name) and \
                    (value.id in ("eval", "exec") or value.id in self.eval_aliases):
                self.eval_aliases.add(name)
            elif name in self.eval_aliases:
                self.eval_aliases.discard(name)
            if SECRET_NAME.search(name) and isinstance(value, ast.Constant) \
                    and isinstance(value.value, str) \
                    and len(value.value) >= 4 \
                    and not PLACEHOLDER.match(value.value):
                self.add("CR007", node,
                         f"Hardcoded secret assigned to '{name}' in source code.")

    def visit_Assign(self, node):
        self._check_assign(node.targets, node.value, node)
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self._check_assign([node.target], node.value, node)
        self.generic_visit(node)

    def visit_AugAssign(self, node):
        if isinstance(node.target, ast.Name) and isinstance(node.op, ast.Add):
            name = node.target.id
            dynamic = not isinstance(node.value, ast.Constant)
            if dynamic and (name in self.sql_text_vars
                            or SQL_KEYWORDS.search(_string_parts(node.value))):
                self.sql_vars.add(name)
                self.sql_text_vars.add(name)
        self.generic_visit(node)

    # -- function defaults ---------------------------------------------------
    def _check_defaults(self, node):
        defaults = list(node.args.defaults) + \
            [d for d in node.args.kw_defaults if d is not None]
        for d in defaults:
            mutable = self._contains_mutable(d)
            if mutable:
                self.add("CR002", d,
                         "Mutable default argument is created once and shared across calls.")

    def _contains_mutable(self, node):
        if isinstance(node, (ast.List, ast.Dict, ast.Set,
                             ast.ListComp, ast.DictComp, ast.SetComp)):
            return True
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in MUTABLE_CALLS:
                return True
            if isinstance(node.func, ast.Name) and node.func.id in ("frozenset", "tuple"):
                return False  # immutable wrapper; contents are frozen by it
            return False
        return any(self._contains_mutable(child)
                   for child in ast.iter_child_nodes(node))

    def visit_FunctionDef(self, node):
        self._check_defaults(node)
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_Lambda = visit_FunctionDef

    # -- exceptions ----------------------------------------------------------
    def visit_ExceptHandler(self, node):
        if node.type is None:
            self.add("CR001", node,
                     "Bare except: also swallows KeyboardInterrupt/SystemExit and hides bugs.")
        if len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
            self.add("CR009", node, "Exception is silently swallowed with pass.")
        self.generic_visit(node)

    # -- comparisons / dicts / imports ---------------------------------------
    def visit_Compare(self, node):
        operands = [node.left] + list(node.comparators)
        for op, operand in zip(node.ops, node.comparators):
            pair = (node.left, operand)
            if isinstance(op, (ast.Eq, ast.NotEq)) and any(
                    isinstance(o, ast.Constant) and o.value is None for o in pair):
                self.add("CR008", node, "Comparison to None with ==/!= instead of is/is not.")
                break
        self.generic_visit(node)

    def visit_Dict(self, node):
        seen = set()
        for key in node.keys:
            if isinstance(key, ast.Constant):
                marker = (type(key.value).__name__, key.value)
                if marker in seen:
                    self.add("CR013", key, f"Duplicate dict key {key.value!r}.")
                seen.add(marker)
        self.generic_visit(node)

    def visit_ImportFrom(self, node):
        if any(alias.name == "*" for alias in node.names):
            self.add("CR012", node, f"Wildcard import from {node.module or '.'}.")
        self.generic_visit(node)

    # -- calls ----------------------------------------------------------------
    def visit_Call(self, node):
        dotted = _dotted(node.func)
        leaf = dotted.rsplit(".", 1)[-1] if dotted else ""

        if isinstance(node.func, ast.Name) and \
                (node.func.id in ("eval", "exec") or node.func.id in self.eval_aliases):
            self.add("CR003", node, f"{node.func.id}() executes arbitrary code (eval/exec or alias).")

        if leaf in SQL_SINKS and node.args:
            arg = node.args[0]
            if _is_dynamic_string(arg):
                self.add("CR004", node,
                         "SQL passed to execute-like sink is built by string interpolation/concatenation.")
            elif isinstance(arg, ast.Name) and arg.id in self.sql_vars:
                self.add("CR004", node,
                         f"SQL variable '{arg.id}' was built by string interpolation/concatenation.")

        if dotted in ("os.system", "os.popen"):
            self.add("CR005", node, f"{dotted}() runs a shell command string.")
        if dotted.startswith("subprocess.") or leaf == "Popen":
            for kw in node.keywords:
                if kw.arg == "shell" and isinstance(kw.value, ast.Constant) \
                        and kw.value.value is True:
                    self.add("CR005", node, "subprocess called with shell=True.")

        if dotted in ("pickle.loads", "pickle.load", "marshal.loads", "marshal.load",
                      "dill.loads", "cloudpickle.loads"):
            self.add("CR006", node, f"{dotted}() can execute code embedded in untrusted data.")
        if dotted == "yaml.load":
            loader_ok = any(
                kw.arg == "Loader" and "Safe" in _dotted(kw.value)
                for kw in node.keywords)
            if not loader_ok:
                self.add("CR006", node, "yaml.load without SafeLoader; use yaml.safe_load.")

        if dotted in ("hashlib.md5", "hashlib.sha1"):
            # usedforsecurity=False is the documented non-security escape hatch.
            exempt = any(kw.arg == "usedforsecurity"
                         and isinstance(kw.value, ast.Constant)
                         and kw.value.value is False for kw in node.keywords)
            if not exempt:
                self.add("CR010", node, f"{dotted}() is a weak hash for security use.")

        for kw in node.keywords:
            if kw.arg == "verify" and isinstance(kw.value, ast.Constant) \
                    and kw.value.value is False:
                self.add("CR011", node, "TLS verification disabled with verify=False.")

        self.generic_visit(node)


def check_source(source, filename="<input>.py"):
    """Return strict review JSON dict for one Python source string."""
    lines = source.splitlines()
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError as exc:
        checker = Checker(filename, lines)
        node = ast.Module(body=[], type_ignores=[])
        node.lineno = exc.lineno or 1
        checker.add("CR000", node, f"Syntax error: {exc.msg} (line {exc.lineno}).")
        bugs = checker.bugs
    else:
        checker = Checker(filename, lines)
        checker.visit(tree)
        bugs = checker.bugs
    # Same root cause once: dedupe identical (line, rule) keeping first.
    seen, unique = set(), []
    for bug in sorted(bugs, key=lambda b: (b["line"], b["rule_id"])):
        key = (bug["file"], bug["line"], bug["rule_id"])
        if key not in seen:
            seen.add(key)
            unique.append(bug)
    summary = (f"Offline AST check found {len(unique)} issue(s); "
               "deterministic rules, review each before merging."
               if unique else
               "Offline AST check found no issues; this does not prove the code is correct.")
    return {"bugs": unique, "tests": "", "summary": summary}


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    all_bugs = []
    for path in argv[1:]:
        with open(path, encoding="utf-8") as fh:
            all_bugs.extend(check_source(fh.read(), filename=path)["bugs"])
    result = {
        "bugs": all_bugs,
        "tests": "",
        "summary": f"Offline AST check found {len(all_bugs)} issue(s) in {len(argv) - 1} file(s).",
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if all_bugs else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
