"""任意深度递归嵌套 AST 条件树 <-> 自然语言规则条件双向解析器（成员 A - M1 核心）

能力：
1. 原样无损解析 rule_export_规则清单.xlsx 全部 683 条自然语言条件（含无空格连接符如
   `收缩压大于等于160或舒张压大于等于100`、`疾病患有肝纤维化或疾病患有hepatic_fibrosis`）；
2. 支持任意深度圆括号嵌套（半角 `()` 与全角 `（）`），`且`(AND) 优先级高于 `或`(OR)；
3. 支持任意深度递归 AST 反向序列化为可读中文自然语言（供 B 端编辑器实时预览与 Excel 导出）；
4. 自动推导规则所属风险维度 `risk_group`、引用字段列表及结论参数缺失告警标志。
"""
from __future__ import annotations

import re
from typing import Any

from app.engine.normalizer import HBV_STATUS_ALIAS_MAP, HOBBY_ALIAS_MAP, SEVERITY_ALIAS_MAP, canonicalize_disease, coerce_bool
from app.schemas.common import ConditionAtomNode, ConditionGroupNode, ConditionNode, ConditionOperator

# 中文自然语言字段名 <-> 标准英文 key 双向字典（按中文长度降序匹配，防止前缀遮蔽）
CN_TO_FIELD_META: list[tuple[str, str, str, str]] = sorted(
    [
        ("TI-RADS分级", "tirads_grade", "int", "级"),
        ("是否有并发症", "has_complication", "bool", ""),
        ("孕期并发症", "pregnancy_complication", "bool", ""),
        ("肝功能正常", "liver_function_normal", "bool", ""),
        ("结节最大径", "nodule_max_diameter_mm", "float", "mm"),
        ("病情等级", "disease_grade", "int", "级"),
        ("病情程度", "disease_severity", "enum", ""),
        ("是否服药", "on_medication", "bool", ""),
        ("空腹血糖", "fasting_glucose_mmol_l", "float", "mmol/L"),
        ("乙肝状态", "hbv_status", "enum", ""),
        ("职业类别", "occupation_class", "int", "类"),
        ("确诊年数", "years_since_diagnosis", "float", "年"),
        ("是否怀孕", "is_pregnant", "bool", ""),
        ("伤残等级", "disability_grade", "int", "级"),
        ("是否吸烟", "is_smoking", "bool", ""),
        ("是否饮酒", "is_drinking", "bool", ""),
        ("收缩压", "systolic_bp", "int", "mmHg"),
        ("舒张压", "diastolic_bp", "int", "mmHg"),
        ("BMI", "bmi", "float", ""),
        ("疾病", "diseases", "disease_list", ""),
        ("年龄", "age", "int", "周岁"),
        ("爱好", "hobby", "enum", ""),
        ("性别", "gender", "enum", ""),
        ("身高", "height_cm", "float", "cm"),
        ("体重", "weight_kg", "float", "kg"),
    ],
    key=lambda x: len(x[0]),
    reverse=True,
)

FIELD_KEY_TO_META: dict[str, tuple[str, str, str]] = {
    key: (cn, vtype, unit) for cn, key, vtype, unit in CN_TO_FIELD_META
}

# 运算符匹配表（按长度降序）
CN_TO_OP: list[tuple[str, ConditionOperator]] = [
    ("大于等于", "gte"),
    ("小于等于", "lte"),
    ("未患有", "not_has"),
    ("不患有", "not_has"),
    ("不等于", "neq"),
    ("患有", "has"),
    ("等于", "eq"),
    ("大于", "gt"),
    ("小于", "lt"),
    (">=", "gte"),
    ("<=", "lte"),
    ("!=", "neq"),
    ("==", "eq"),
    ("≥", "gte"),
    ("≤", "lte"),
    ("≠", "neq"),
    (">", "gt"),
    ("<", "lt"),
    ("=", "eq"),
]

OP_TO_CN: dict[str, str] = {
    "has": "患有",
    "not_has": "未患有",
    "eq": "等于",
    "neq": "不等于",
    "gte": "大于等于",
    "lte": "小于等于",
    "gt": "大于",
    "lt": "小于",
}

_FIELD_PREFIX_PATTERN = "|".join(re.escape(item[0]) for item in CN_TO_FIELD_META)
# 仅当“且/或/AND/OR”后面紧跟左括号或已知标准字段名时才切分为逻辑连接符，避免误切疾病名内部字符
_CONNECTOR_SPLIT_RE = re.compile(
    rf"(?:\s+(?:且|或|AND|OR)\s+|(?:且|或)(?=\s*[\(（]|\s*(?:{_FIELD_PREFIX_PATTERN})))",
    flags=re.IGNORECASE,
)


