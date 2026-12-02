"""
Sandboxed Python Execution Tracer (AST-Validated + sys.settrace).
Provides safe, step-by-step memory & stack-frame snapshots for educational
code visualization and synthesis execution verification without external deps.
"""
import ast
import io
import sys
from contextlib import redirect_stdout
from typing import Any, Dict, List, Optional, Set, Tuple


_ALLOWED_AST_NODES = (
    ast.Module,
    ast.Assign,
    ast.AugAssign,
    ast.AnnAssign,
    ast.Expr,
    ast.If,
    ast.For,
    ast.While,
    ast.Break,
    ast.Continue,
    ast.Pass,
    ast.Return,
    ast.Assert,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.Call,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Del,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Set,
    ast.Subscript,
    ast.Slice,
    ast.JoinedStr,
    ast.FormattedValue,
    ast.ListComp,
    ast.comprehension,
    ast.IfExp,
    # Operators
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.Is,
    ast.IsNot,
    ast.In,
    ast.NotIn,
    ast.And,
    ast.Or,
    ast.Not,
    ast.USub,
    ast.UAdd,
    # Allow safe method calls on basic containers (validated further below)
    ast.Attribute,
)

_SAFE_ATTRIBUTES: Set[str] = {
    "append",
    "extend",
    "pop",
    "insert",
    "remove",
    "clear",
    "count",
    "index",
    "sort",
    "reverse",
    "copy",
    "upper",
    "lower",
    "strip",
    "split",
    "join",
    "replace",
    "startswith",
    "endswith",
    "get",
    "keys",
    "values",
    "items",
    "update",
}

_FORBIDDEN_NAMES: Set[str] = {
    "open",
    "exec",
    "eval",
    "compile",
    "__import__",
    "globals",
    "locals",
    "vars",
    "dir",
    "getattr",
    "setattr",
    "delattr",
    "hasattr",
    "input",
    "breakpoint",
    "exit",
    "quit",
}


class SandboxSecurityError(ValueError):
    """Raised when user Python code contains disallowed AST syntax or unsafe calls."""


def _validate_ast_safety(tree: ast.AST) -> None:
    """Reject imports, dunder access, file/system calls, and unsupported AST syntax."""
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_AST_NODES):
            raise SandboxSecurityError(
                f"Disallowed Python syntax: {type(node).__name__} is not permitted in the beginner sandbox."
            )
        if isinstance(node, ast.Name):
            if node.id.startswith("__") or node.id in _FORBIDDEN_NAMES:
                raise SandboxSecurityError(f"Disallowed identifier or builtin: '{node.id}'.")
        elif isinstance(node, ast.FunctionDef):
            if node.name.startswith("__"):
                raise SandboxSecurityError(f"Disallowed function name: '{node.name}'.")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_") or node.attr not in _SAFE_ATTRIBUTES:
                raise SandboxSecurityError(
                    f"Attribute '.{node.attr}' is not allowed in the beginner sandbox."
                )


def _format_value(val: Any) -> str:
    """Compact human-readable repr capped for UI tables."""
    try:
        r = repr(val)
    except Exception:
        r = f"<{type(val).__name__}>"
    return r if len(r) <= 64 else r[:61] + "..."


def _build_safe_builtins(stdout_buf: io.StringIO) -> Dict[str, Any]:
    """Minimal safe builtins dictionary with captured print()."""
    def _safe_print(*args: Any, sep: str = " ", end: str = "\n") -> None:
        stdout_buf.write(sep.join(str(a) for a in args) + end)

    return {
        "print": _safe_print,
        "len": len,
        "range": range,
        "int": int,
        "float": float,
        "str": str,
        "bool": bool,
        "list": list,
        "tuple": tuple,
        "dict": dict,
        "set": set,
        "abs": abs,
        "min": min,
        "max": max,
        "sum": sum,
        "round": round,
        "enumerate": enumerate,
        "zip": zip,
        "sorted": sorted,
        "type": type,
        "True": True,
        "False": False,
        "None": None,
    }


def _snapshot_variables(
    local_map: Dict[str, Any],
    prev_values: Dict[str, Tuple[str, str]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Tuple[str, str]]]:
    """Extract sorted variable bindings and unique heap objects with diff flags."""
    variables: List[Dict[str, Any]] = []
    heap_seen: Dict[str, Dict[str, Any]] = {}
    current_sig: Dict[str, Tuple[str, str]] = {}

    for name, val in local_map.items():
        if name.startswith("__") or callable(val):
            continue
        addr = hex(id(val))
        val_repr = _format_value(val)
        type_name = type(val).__name__
        changed = prev_values.get(name) != (addr, val_repr)
        current_sig[name] = (addr, val_repr)

        variables.append({
            "name": name,
            "address": addr,
            "type": type_name,
            "value": val_repr,
            "changed": changed,
        })

        if addr not in heap_seen:
            heap_seen[addr] = {
                "address": addr,
                "type": type_name,
                "value": val_repr,
                "mutable": isinstance(val, (list, dict, set)),
            }

    return variables, list(heap_seen.values()), current_sig


