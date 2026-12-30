"""极简 JSON Schema 子集校验器（无第三方依赖）。

支持关键字：type / properties / required / additionalProperties / items /
enum / const / minLength / maxLength / pattern / minimum / maximum /
minItems / maxItems / oneOf。未知关键字忽略，不做静默放行之外的花活。
"""

from __future__ import annotations

import re
from typing import Any, Iterable

_PY_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "boolean": (bool,),
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def type_ok(value: Any, expected: str) -> bool:
    if expected == "number":
        return _is_number(value)
    if expected == "integer":
        return _is_integer(value)
    if expected == "null":
        return value is None
    if expected in _PY_TYPES:
        return isinstance(value, _PY_TYPES[expected])
    return True


def validate(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    """返回错误信息列表；空列表表示通过。"""
    errors: list[str] = []
    _validate(value, schema, path, errors)
    return errors


def _validate(value: Any, schema: dict[str, Any], path: str, errors: list[str]) -> None:
    if not isinstance(schema, dict):
        return

    if "oneOf" in schema:
        branches = schema["oneOf"]
        if not isinstance(branches, list):
            errors.append(f"{path}: oneOf 必须是数组")
        else:
            if not any(not validate(value, branch, path) for branch in branches if isinstance(branch, dict)):
                errors.append(f"{path}: 不满足 oneOf 任一分支")
            return

    expected = schema.get("type")
    if expected is not None:
        variants = expected if isinstance(expected, list) else [expected]
        if not any(type_ok(value, str(item)) for item in variants):
            errors.append(f"{path}: 类型应为 {variants}，实际为 {type(value).__name__}")
            return

    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: 取值必须为 {schema['const']!r}")
    if "enum" in schema and isinstance(schema["enum"], list) and value not in schema["enum"]:
        errors.append(f"{path}: 取值必须是 {schema['enum']} 之一，实际 {value!r}")

    if isinstance(value, str):
        min_len = schema.get("minLength")
        max_len = schema.get("maxLength")
        if isinstance(min_len, int) and len(value) < min_len:
            errors.append(f"{path}: 长度不足 {min_len}")
        if isinstance(max_len, int) and len(value) > max_len:
            errors.append(f"{path}: 长度超过 {max_len}")
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and pattern:
            try:
                if re.search(pattern, value) is None:
                    errors.append(f"{path}: 不匹配正则 {pattern}")
            except re.error as exc:
                errors.append(f"{path}: 正则无法编译 ({exc})")

    if _is_number(value):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if _is_number(minimum) and value < minimum:
            errors.append(f"{path}: 小于最小值 {minimum}")
        if _is_number(maximum) and value > maximum:
            errors.append(f"{path}: 大于最大值 {maximum}")

    if isinstance(value, list):
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                _validate(item, items, f"{path}[{index}]", errors)
        min_items = schema.get("minItems")
        max_items = schema.get("maxItems")
        if isinstance(min_items, int) and len(value) < min_items:
            errors.append(f"{path}: 至少 {min_items} 项")
        if isinstance(max_items, int) and len(value) > max_items:
            errors.append(f"{path}: 至多 {max_items} 项")

    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, list):
            for key in required:
                if key not in value:
                    errors.append(f"{path}: 缺少必填字段 {key}")
        properties = schema.get("properties") or {}
        extra_policy = schema.get("additionalProperties", True)
        for key, child in value.items():
            child_path = f"{path}.{key}"
            if key in properties:
                _validate(child, properties[key], child_path, errors)
            elif extra_policy is False:
                errors.append(f"{path}: 不允许的字段 {key}")


def collect(errors: Iterable[str], limit: int = 20) -> str:
    """把错误列表折成一段可读文本（最多 limit 条）。"""
    items = list(errors)
    if not items:
        return ""
    shown = items[:limit]
    suffix = f"\n… 另有 {len(items) - limit} 条" if len(items) > limit else ""
    return "\n".join(shown) + suffix
