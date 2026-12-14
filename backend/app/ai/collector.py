"""投保要素多轮对话状态机的核心领域逻辑（成员B / M2）。

设计边界：
- 本文件只做“采集与归一化”，不产出任何核保结论；
- 9 项核心投保要素对齐课程《投保要素.xlsx》与 samples/01 字段字典；
- 所有解析均为确定性 Python 规则，无需外部大模型或网络；
- 客户档案结构严格使用 app.schemas.common.CustomerProfile（M0 冻结契约）。

9 项核心投保要素：
1 年龄  2 性别  3 职业(名称+1~6类)  4 身高  5 体重
6 是否吸烟  7 是否饮酒  8 疾病/健康告知  9 病情细节(严重度/血压/服药等)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import ValidationError

from app.ai.disease_branches import ALL_BRANCHES, get_branch, normalize_disease_name
from app.schemas.common import CustomerProfile

# ---------------------------------------------------------------------------
# 1. 9 项核心投保要素定义 —— 每轮最多追问 2 项，总轮次目标 5~10 轮
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ElementSpec:
    key: str
    label: str
    question: str
    fields: tuple[str, ...]


ELEMENTS: tuple[ElementSpec, ...] = (
    ElementSpec("age", "年龄", "请问您的年龄是多少周岁？", ("age",)),
    ElementSpec("gender", "性别", "请问您的性别是男性还是女性？", ("gender",)),
    ElementSpec("occupation", "职业", "请问您的职业是什么？例如办公室文员、软件工程师、建筑工人。", ("occupation_name", "occupation_class")),
    ElementSpec("height_weight", "身高体重", "请问您的身高和体重分别是多少？例如 175cm、70kg。", ("height_cm", "weight_kg")),
    ElementSpec("smoking", "吸烟情况", "请问您平时吸烟吗？（回答“是/否”即可）", ("is_smoking",)),
    ElementSpec("drinking", "饮酒情况", "请问您平时饮酒吗？（回答“是/否”即可）", ("is_drinking",)),
    ElementSpec("diseases", "疾病/健康告知", "请问您目前或既往是否有疾病、结节或体检异常？没有可回答“无”。", ("diseases",)),
    ElementSpec("disease_detail", "病情细节", "请问相关疾病或体检异常的严重程度如何？是否服药、有无并发症？如有血压/血糖数值也请一并提供。", ("disease_detail",)),
    ElementSpec("product", "意向产品", "请问您更关注哪类保障：寿险、健康险、重疾险还是意外险？", ("product",)),
)

ELEMENT_BY_KEY: dict[str, ElementSpec] = {e.key: e for e in ELEMENTS}

# 病情细节要素在客户档案中对应的标准字段（disease_detail 是虚拟要素 key）
DISEASE_DETAIL_FIELDS: tuple[str, ...] = (
    "disease_severity", "disease_grade", "systolic_bp", "diastolic_bp",
    "on_medication", "has_complication", "tirads_grade",
    "nodule_max_diameter_mm", "fasting_glucose_mmol_l", "hbv_status",
    "liver_function_normal", "years_since_diagnosis",
)

_PRODUCT_ELEMENT_KEY = "product"

# 疾病树采集状态在 CustomerProfile.extra_lab_metrics 中的保留键（不新增独立档案结构）
DISEASE_TREE_META_KEY = "_disease_tree"


def _get_disease_tree_state(profile: CustomerProfile) -> dict[str, Any]:
    raw = profile.extra_lab_metrics.get(DISEASE_TREE_META_KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def _set_disease_tree_answer(profile: CustomerProfile, disease: str, key: str, value: Any) -> None:
    metrics = dict(profile.extra_lab_metrics)
    tree = _get_disease_tree_state(profile)
    tree.setdefault(disease, {})[key] = value
    metrics[DISEASE_TREE_META_KEY] = tree
    profile.extra_lab_metrics = metrics


def _disease_tree_answer(profile: CustomerProfile, disease: str, key: str) -> Any:
    return _get_disease_tree_state(profile).get(disease, {}).get(key)



def profile_field_to_element(field: str) -> str:
    if field in DISEASE_DETAIL_FIELDS:
        return "disease_detail"
    return field


# ---------------------------------------------------------------------------
# 2. 职业文本 -> 1~6 类映射（兜底规则表； user 可继续自然语言补充）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OccupationRule:
    keywords: tuple[str, ...]
    occupation_class: int
    normalized_name: str


# 分类思路：1 类低风险内勤/专业技术；2 类外勤/轻体力；3 类农林牧渔/体力；
# 4 类高空/井下/机械；5 类矿业/爆破/高危作业；6 类特高危（爆破/潜水/高压电等）。
OCCUPATION_RULES: tuple[OccupationRule, ...] = (
    OccupationRule(("软件工程师", "程序员", "开发工程师", "测试工程师", "架构师", "数据分析师"), 1, "软件工程师"),
    OccupationRule(("医生", "护士", "教师", "律师", "会计", "出纳", "公务员", "文员", "行政", "人事", "财务", "秘书"), 1, "办公室文员"),
    OccupationRule(("科学研究", "研究员", "实验室", "设计师", "工程师", "摄影师", "编辑", "记者"), 1, "专业技术/内勤人员"),
    OccupationRule(("销售", "业务员", "导购", "客服", "客户经理", "保险代理人", "房产中介"), 2, "销售/外勤人员"),
    OccupationRule(("厨师", "服务员", "美容师", "理发师", "司机", "驾驶员", "快递员", "外卖员", "饲养员"), 2, "服务/驾驶人员"),
    OccupationRule(("农民", "农林", "渔业", "牧民", "养殖", "种植", "伐木", "园丁"), 3, "农林牧渔业人员"),
    OccupationRule(("建筑工人", "泥瓦工", "木工", "电工", "水暖工", "焊工", "维修工", "安装工", "搬运工"), 4, "建筑/安装工人"),
    OccupationRule(("高空", "架子工", "塔吊", "起重", "矿工", "井下", "爆破", "瓦斯", "潜水", "船长", "渔民", "消防员", "警察", "特警", "军人"), 5, "高危作业人员"),
    OccupationRule(("爆破工程师", "炸药", "核电站", "核工业", "深海潜水", "跳伞", "驯兽", "马术", "铅矿", "放射"), 6, "特种高危作业人员"),
)

_OCCUPATION_CLASS_WORDS = {
    1: ("1类", "一类", "一类职业", "1类职业"),
    2: ("2类", "二类", "二类职业", "2类职业"),
    3: ("3类", "三类", "三类职业", "3类职业"),
    4: ("4类", "四类", "四类职业", "4类职业"),
    5: ("5类", "五类", "五类职业", "5类职业"),
    6: ("6类", "六类", "六类职业", "6类职业"),
}


def map_occupation(text: str) -> dict[str, Any]:
    """将中文职业文本映射为 (occupation_name, occupation_class)。

    优先识别用户显式声明的“x类职业”；否则按关键词最长匹配。
    """
    raw = (text or "").strip()
    if not raw:
        return {"occupation_name": None, "occupation_class": None, "matched_keyword": None}

    explicit: int | None = None
    for cls, words in _OCCUPATION_CLASS_WORDS.items():
        for word in words:
            if word in raw:
                explicit = cls
                break
        if explicit is not None:
            break
    if explicit is not None:
        name = re.split(r"[，,。；;（(]", raw)[0].strip() or raw
        return {"occupation_name": name[:40], "occupation_class": explicit, "matched_keyword": None}

    best: OccupationRule | None = None
    best_len = 0
    best_keyword: str | None = None
    for rule in OCCUPATION_RULES:
        for keyword in rule.keywords:
            if keyword in raw and len(keyword) > best_len:
                best, best_len, best_keyword = rule, len(keyword), keyword
    if best is not None:
        return {
            "occupation_name": best.normalized_name,
            "occupation_class": best.occupation_class,
            "matched_keyword": best_keyword,
        }
    cleaned = re.split(r"[，,。；;]", raw)[0].strip()
    return {"occupation_name": cleaned[:40] or raw[:40], "occupation_class": None, "matched_keyword": None}


# ---------------------------------------------------------------------------
# 3. BMI 自动计算
# ---------------------------------------------------------------------------

def calculate_bmi(height_cm: float | None, weight_kg: float | None) -> float | None:
    if not height_cm or not weight_kg or height_cm <= 0 or weight_kg <= 0:
        return None
    meters = height_cm / 100.0
    return round(weight_kg / (meters * meters), 1)


# ---------------------------------------------------------------------------
# 4. 中文自然语言 -> CustomerProfile 增量补丁（确定性抽取，不调用大模型）
# ---------------------------------------------------------------------------

_SEVERITY_MAP = {"轻度": "轻度", "轻微": "轻度", "mild": "轻度", "中度": "中度", "moderate": "中度", "重度": "重度", "严重": "重度", "severe": "重度"}

_NO_DISEASE_WORDS = ("无疾病", "没有疾病", "无既往病史", "无慢性病", "身体健康无异常", "没有异常", "无异常", "没有任何疾病", "无病")


def _find_number(text: str, pattern: str) -> float | None:
    m = re.search(pattern, text, flags=re.IGNORECASE)
    if not m:
        return None
    try:
        return float(m.group(1))
    except (TypeError, ValueError):
        return None


def _detect_bool(text: str, positive_patterns: tuple[str, ...], negative_patterns: tuple[str, ...]) -> bool | None:
    for pattern in negative_patterns:
        if re.search(pattern, text, flags=re.IGNORECASE):
            return False
    for pattern in positive_patterns:
        if re.search(pattern, text, flags=re.IGNORECASE):
            return True
    return None


def extract_profile_patch(text: str, current: CustomerProfile) -> dict[str, Any]:
    """从一轮用户输入中抽取可识别的投保要素补丁。

    只输出 CustomerProfile 中已冻结的标准字段 key；未识别的字段不返回。
    """
    content = (text or "").strip()
    patch: dict[str, Any] = {}

    # --- 年龄 ---
    age = _find_number(content, r"(?:年龄|今年|周岁|我)\s*(\d{1,3})\s*岁")
    if age is None:
        age = _find_number(content, r"(\d{1,3})\s*岁")
    if age is not None and 0 < age <= 120:
        patch["age"] = int(age)

    # --- 性别 ---
    if re.search(r"男性|男[_ ]?\||gender\s*[:：]?\s*男|我是男", content, re.IGNORECASE):
        patch["gender"] = "男性"
    elif re.search(r"女性|女[_ ]?\||gender\s*[:：]?\s*女|我是女", content, re.IGNORECASE):
        patch["gender"] = "女性"

    # --- 身高 / 体重 ---
    height = _find_number(content, r"(?:身高|height)\s*[:：]?\s*(\d{2,3}(?:\.\d+)?)\s*(?:cm|CM|厘米|公分)?")
    if height is not None and 80 <= height <= 230:
        patch["height_cm"] = height
    weight = _find_number(content, r"(?:体重|weight)\s*[:：]?\s*(\d{2,3}(?:\.\d+)?)\s*(?:kg|KG|公斤|千克)?")
    if weight is not None and 20 <= weight <= 250:
        patch["weight_kg"] = weight

    # --- 吸烟 / 饮酒 ---
    smoking = _detect_bool(
        content,
        (r"吸烟", r"抽烟", r"烟龄", r"一天[^\d]{0,4}\d+支烟"),
        (r"不吸烟", r"不抽烟", r"没抽过烟", r"从不吸烟", r"无吸烟", r"不吸烟不喝酒"),
    )
    if smoking is not None:
        patch["is_smoking"] = smoking
    drinking = _detect_bool(
        content,
        (r"饮酒", r"喝酒", r"酒龄", r"经常喝"),
        (r"不饮酒", r"不喝酒", r"没喝过酒", r"从不喝酒", r"无饮酒"),
    )
    if drinking is not None:
        patch["is_drinking"] = drinking

    # --- 职业（显式职业词优先；纯“x类”仅在无健康话题干扰时采信）---
    has_occupation_intent = bool(
        re.search(r"职业|工作|任职|岗位|我是(?!男|女)", content)
    )
    if not has_occupation_intent:
        known_occupation_keywords = tuple(
            kw for rule in OCCUPATION_RULES for kw in rule.keywords
        ) + ("办公室文员", "白领", "文员")
        has_occupation_intent = any(kw in content for kw in known_occupation_keywords)
    if not has_occupation_intent and re.search(r"[1-6]类|[一二三四五六]类", content):
        has_occupation_intent = not re.search(
            r"疾病|结节|体检|异常|高血压|糖尿病|身高|体重|吸烟|抽烟|喝酒|饮酒|血压|级",
            content,
        )
    if has_occupation_intent:
        occ = map_occupation(content)
        if occ["occupation_name"]:
            patch["occupation_name"] = occ["occupation_name"]
        if occ["occupation_class"] is not None:
            patch["occupation_class"] = occ["occupation_class"]

    # --- 疾病 / 健康告知 ---
    _extract_diseases(content, current, patch)

    # --- 病情细节（本模块只采集，不判定）---
    for word_cn, word_norm in _SEVERITY_MAP.items():
        if re.search(rf"(?:轻度|轻微|中度|重度|严重|mild|moderate|severe)?[^，。；]{{0,6}}{re.escape(word_cn)}", content, re.IGNORECASE):
            if re.search(rf"{re.escape(word_cn)}", content, re.IGNORECASE):
                patch["disease_severity"] = word_norm
                break
    grade = _find_number(content, r"高血压\s*(\d)\s*级|病情\s*(\d)\s*级")
    if grade is not None and 1 <= grade <= 3:
        patch["disease_grade"] = int(grade)
    sys_bp = _find_number(content, r"收缩压\s*[:：]?\s*(\d{2,3})|血压\s*(\d{2,3})\s*[/／]")
    if sys_bp is not None and 70 <= sys_bp <= 260:
        patch["systolic_bp"] = int(sys_bp)
    dia_bp = _find_number(content, r"舒张压\s*[:：]?\s*(\d{2,3})|低压\s*[:：]?\s*(\d{2,3})|血压\s*\d{2,3}\s*[/／]\s*(\d{2,3})")
    if dia_bp is not None and 40 <= dia_bp <= 160:
        patch["diastolic_bp"] = int(dia_bp)
    glucose = _find_number(content, r"(?:空腹血糖|血糖)\s*[:：]?\s*(\d{1,2}(?:\.\d+)?)")
    if glucose is not None and 2 <= glucose <= 30:
        patch["fasting_glucose_mmol_l"] = glucose
    tirads = _find_number(content, r"(?:TI-?RADS|ti-?rads)\s*[:：]?\s*(\d)\s*类?")
    if tirads is None and "甲状腺结节" in content:
        tirads = _find_number(content, r"甲状腺结节\s*[:：]?\s*(\d)\s*类")
    if tirads is not None and 1 <= tirads <= 6:
        patch["tirads_grade"] = int(tirads)
    nodule = _find_number(content, r"(?:结节|最大径|直径)\s*[:：]?\s*(\d{1,2}(?:\.\d+)?)\s*mm")
    if nodule is not None and 0 < nodule <= 100:
        patch["nodule_max_diameter_mm"] = nodule
    years = _find_number(content, r"(?:确诊|患病|发现)\s*(\d{1,2}(?:\.\d+)?)\s*年")
    if years is not None and 0 <= years <= 80:
        patch["years_since_diagnosis"] = years
    if re.search(r"大三阳", content):
        patch["hbv_status"] = "big_three_positive"
    elif re.search(r"小三阳", content):
        patch["hbv_status"] = "small_three_positive"
    if re.search(r"肝功能正常", content):
        patch["liver_function_normal"] = True
    elif re.search(r"肝功能异常", content):
        patch["liver_function_normal"] = False

    on_med = _detect_bool(content, (r"正在服药", r"长期服药", r"有服药", r"需要吃药", r"服用药物"), (r"未服药", r"不吃药", r"没服药", r"无服药"))
    if on_med is not None:
        patch["on_medication"] = on_med
    complication = _detect_bool(content, (r"有并发症", r"并发症", r"合并症"), (r"无并发症", r"没有并发症", r"无合并症"))
    if complication is not None:
        patch["has_complication"] = complication

    return patch


def _extract_diseases(content: str, current: CustomerProfile, patch: dict[str, Any]) -> None:
    """疾病 normalize：只做名称归一与去重，不做分级判定。"""
    known_terms = tuple(ALL_BRANCHES.keys()) + (
        "脂肪肝", "高血压", "糖尿病", "甲状腺结节", "乙肝", "乙型肝炎", "小三阳", "大三阳",
        "高血脂", "血脂异常", "冠心病", "心脏病", "脑梗", "哮喘", "慢性支气管炎", "结核",
        "肾炎", "肾结石", "胆结石", "胆囊息肉", "胃息肉", "肠息肉", "乳腺结节", "肺结节",
        "胰腺回声增强", "QRS时限增宽", "屈光不正", "脂肪瘤", "囊肿", "痛风", "甲状腺功能异常",
        "贫血", "血小板减少", "肝功异常", "转氨酶升高", "血糖偏高", "血压偏高", "心肌缺血",
        "心律失常", "房颤", "乙肝携带", "丙肝", "梅毒", "艾滋", "恶性肿瘤", "原位癌",
    )
    found: list[str] = []
    for term in known_terms:
        if term in content:
            found.append("乙型病毒性肝炎" if term in ("乙肝", "乙型肝炎", "乙肝携带") else term)

    explicit_none = any(word in content for word in _NO_DISEASE_WORDS) and not found
    if explicit_none:
        patch["diseases"] = []
        return

    for alias, canonical in (
        ("乙肝", "乙型病毒性肝炎"), ("乙型肝炎", "乙型病毒性肝炎"), ("小三阳", "乙型病毒性肝炎"),
        ("大三阳", "乙型病毒性肝炎"), ("高血脂", "血脂异常"), ("血糖偏高", "血糖异常"),
        ("血压偏高", "血压异常"), ("肝功异常", "肝功能异常"), ("转氨酶升高", "肝功能异常"),
    ):
        if canonical in found and alias in content:
            break
    normalized: list[str] = []
    for name in found:
        if name in ("小三阳", "大三阳"):
            patch["hbv_status"] = "small_three_positive" if name == "小三阳" else "big_three_positive"
        mapped = "乙型病毒性肝炎" if name in ("乙肝", "乙型肝炎", "小三阳", "大三阳", "乙肝携带") else name
        if mapped not in normalized:
            normalized.append(mapped)
    branch_disease = normalize_disease_name(content)
    if branch_disease and branch_disease not in normalized:
        normalized.append(branch_disease)
    merged = list(dict.fromkeys([*(current.diseases or []), *normalized]))
    if merged or found:
        patch["diseases"] = merged


def validate_patch(patch: dict[str, Any], base: CustomerProfile) -> CustomerProfile:
    """将补丁合并进档案并用冻结 Pydantic 模型校验，未知/非法 key 直接忽略。"""
    merged = base.model_dump()
    known_keys = set(CustomerProfile.model_fields.keys())
    for key, value in patch.items():
        if key in known_keys:
            merged[key] = value
    try:
        return CustomerProfile.model_validate(merged)
    except ValidationError:
        return base


# ---------------------------------------------------------------------------
# 4.1 疾病树状追问：触发、答案解析与问题生成（增量扩展，不改动原核心流程）
# ---------------------------------------------------------------------------

def _is_yes(text: str) -> bool:
    t = text.strip()
    if re.search(r"无[^，。；]{0,6}(受损|异常|症状|并发症|复发|不适|感染)", t):
        return False
    return bool(re.search(r"^(是|有|正常|已|已切除|已治愈|已痊愈|无症状|是的|嗯|对|yes|true)", t, re.IGNORECASE))


def _is_no(text: str) -> bool:
    t = text.strip()
    if re.search(r"无[^，。；]{0,6}(受损|异常|症状|并发症|复发|不适|感染)", t):
        return True
    return bool(re.search(r"^(否|无|没有|未|不是|不|没|未愈|未切除|未治愈|no|false)", t, re.IGNORECASE))


def _extract_heart_rate(text: str) -> int | None:
    m = re.search(r"(\d{2,3})\s*(?:次|bpm|/分|次/分)?", text, re.IGNORECASE)
    return int(m.group(1)) if m and 40 <= int(m.group(1)) <= 220 else None


def _record_answer_to_profile(profile: CustomerProfile, disease: str, key: str, answer: str) -> None:
    """把疾病树回答写入统一客户档案：能进标准字段的进标准字段，其余进 extra_lab_metrics。"""
    normalized_answer = answer.strip()
    _set_disease_tree_answer(profile, disease, key, normalized_answer)

    standard_mapping: dict[str, Callable[[str], dict[str, Any]]] = {
        "disease_severity": lambda a: {"disease_severity": next((s for s in ("轻度", "中度", "重度") if s in a), None)},
        "severity": lambda a: {"disease_severity": {"轻微": "轻度", "中度": "中度", "严重": "重度"}.get(a, None)},
        "disease_grade": lambda a: {"disease_grade": int(m.group(1)) if (m := re.search(r"(\d)", a)) else None},
        "on_medication": lambda a: {"on_medication": _is_yes(a) if _is_yes(a) or _is_no(a) else None},
        "has_complication": lambda a: {"has_complication": _is_no(a) if "无" in a or "没有" in a else (_is_yes(a) if _is_yes(a) else None)},
        "tirads_grade": lambda a: {"tirads_grade": int(m.group(1)) if (m := re.search(r"(\d)", a)) else None},
        "nodule_max_diameter_mm": lambda a: {"nodule_max_diameter_mm": float(m.group(1)) if (m := re.search(r"(\d+(?:\.\d+)?)", a)) else None},
        "fasting_glucose_mmol_l": lambda a: {"fasting_glucose_mmol_l": float(m.group(1)) if (m := re.search(r"(\d+(?:\.\d+)?)", a)) else None},
        "hbv_status": lambda a: {"hbv_status": "small_three_positive" if "小三阳" in a else ("big_three_positive" if "大三阳" in a else None)},
        "liver_function_normal": lambda a: {"liver_function_normal": _is_yes(a) if _is_yes(a) or _is_no(a) else None},
        "years_since_normal": lambda a: {"years_since_diagnosis": float(m.group(1)) if (m := re.search(r"(\d+(?:\.\d+)?)", a)) else None},
    }
    mapper = standard_mapping.get(key)
    if mapper:
        for field, value in mapper(normalized_answer).items():
            if value is not None:
                setattr(profile, field, value)
    elif key == "heart_rate_bpm":
        hr = _extract_heart_rate(normalized_answer)
        if hr is not None:
            metrics = dict(profile.extra_lab_metrics)
            metrics["heart_rate_bpm"] = hr
            profile.extra_lab_metrics = metrics


def disease_branch_questions(profile: CustomerProfile, max_questions: int = 2) -> list[str]:
    """从当前疾病树状态中挑出最多 max_questions 个下一层问题（整体受每轮 1~2 题约束）。"""
    questions: list[str] = []
    for disease in profile.diseases or []:
        spec = get_branch(disease)
        if not spec:
            continue
        active_key: str | None = None
        for idx, stage in enumerate(spec.get("stages", [])):
            key = stage["key"]
            if _disease_tree_answer(profile, disease, key) is None:
                active_key = key
                break
        if active_key is None:
            continue
        for stage in spec["stages"]:
            if stage["key"] == active_key:
                questions.append(f"[{disease}] {stage['question']}")
                break
        if len(questions) >= max_questions:
            break
    return questions


def apply_disease_tree_answers(content: str, profile: CustomerProfile) -> bool:
    """解析本轮回答中能识别的疾病树答案；返回是否至少写入了一个答案。"""
    text = (content or "").strip()
    if not text or not profile.diseases:
        return False
    applied = False
    for disease in profile.diseases:
        spec = get_branch(disease)
        if not spec:
            continue
        for stage in spec.get("stages", []):
            key = stage["key"]
            if _disease_tree_answer(profile, disease, key) is not None:
                continue
            options = stage.get("options")
            matched = next((opt for opt in options if opt in text), None) if options else None
            if matched:
                _record_answer_to_profile(profile, disease, key, matched)
                applied = True
                break
            for follow in spec.get("keyword_followups", []):
                if follow.get("key") != key:
                    continue
                if any(word in text for word in follow.get("match", ())):
                    _record_answer_to_profile(profile, disease, key, text)
                    applied = True
                    break
            if applied:
                break
            # 数字型回答（心率、血糖、结节大小、分级等）优先于通用“是/否”
            if key == "heart_rate_bpm" and _extract_heart_rate(text) is not None:
                _record_answer_to_profile(profile, disease, key, text)
                applied = True
                break
            if key in ("tirads_grade", "nodule_max_diameter_mm", "fasting_glucose_mmol_l", "disease_grade"):
                if re.search(r"\d", text):
                    _record_answer_to_profile(profile, disease, key, text)
                    applied = True
                    break
            # 通用“是/否”回答仅用于当前激活问题，避免覆盖其它疾病节点
            if _is_yes(text) or _is_no(text):
                _record_answer_to_profile(profile, disease, key, text)
                applied = True
                break
        if applied:
            break
    return applied



# ---------------------------------------------------------------------------
# 5. 要素完备度与缺项追问
# ---------------------------------------------------------------------------

def _element_is_filled(element_key: str, profile: CustomerProfile, product_code: str | None) -> bool:
    if element_key == _PRODUCT_ELEMENT_KEY:
        return bool(product_code)
    if element_key == "disease_detail":
        return any(getattr(profile, f, None) is not None for f in DISEASE_DETAIL_FIELDS)
    spec = ELEMENT_BY_KEY[element_key]
    if element_key == "occupation":
        return profile.occupation_name is not None and profile.occupation_class is not None
    if element_key == "height_weight":
        return profile.height_cm is not None and profile.weight_kg is not None
    return all(getattr(profile, f, None) is not None for f in spec.fields)


def compute_completeness(
    profile: CustomerProfile,
    product_code: str | None,
    entry_mode: str,
    disease_questions: list[str] | None = None,
) -> tuple[float, list[str]]:
    """完备度 = 已填核心要素数 / 当前模式需采集要素数（0~100，保留 1 位小数）。

    若有未答完的疾病树问题，则把 disease_detail 视为缺项，确保追问优先于确认。
    """
    required = [e.key for e in ELEMENTS if not (entry_mode == "PRODUCT_FIRST" and e.key == _PRODUCT_ELEMENT_KEY)]
    pending_disease = bool(disease_questions)
    filled: list[str] = []
    missing: list[str] = []
    for key in required:
        is_filled = _element_is_filled(key, profile, product_code)
        if key == "disease_detail" and pending_disease:
            is_filled = False
        (filled if is_filled else missing).append(key)
    score = round(len(filled) / len(required) * 100, 1) if required else 100.0
    return score, missing


def _needs_detail(profile: CustomerProfile) -> bool:
    return bool(profile.diseases) and not _element_is_filled("disease_detail", profile, None)


def next_questions(
    profile: CustomerProfile,
    missing: list[str],
    turn_count: int,
    max_turns: int = 10,
) -> list[str]:
    """按优先级选出本轮 1~2 个问题，保证整体 5~10 轮内可完成。"""
    follow_up_first = _needs_detail(profile) and "disease_detail" in missing
    ordered = list(missing)
    if follow_up_first:
        ordered.remove("disease_detail")
        ordered.insert(0, "disease_detail")

    if turn_count <= 1:
        selected = ordered[:2]
    elif turn_count >= max_turns - 1:
        selected = ordered[:2]
    else:
        remaining = len(ordered)
        slots = 1 if remaining <= 2 else 2
        selected = ordered[:slots]

    if not selected:
        return []
    return [ELEMENT_BY_KEY[key].question for key in selected if key in ELEMENT_BY_KEY]


def make_turn_reply(questions: list[str], ready: bool, profile: CustomerProfile) -> str:
    """生成结构化对话回复文本（无核保结论、无风险判定）。"""
    if ready:
        summary_parts = [
            f"{age}岁" if (age := profile.age) is not None else "",
            profile.gender or "",
            profile.occupation_name or "",
        ]
        summary = "、".join(part for part in summary_parts if part)
        return (
            f"投保要素已采集完整（{summary}）。客户档案草稿已生成，可提交成员A规则引擎进行核保评估。"
            "注意：本模块仅负责信息采集，不输出核保结论。"
        )
    if not questions:
        return "已收到您的补充信息，正在核对要素完整性，请稍候。"
    prefix = "已收到，信息已记录。为了完善客户档案，请回答以下问题：\n"
    return prefix + "\n".join(f"{idx}. {q}" for idx, q in enumerate(questions, 1))
