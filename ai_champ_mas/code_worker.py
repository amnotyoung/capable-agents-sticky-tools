"""Trusted entry point inside the OS sandbox. Receives synthetic data, never secrets."""
import ast
import builtins
import json
import resource
import sys

ALLOWED = {"json", "csv", "io", "re", "math", "statistics", "collections", "itertools", "functools", "datetime", "decimal"}
BUILTINS = "abs all any bool dict enumerate filter float int isinstance issubclass len list map max min next range repr reversed round set slice sorted str sum tuple zip Exception ValueError TypeError KeyError IndexError StopIteration AssertionError object type print".split()


def check_source(code):
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [node.module] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names]
            if any(not name or name.split('.')[0] not in ALLOWED for name in names):
                raise ValueError("import outside declared library surface")
            if isinstance(node, ast.ImportFrom) and (node.level or any(a.name.startswith('_') for a in node.names)):
                raise ValueError("private import")
        if isinstance(node, ast.Attribute) and (node.attr.startswith('_') or node.attr in {"now", "today", "utcnow"}):
            raise ValueError("private or wall-clock attribute")
        if isinstance(node, ast.Name) and (node.id.startswith('__') or node.id in {"open", "eval", "exec", "compile", "globals", "locals", "vars", "getattr", "setattr", "delattr", "input", "help", "breakpoint"}):
            raise ValueError("operation outside declared runtime")
        if isinstance(node, (ast.AsyncFunctionDef, ast.Await, ast.ClassDef)):
            raise ValueError("async and class definitions are outside this initial runtime")
    return tree


def run(request):
    codes = request["codes"]
    executed = []
    stack = []
    real_import = builtins.__import__

    def safe_import(name, *args, **kwargs):
        if name.split('.')[0] not in ALLOWED:
            raise ValueError("import not allowed")
        return real_import(name, *args, **kwargs)

    def invoke(key, payload):
        if key not in codes or len(stack) >= 8 or key in stack:
            raise ValueError("unknown or cyclic dependency")
        check_source(codes[key])
        scope = {"__builtins__": {name: getattr(builtins, name) for name in BUILTINS},
                 "use_artifact": invoke}
        scope["__builtins__"]["__import__"] = safe_import
        stack.append(key)
        executed.append(key)
        try:
            exec(compile(codes[key], "<artifact>", "exec"), scope)
            if not callable(scope.get("solve")):
                raise ValueError("define solve(payload)")
            return scope["solve"](payload)
        finally:
            stack.pop()

    value = invoke(request["entry"], request["payload"])
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
    if len(encoded) > 64000:
        raise ValueError("result too large")
    return {"ok": True, "value": value, "executed": list(dict.fromkeys(executed))}


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (131072, 131072))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    request = json.loads(sys.stdin.read(262144))
    # User print() is captured separately; it cannot spoof the protocol response.
    original = sys.stdout
    sys.stdout = sys.stderr
    try:
        result = run(request)
    except BaseException as error:
        result = {"ok": False, "error": type(error).__name__ + ": " + str(error)[:300], "executed": []}
    original.write(json.dumps(result, ensure_ascii=False, allow_nan=False))