def trace_python_execution(code: str, max_steps: int = 80) -> Dict[str, Any]:
    """
    Safely execute beginner Python code in an AST-validated sandbox and capture
    step-by-step stack/heap/stdout snapshots suitable for time-travel visualization.
    """
    source = (code or "").strip()
    if not source:
        return {
            "ok": False,
            "error": "No Python code provided to trace.",
            "steps": [],
            "stdout": "",
            "step_limit_reached": False,
        }
    if len(source) > 4000:
        return {
            "ok": False,
            "error": "Code snippet is too long (maximum 4000 characters).",
            "steps": [],
            "stdout": "",
            "step_limit_reached": False,
        }

    try:
        tree = ast.parse(source, mode="exec")
        _validate_ast_safety(tree)
    except SyntaxError as exc:
        return {
            "ok": False,
            "error": f"SyntaxError on line {exc.lineno or 1}: {exc.msg}",
            "steps": [],
            "stdout": "",
            "step_limit_reached": False,
        }
    except SandboxSecurityError as exc:
        return {
            "ok": False,
            "error": str(exc),
            "steps": [],
            "stdout": "",
            "step_limit_reached": False,
        }

    source_lines = source.splitlines()
    stdout_buf = io.StringIO()
    sandbox_globals: Dict[str, Any] = {"__builtins__": _build_safe_builtins(stdout_buf)}

    steps: List[Dict[str, Any]] = []
    prev_sigs: Dict[str, Dict[str, Tuple[str, str]]] = {}
    step_limit_reached = False
    target_filename = "<archalearn_sandbox>"

    class _StepLimitExceeded(RuntimeError):
        pass

    compiled = compile(tree, target_filename, "exec")

    def _tracer(frame, event, arg):
        nonlocal step_limit_reached
        if frame.f_code.co_filename != target_filename:
            return _tracer
        if event not in ("line", "return"):
            return _tracer

        if len(steps) >= max_steps:
            step_limit_reached = True
            raise _StepLimitExceeded(f"Stopped after {max_steps} execution steps (possible infinite loop).")

        lineno = frame.f_lineno
        func_name = "<module>" if frame.f_code.co_name == "<module>" else frame.f_code.co_name
        code_line = (
            source_lines[lineno - 1].strip()
            if 1 <= lineno <= len(source_lines)
            else ""
        )

        vars_list, heap_list, sig = _snapshot_variables(
            frame.f_locals,
            prev_sigs.get(func_name, {}),
        )
        prev_sigs[func_name] = sig

        step_entry: Dict[str, Any] = {
            "step": len(steps) + 1,
            "lineno": lineno,
            "event": event,
            "frame": func_name,
            "code_line": code_line,
            "variables": vars_list,
            "heap": heap_list,
            "stdout": stdout_buf.getvalue(),
        }
        if event == "return" and func_name != "<module>":
            step_entry["return_value"] = _format_value(arg)

        steps.append(step_entry)
        return _tracer

    runtime_error: Optional[str] = None
    prev_trace = sys.gettrace()
    try:
        sys.settrace(_tracer)
        with redirect_stdout(stdout_buf):
            exec(compiled, sandbox_globals, sandbox_globals)
    except _StepLimitExceeded as exc:
        runtime_error = str(exc)
    except Exception as exc:
        runtime_error = f"{type(exc).__name__}: {exc}"
    finally:
        sys.settrace(prev_trace)

    # Append final post-execution snapshot so last statement's mutation is visible
    final_vars, final_heap, _ = _snapshot_variables(sandbox_globals, prev_sigs.get("<module>", {}))
    steps.append({
        "step": len(steps) + 1,
        "lineno": len(source_lines),
        "event": "complete",
        "frame": "<module>",
        "code_line": "# Execution finished" if not runtime_error else f"# Stopped: {runtime_error}",
        "variables": final_vars,
        "heap": final_heap,
        "stdout": stdout_buf.getvalue(),
    })

    return {
        "ok": runtime_error is None,
        "error": runtime_error,
        "steps": steps,
        "total_steps": len(steps),
        "stdout": stdout_buf.getvalue(),
        "step_limit_reached": step_limit_reached,
        "final_variables": final_vars,
    }


def evaluate_python_snippet(code: str, check_code: Optional[str] = None) -> Dict[str, Any]:
    """
    Execute user Python code in the sandbox and optionally verify assertions from
    `check_code` in the same isolated namespace.
    """
    source = (code or "").strip()
    if not source:
        return {"passed": False, "error": "Empty code submission."}

    combined = source if not check_code else f"{source}\n{check_code}"
    result = trace_python_execution(combined, max_steps=120)
    return {
        "passed": bool(result["ok"]),
        "error": result.get("error"),
        "stdout": result.get("stdout", ""),
        "final_variables": result.get("final_variables", []),
        "total_steps": result.get("total_steps", 0),
    }