def _tokenize_condition(raw: str) -> list[str]:
    """将自然语言条件串切分为 ['(', '<atom>', '且', '<atom>', ')', '或', '<atom>'] token 序列"""
    text = raw.strip().replace("（", "(").replace("）", ")")
    if not text:
        raise ValueError("规则命中条件不能为空")

    # 先分离左右括号为独立 token（注意保护可能出现在疾病英文名里的括号：仅当括号外侧符合逻辑边界时拆开）
    spaced: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "(":
            # 若前面是空白、开头、左括号或逻辑词“且/或”，视作逻辑左括号
            prev = text[:i].rstrip()
            if not prev or prev.endswith(("(", "且", "或", "D", "d", "R", "r")):
                spaced.append(" ( ")
                i += 1
                continue
        elif ch == ")":
            rest = text[i + 1 :].lstrip()
            if not rest or rest.startswith((")", "且", "或", "A", "a", "O", "o")):
                spaced.append(" ) ")
                i += 1
                continue
        spaced.append(ch)
        i += 1

    normalized = "".join(spaced)

    tokens: list[str] = []
    pos = 0
    while pos < len(normalized):
        while pos < len(normalized) and normalized[pos].isspace():
            pos += 1
        if pos >= len(normalized):
            break
        if normalized[pos] in ("(", ")"):
            tokens.append(normalized[pos])
            pos += 1
            continue

        # 查找下一个括号或合法连接符
        m = _CONNECTOR_SPLIT_RE.search(normalized, pos)
        next_paren_candidates = [idx for idx in (normalized.find(" (", pos), normalized.find(" )", pos)) if idx != -1]
        next_paren = min(next_paren_candidates) if next_paren_candidates else -1

        if m and (next_paren == -1 or m.start() < next_paren):
            atom_part = normalized[pos : m.start()].strip()
            if atom_part:
                tokens.append(atom_part)
            conn_raw = m.group(0).strip().upper()
            conn_token = "AND" if conn_raw in ("且", "AND") else "OR"
            tokens.append(conn_token)
            pos = m.end()
        elif next_paren != -1:
            atom_part = normalized[pos:next_paren].strip()
            if atom_part:
                tokens.append(atom_part)
            pos = next_paren
        else:
            atom_part = normalized[pos:].strip()
            if atom_part:
                tokens.append(atom_part)
            break

    return tokens


def _parse_single_atom(atom_str: str) -> ConditionAtomNode:
    s = atom_str.strip()
    matched_field_cn = None
    matched_key = None
    matched_vtype = None
    matched_unit = None

    for cn, key, vtype, unit in CN_TO_FIELD_META:
        if s.startswith(cn):
            matched_field_cn = cn
            matched_key = key
            matched_vtype = vtype
            matched_unit = unit
            rest = s[len(cn) :].strip()
            break
    else:
        raise ValueError(f"无法识别的条件字段前缀: {s!r}")

    matched_op: ConditionOperator | None = None
    val_raw = ""
    for op_cn, op_code in CN_TO_OP:
        if rest.startswith(op_cn):
            matched_op = op_code
            val_raw = rest[len(op_cn) :].strip()
            break

    if matched_op is None or val_raw == "":
        raise ValueError(f"无法解析条件算子或阈值: {s!r} (字段={matched_field_cn})")

    # 按字段类型转换阈值（原样保留疾病名称字符串，不做篡改）
    parsed_val: str | int | float | bool
    if matched_vtype == "int":
        num_f = float(val_raw)
        parsed_val = int(num_f) if num_f.is_integer() else num_f
    elif matched_vtype == "float":
        num_f = float(val_raw)
        parsed_val = int(num_f) if num_f.is_integer() else num_f
    elif matched_vtype == "bool":
        b = coerce_bool(val_raw)
        if b is None:
            raise ValueError(f"布尔字段 {matched_field_cn} 取值非法: {val_raw!r}")
        parsed_val = b
    elif matched_key == "disease_severity":
        parsed_val = SEVERITY_ALIAS_MAP.get(val_raw.lower(), SEVERITY_ALIAS_MAP.get(val_raw, val_raw))
    elif matched_key == "hbv_status":
        parsed_val = HBV_STATUS_ALIAS_MAP.get(val_raw, val_raw)
    elif matched_key == "hobby":
        parsed_val = HOBBY_ALIAS_MAP.get(val_raw, val_raw)
    else:
        parsed_val = val_raw

    return ConditionAtomNode(
        type="atom",
        field=matched_key,
        op=matched_op,
        value=parsed_val,
        unit=matched_unit or None,
    )


class _RecursiveDescentParser:
    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> str | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self, expected: str | None = None) -> str:
        tok = self.peek()
        if tok is None:
            raise ValueError("条件表达式意外结束")
        if expected is not None and tok != expected:
            raise ValueError(f"期望符号 {expected!r}，实际遇到 {tok!r}")
        self.pos += 1
        return tok

    def parse(self) -> ConditionGroupNode:
        node = self.parse_or()
        if self.peek() is not None:
            raise ValueError(f"条件表达式存在多余尾部内容: {self.tokens[self.pos:]}")
        if isinstance(node, ConditionAtomNode):
            return ConditionGroupNode(type="group", logic="AND", children=[node])
        return node

    def parse_or(self) -> ConditionNode:
        items: list[ConditionNode] = [self.parse_and()]
        while self.peek() == "OR":
            self.consume("OR")
            items.append(self.parse_and())
        if len(items) == 1:
            return items[0]
        return ConditionGroupNode(type="group", logic="OR", children=items)

    def parse_and(self) -> ConditionNode:
        items: list[ConditionNode] = [self.parse_primary()]
        while self.peek() == "AND":
            self.consume("AND")
            items.append(self.parse_primary())
        if len(items) == 1:
            return items[0]
        return ConditionGroupNode(type="group", logic="AND", children=items)

    def parse_primary(self) -> ConditionNode:
        tok = self.peek()
        if tok == "(":
            self.consume("(")
            inner = self.parse_or()
            self.consume(")")
            return inner
        if tok in (None, ")", "AND", "OR"):
            raise ValueError(f"条件语法错误，意外的符号: {tok!r}")
        atom_tok = self.consume()
        return _parse_single_atom(atom_tok)


def parse_condition_to_ast(raw_condition: str) -> ConditionGroupNode:
    """将自然语言条件串解析为任意深度递归嵌套 AST 根节点（根节点统一为 ConditionGroupNode）"""
    tokens = _tokenize_condition(raw_condition)
    return _RecursiveDescentParser(tokens).parse()


def ensure_group_root(node: ConditionNode) -> ConditionGroupNode:
    if isinstance(node, ConditionAtomNode):
        return ConditionGroupNode(type="group", logic="AND", children=[node])
    return node


def _format_atom_value_cn(field: str, value: Any) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def ast_to_condition_raw(node: ConditionNode, parent_logic: str | None = None) -> str:
    """将任意深度递归 AST 反序列化为可读自然语言条件串（嵌套异构逻辑组自动加括号）"""
    if isinstance(node, ConditionAtomNode):
        cn_name = FIELD_KEY_TO_META.get(node.field, (node.field, "str", ""))[0]
        op_cn = OP_TO_CN.get(node.op, node.op)
        val_cn = _format_atom_value_cn(node.field, node.value)
        return f"{cn_name}{op_cn}{val_cn}"

    if not node.children:
        return ""
    conn_cn = " 且 " if node.logic == "AND" else " 或 "
    rendered_children = [ast_to_condition_raw(ch, parent_logic=node.logic) for ch in node.children]
    joined = conn_cn.join(p for p in rendered_children if p)
    if parent_logic is not None and parent_logic != node.logic and len(rendered_children) > 1:
        return f"({joined})"
    return joined


def extract_referenced_fields(node: ConditionNode) -> list[str]:
    """提取 AST 条件树中引用的全部去重标准字段列表（保持出现顺序）"""
    seen: set[str] = set()
    ordered: list[str] = []

    def _walk(n: ConditionNode) -> None:
        if isinstance(n, ConditionAtomNode):
            if n.field not in seen:
                seen.add(n.field)
                ordered.append(n.field)
        else:
            for child in n.children:
                _walk(child)

    _walk(node)
    return ordered


def extract_referenced_diseases(node: ConditionNode) -> list[str]:
    """提取 AST 条件树中 `diseases has <X>` 引用的归一化标准疾病名称列表"""
    seen: set[str] = set()
    diseases: list[str] = []

    def _walk(n: ConditionNode) -> None:
        if isinstance(n, ConditionAtomNode):
            if n.field == "diseases" and n.op == "has":
                canon = canonicalize_disease(str(n.value))
                if canon and canon not in seen:
                    seen.add(canon)
                    diseases.append(canon)
        else:
            for child in n.children:
                _walk(child)

    _walk(node)
    return diseases


def derive_risk_group(rule_type: str, node: ConditionNode) -> str:
    """自动推导规则所属风险维度（对齐两层无冲突裁决的同风险维度优先级覆盖逻辑）"""
    fields = extract_referenced_fields(node)
    if rule_type == "投保规则":
        if "age" in fields:
            return "eligibility:age"
        if "occupation_class" in fields:
            return "eligibility:occupation"
        return "eligibility:general"

    diseases = extract_referenced_diseases(node)
    if diseases:
        return f"disease:{diseases[0]}"

    if "bmi" in fields or "weight_kg" in fields:
        return "metric:bmi"
    if "systolic_bp" in fields or "diastolic_bp" in fields:
        return "disease:高血压"
    if "fasting_glucose_mmol_l" in fields:
        return "disease:糖尿病"
    if fields:
        return f"metric:{fields[0]}"
    return "metric:general"


def check_has_param_warning(
    conclusion: str,
    extra_rate: float | None,
    exclusion_part: str | None,
    defer_months: int | None,
) -> bool:
    """检查规则结论与必填参数是否缺失（例如原库153条延期缺月数、15条加费缺比例、4条除外占位词）"""
    if conclusion == "加费承保" and (extra_rate is None or extra_rate <= 0):
        return True
    if conclusion == "延期承保" and (defer_months is None or defer_months <= 0):
        return True
    if conclusion == "除外责任":
        excl = (exclusion_part or "").strip()
        if not excl or excl in {"-", "除外相关疾病的治疗保险责任", "除外相关疾病治疗责任"}:
            return True
    return False
