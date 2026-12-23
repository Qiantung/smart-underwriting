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

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import ValidationError

from app.ai.disease_branches import ALL_BRANCHES, get_branch, normalize_disease_name
from app.schemas.common import CustomerProfile

CHAT_EXTRACTION_SYSTEM_PROMPT = """你是智能预核保系统的投保要素采集助手。只抽取客户明确陈述的事实并输出 JSON 对象，严禁推断核保结论或编造信息。字段必须来自 CustomerProfile。输出结构为 {\"profile_patch\": {}, \"questions\": []}。年龄用整数，性别为男性或女性，身高 cm、体重 kg，疾病为字符串数组，未知字段不输出。"""

# 大模型单轮超时（秒）。配合 max_retries=0，端点不可达时快速失败并回退正则，
# 避免默认重试策略把单轮拖到 10s 以上、让多轮对话看起来像卡死。
LLM_TIMEOUT_SECONDS = 8.0


def _llm_profile_patch(content: str, current: CustomerProfile, pending_elements: list[str] | None) -> dict[str, Any]:
    """调用大模型做 JSON-Mode 结构化抽取；任何异常都返回空补丁，交由正则兜底。

    网络层参数按“快速失败”配置：连接 3s、总超时 8s、不重试。
    OpenAI SDK 默认 max_retries=2 且 connect 超时 5s，一旦端点不可达会串行重试，
    单轮可拖到 11s，多轮对话会被误判为“服务卡死”。
    """
    if "PYTEST_CURRENT_TEST" not in os.environ:
        try:
            from dotenv import load_dotenv
            from app.core.config import BACKEND_DIR
            load_dotenv(BACKEND_DIR / ".env", override=True)
        except Exception:
            pass
    api_key = os.getenv("LLM_API_KEY", "")
    if not api_key or api_key.lower().startswith("your_api_key"):
        return {}
    try:
        import openai
        from openai import OpenAI

        base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        model_name = os.getenv("LLM_CHAT_MODEL", "gpt-4o-mini")
        client_kwargs: dict[str, Any] = {
            "api_key": api_key,
            "base_url": base_url,
            "timeout": LLM_TIMEOUT_SECONDS,
            "max_retries": 0,
        }
        if any(d in base_url.lower() for d in (".aliyuncs.com", ".cn/", ".deepseek.com", ".volces.com")) and hasattr(openai, "DefaultHttpxClient"):
            client_kwargs["http_client"] = openai.DefaultHttpxClient(trust_env=False, timeout=LLM_TIMEOUT_SECONDS)

        create_kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": CHAT_EXTRACTION_SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps({
                    "customer_profile": current.model_dump(mode="json"),
                    "user_message": content,
                    "missing_elements": pending_elements or [],
                }, ensure_ascii=False)},
            ],
            "temperature": 0,
            "response_format": {"type": "json_object"},
        }
        is_qwen3 = "qwen3" in model_name.lower()
        client = OpenAI(**client_kwargs)
        try:
            response = client.chat.completions.create(
                **create_kwargs,
                **({"extra_body": {"enable_thinking": False}} if is_qwen3 else {}),
            )
        except openai.BadRequestError as bad_req:
            if is_qwen3 and "enable_thinking" in str(bad_req):
                response = client.chat.completions.create(**create_kwargs)
            else:
                raise
        result = json.loads(response.choices[0].message.content or "{}")
        patch = result.get("profile_patch", {}) if isinstance(result, dict) else {}
        return patch if isinstance(patch, dict) else {}
    except Exception:
        return {}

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
    纯“3类/三类”这类无职业名称的分级词不产生职业名称，避免把 TI-RADS 3类
    之类的医学分级误写成 occupation_name="3类"。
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
        if re.fullmatch(r"(?:[1-6]|[一二三四五六])\s*类(?:职业)?", name):
            # 只有类别没有职业名称：只回填类别，不编造名称。
            return {"occupation_name": None, "occupation_class": explicit, "matched_keyword": None}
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


# 各类“伪连字符”（U+2010~U+2015、U+2212、全角减号、小连字符）统一成 ASCII "-"，
# 避免 OCR 粘贴/PDF 复制出的 "TI‑RADS" 因连字符不同而漏识别。
_HYPHEN_CHARS = re.compile(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212\uff0d\ufe63]")


def _normalize_content(text: str) -> str:
    """统一连字符与空白，仅用于解析，不改变落库原文。"""
    return _HYPHEN_CHARS.sub("-", (text or "").strip())


# TI-RADS 分级：兼容 "TI-RADS 3类""TIRADS3类""tirads 3""TI - RADS 3 级" 等写法。
_TIRADS_PATTERN = re.compile(
    r"(?:TI\s*-\s*RADS|TIRADS|TI\s+RADS)\s*(?:分级|分类)?\s*[:：]?\s*([1-6])\s*(?:类|级)?",
    re.IGNORECASE,
)
# 同句已出现甲状腺/结节语境时，允许省略 TI-RADS 前缀直接说“3类”。
_TIRADS_BARE_CLASS = re.compile(r"(?<![\d.])([1-6])\s*(?:类|级)(?![0-9])")

_NODULE_PATTERN = re.compile(
    r"(?:最大径|长径|直径|大小|结节(?:最大径)?)[^\d]{0,8}(\d+(?:\.\d+)?)\s*(mm|毫米|cm|厘米)",
    re.IGNORECASE,
)


def parse_tirads_grade(text: str, allow_bare: bool = False) -> int | None:
    """解析 TI-RADS 分级（1~6 类）。

    allow_bare=True 时（已确认在甲状腺结节追问上下文中）允许客户只答“3类”。
    """
    content = _normalize_content(text)
    m = _TIRADS_PATTERN.search(content)
    if m:
        return int(m.group(1))
    if allow_bare or re.search(r"甲状腺|结节|TIRADS|RADS", content, re.IGNORECASE):
        bare = _TIRADS_BARE_CLASS.search(content)
        if bare:
            return int(bare.group(1))
    return None


def parse_nodule_diameter_mm(text: str) -> float | None:
    """解析结节最大径并统一换算成毫米（cm/厘米 ×10）。"""
    m = _NODULE_PATTERN.search(_normalize_content(text))
    if not m:
        return None
    value = float(m.group(1))
    if m.group(2).lower() in ("cm", "厘米"):
        value *= 10
    return round(value, 1) if 0 < value <= 200 else None


# 通用要素的“显式锚点”：命中这些词才允许在疾病树追问上下文中继续解析通用字段，
# 避免把 “TI-RADS 3类”“最大径8毫米” 里的数字/类别字符串误当成年龄、职业等。
_GENERIC_ANCHORS = re.compile(
    r"身高|体重|公斤|千克|\d+\s*(?:cm|厘米|公分|kg|斤)"
    r"|周岁|年龄|今年\s*\d"
    r"|职业|职务|岗位|工作|任职"
    r"|吸烟|抽烟|烟龄|饮酒|喝酒|酒龄"
    r"|性别|男性|女性|我是男|我是女",
    re.IGNORECASE,
)


def _in_disease_tree_context(profile: CustomerProfile, pending_elements: list[str] | None) -> bool:
    """当前轮是否处在疾病树追问上下文中（由上一轮 missing_elements 携带 disease_detail 判定）。"""
    if "disease_detail" not in (pending_elements or ()):
        return False
    return bool(profile.diseases)


def _only_occupation_class_token(text: str) -> bool:
    """判断输入是否只是“3类/三类”这类裸类别词（既无职业名称也无“职业”二字）。"""
    return bool(
        re.fullmatch(
            r"\s*(?:[1-6]|[一二三四五六])\s*类\s*",
            _normalize_content(text),
        )
    )


# 疾病树回答允许直接写入的标准字段白名单（即“病情细节”要素对应的字段）。
_DISEASE_TREE_STANDARD_FIELDS: frozenset[str] = frozenset(DISEASE_DETAIL_FIELDS)


def _pending_disease_tree_keys(profile: CustomerProfile) -> list[str]:
    """返回当前疾病树里“最早尚未回答”的阶段 key 列表（每个疾病取一个）。"""
    keys: list[str] = []
    for disease in profile.diseases or []:
        spec = get_branch(disease)
        if not spec:
            continue
        for stage in spec.get("stages", []):
            key = stage["key"]
            if _disease_tree_answer(profile, disease, key) is None:
                keys.append(key)
                break
    return keys


def _extract_disease_tree_fields(text: str, active_keys: list[str] | None = None) -> dict[str, Any]:
    """抽取疾病树节点的标准字段答案（不依赖通用要素规则）。

    数值/分级型节点只要句子里有明确锚点（TI-RADS、最大径、血压、血糖等）就采集，
    支持一句话同时回答多个分层问题；“是/否”型节点只写当前激活的那个，避免连锁污染。
    """
    content = _normalize_content(text)
    patch: dict[str, Any] = {}

    def wanted(key: str) -> bool:
        return active_keys is None or key in active_keys

    # 甲状腺结节追问上下文：允许客户只说“3类”。
    tirads = parse_tirads_grade(content, allow_bare="tirads_grade" in (active_keys or ()))
    if tirads is not None and 1 <= tirads <= 6 and wanted("tirads_grade"):
        patch["tirads_grade"] = int(tirads)

    nodule = parse_nodule_diameter_mm(content)
    if nodule is not None:
        patch["nodule_max_diameter_mm"] = nodule

    grade = _find_number(content, r"(?:高血压|病情|分级)\s*(\d)\s*级")
    if grade is not None and 1 <= grade <= 3:
        patch["disease_grade"] = int(grade)

    for word_cn, word_norm in _SEVERITY_MAP.items():
        if word_cn in content.lower() and wanted("disease_severity"):
            patch["disease_severity"] = word_norm
            break

    sys_bp = _find_number(content, r"收缩压\s*[:：]?\s*(\d{2,3})|血压\s*(\d{2,3})\s*[/／]")
    if sys_bp is not None and 70 <= sys_bp <= 260:
        patch["systolic_bp"] = int(sys_bp)
    dia_bp = _find_number(content, r"舒张压\s*[:：]?\s*(\d{2,3})|低压\s*[:：]?\s*(\d{2,3})|血压\s*\d{2,3}\s*[/／]\s*(\d{2,3})")
    if dia_bp is not None and 40 <= dia_bp <= 160:
        patch["diastolic_bp"] = int(dia_bp)

    glucose = _find_number(content, r"(?:空腹血糖|血糖)\s*[:：]?\s*(\d{1,2}(?:\.\d+)?)")
    if glucose is not None and 2 <= glucose <= 30 and wanted("fasting_glucose_mmol_l"):
        patch["fasting_glucose_mmol_l"] = glucose

    if wanted("hbv_status"):
        if "大三阳" in content:
            patch["hbv_status"] = "big_three_positive"
        elif "小三阳" in content:
            patch["hbv_status"] = "small_three_positive"

    if wanted("liver_function_normal"):
        if re.search(r"肝功能正常|肝功能无异常|无肝功能异常|没有肝功能异常", content):
            patch["liver_function_normal"] = True
        elif re.search(r"肝功能异常", content):
            patch["liver_function_normal"] = False

    on_med = _detect_bool(
        content,
        (r"正在服药", r"长期服药", r"有服药", r"需要吃药", r"服用药物", r"规律服药"),
        (r"未服药", r"不吃药", r"没服药", r"无服药", r"未用药"),
    )
    if on_med is not None and wanted("on_medication"):
        patch["on_medication"] = on_med

    complication_text = re.sub(r"(?:无|没有|有|伴有|并)?(?:妊娠|孕期)(?:并发症|合并症)", "", content)
    if wanted("has_complication") and (
        re.search(r"并发症|合并症", complication_text)
        or content.strip() in {"否", "没有", "无", "是", "有"}
    ):
        complication = _detect_bool(
            complication_text,
            (r"有并发症", r"有[^，。；]{0,8}(?:并发症|合并症)"),
            (r"无[^，。；]{0,8}(?:并发症|合并症)", r"没有[^，。；]{0,8}(?:并发症|合并症)", r"无合并症"),
        )
        if complication is None and content.strip() in {"否", "没有", "无"}:
            complication = False
        elif complication is None and content.strip() in {"是", "有"}:
            complication = True
        if complication is not None:
            patch["has_complication"] = complication

    years = _find_number(content, r"(?:确诊|患病|发现|已)\s*(\d{1,2}(?:\.\d+)?)\s*年")
    if years is not None and 0 <= years <= 80 and wanted("years_since_diagnosis"):
        patch["years_since_diagnosis"] = years

    return patch


def _detect_bool(text: str, positive_patterns: tuple[str, ...], negative_patterns: tuple[str, ...]) -> bool | None:
    for pattern in negative_patterns:
        if re.search(pattern, text, flags=re.IGNORECASE):
            return False
    for pattern in positive_patterns:
        if re.search(pattern, text, flags=re.IGNORECASE):
            return True
    return None


_CN_DIGITS = {
    "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
    "六": 6, "七": 7, "八": 8, "九": 9, "十": 10,
}


def _find_disability_grade(text: str) -> int | None:
    """抽取 1–10 级伤残等级；未提及“伤残/残疾”时不误判血压分级或职业类别。"""
    if not re.search(r"伤残|残疾", text):
        return None
    patterns = (
        r"(?:伤残|残疾)(?:等级|级别|程度)?\s*(?:为|是|[:：])?\s*([1-9]|10|[一二三四五六七八九十])\s*级",
        r"([1-9]|10|[一二三四五六七八九十])\s*级\s*(?:伤残|残疾)",
    )
    for pattern in patterns:
        m = re.search(pattern, text)
        if not m:
            continue
        token = m.group(1)
        value = _CN_DIGITS.get(token) or (int(token) if token.isdigit() else None)
        if value is not None and 1 <= value <= 10:
            return value
    return None


def _merge_patch(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """把 override（大模型结果）叠加到 base（正则结果）之上，实现“大模型优先”。

    - 标量字段：override 非空即覆盖 base；
    - diseases：双方取并集，避免大模型漏抽导致已识别的疾病被清空；
    - extra_lab_metrics：保留 base 里由确定性规则写入的标记（如 _health_disclosed）。
    """
    merged = dict(base)
    for key, value in override.items():
        if value is None:
            continue
        if key == "diseases" and isinstance(value, list):
            existing = merged.get("diseases")
            if isinstance(existing, list):
                merged[key] = list(dict.fromkeys([*existing, *value]))
            else:
                merged[key] = value
            continue
        if key == "extra_lab_metrics" and isinstance(value, dict):
            existing = merged.get("extra_lab_metrics")
            merged[key] = {**value, **existing} if isinstance(existing, dict) else value
            continue
        merged[key] = value
    return merged


def extract_profile_patch(text: str, current: CustomerProfile, pending_elements: list[str] | None = None) -> dict[str, Any]:
    """从一轮用户输入中抽取可识别的投保要素补丁。

    只输出 CustomerProfile 中已冻结的标准字段 key；未识别的字段不返回。

    疾病树优先：当上一轮追问的是 disease_detail 且档案里已有疾病时，本轮输入默认
    视为对疾病树问题的回答，先抽取疾病树字段，并阻断通用要素解析抢占内容；只有命中
    显式通用锚点（身高/体重/年龄/职业/吸烟等）时才允许通用解析继续。
    """
    # 先跑确定性的正则状态机（保底完整、不会漏字段）
    content = _normalize_content(text)
    tree_context = _in_disease_tree_context(current, pending_elements)
    allow_generic = (not tree_context) or bool(_GENERIC_ANCHORS.search(content))

    # 疾病树字段优先抽取，避免同一句话里的数字先被通用规则吃掉。
    tree_patch: dict[str, Any] = {}
    if tree_context:
        tree_patch = _extract_disease_tree_fields(content, _pending_disease_tree_keys(current))

    patch: dict[str, Any] = {}
    if not allow_generic:
        # 阻断通用解析：疾病树追问上下文里只保留疾病树可直接落库的标准字段，
        # 疾病名称本身仍允许在同一句里被补充（例如“TI-RADS 3类，另外还有脂肪肝”）。
        _extract_diseases(content, current, patch)
    patch.update(tree_patch)

    if not allow_generic:
        llm_patch = _llm_profile_patch(content, current, pending_elements)
        llm_patch = {k: v for k, v in llm_patch.items() if k in _DISEASE_TREE_STANDARD_FIELDS}
        return _merge_patch(patch, llm_patch)

    # --- 年龄 ---
    age = _find_number(content, r"(?:年龄|今年|周岁|我)\s*(\d{1,3})\s*岁")
    if age is None and (not pending_elements or "age" in pending_elements):
        age = _find_number(content, r"(\d{1,3})\s*岁")
    if age is None and re.fullmatch(r"\d{1,3}", content) and (not pending_elements or "age" in pending_elements):
        age = float(content)
    if age is not None and 0 < age <= 120:
        patch["age"] = int(age)

    # --- 性别 ---
    if re.search(r"男性|男[_ ]?\||gender\s*[:：]?\s*男|我是男", content, re.IGNORECASE) or (content in {"男", "先生"} and (not pending_elements or "gender" in pending_elements)):
        patch["gender"] = "男性"
    elif re.search(r"女性|女[_ ]?\||gender\s*[:：]?\s*女|我是女", content, re.IGNORECASE) or (content in {"女", "女士"} and (not pending_elements or "gender" in pending_elements)):
        patch["gender"] = "女性"

    # --- 身高 / 体重 ---
    height = _find_number(content, r"(?:身高|height)\s*[:：]?\s*(\d{2,3}(?:\.\d+)?)\s*(?:cm|CM|厘米|公分)?")
    if height is None and (not pending_elements or "height_weight" in pending_elements):
        height = _find_number(content, r"(\d{2,3}(?:\.\d+)?)\s*(?:cm|厘米|公分)")
    if height is None and (not pending_elements or "height_weight" in pending_elements):
        meters = _find_number(content, r"(1\.\d{1,2})\s*m(?:\b|$)")
        height = meters * 100 if meters is not None else None
    if height is not None and 80 <= height <= 230:
        patch["height_cm"] = height
    weight = _find_number(content, r"(?:体重|weight)\s*[:：]?\s*(\d{2,3}(?:\.\d+)?)\s*(?:kg|KG|公斤|千克)?")
    if weight is None and (not pending_elements or "height_weight" in pending_elements):
        weight = _find_number(content, r"(\d{2,3}(?:\.\d+)?)\s*(?:kg|公斤|千克)")
    if weight is None:
        jin = _find_number(content, r"(\d{2,3}(?:\.\d+)?)\s*斤")
        weight = jin * 0.5 if jin is not None else None
    if weight is not None and 20 <= weight <= 250:
        patch["weight_kg"] = weight

    # --- 吸烟 / 饮酒 ---
    first_habit_pending = next(
        (
            "smoking" if k in ("smoking", "is_smoking") else "drinking"
            for k in (pending_elements or ())
            if k in ("smoking", "is_smoking", "drinking", "is_drinking")
        ),
        None,
    )
    smoking = _detect_bool(
        content,
        (r"吸烟", r"抽烟", r"烟龄", r"一天[^\d]{0,4}\d+支烟"),
        (r"不吸烟", r"不抽烟", r"没抽过烟", r"从不吸烟", r"无吸烟", r"不吸烟不喝酒"),
    )
    if smoking is None and (
        content == "不抽"
        or (
            content in {"是", "否", "有", "没有", "从不"}
            and (not pending_elements or first_habit_pending == "smoking")
        )
    ):
        smoking = content in {"是", "有"}
    if smoking is not None:
        patch["is_smoking"] = smoking
    drinking = _detect_bool(
        content,
        (r"饮酒", r"喝酒", r"酒龄", r"经常喝"),
        (r"不饮酒", r"不喝酒", r"没喝过酒", r"从不喝酒", r"无饮酒"),
    )
    if drinking is None and (
        content == "不喝"
        or (
            content in {"是", "否", "有", "没有", "从不"}
            and (not pending_elements or first_habit_pending == "drinking")
        )
    ):
        drinking = content in {"是", "有"}
    if drinking is not None:
        patch["is_drinking"] = drinking

    # --- 职业（显式职业词优先；剔除“平时喜欢潜水”等爱好子句后再匹配职业，避免误改职业类别且不漏同句真实职业）---
    occ_content = re.sub(
        r"(?:爱好|嗜好|喜欢|业余|平时|周末|闲暇)[^，,。；;]{0,12}(?:潜水|跳伞|蹦极|攀岩|滑翔|赛车|高山滑雪|翼装|极限运动|越野摩托|冲浪)",
        "",
        content,
    ).strip()
    has_occupation_intent = bool(
        re.search(r"职业|工作|任职|岗位|我是(?!男|女)", occ_content)
    )
    if not has_occupation_intent and occ_content:
        known_occupation_keywords = tuple(
            kw for rule in OCCUPATION_RULES for kw in rule.keywords
        ) + ("办公室文员", "白领", "文员")
        has_occupation_intent = any(kw in occ_content for kw in known_occupation_keywords)
    if not has_occupation_intent and occ_content and re.search(r"[1-6]类|[一二三四五六]类", occ_content):
        # “TI-RADS 3类”“血压3级”等医学分级不是职业类别，必须排除。
        has_occupation_intent = not re.search(
            r"疾病|结节|体检|异常|高血压|糖尿病|身高|体重|吸烟|抽烟|喝酒|饮酒|血压|级"
            r"|TI-?RADS|RADS|最大径|直径|mm|毫米|厘米|血糖|脂肪肝|息肉|囊肿",
            occ_content,
            re.IGNORECASE,
        )
    # 纯“3类/三类职业”且同句含 TI-RADS 分级时，一律视为疾病分级而非职业类别。
    if _only_occupation_class_token(occ_content) and parse_tirads_grade(content) is not None:
        has_occupation_intent = False
    if has_occupation_intent and occ_content:
        occ = map_occupation(occ_content)
        if occ["occupation_name"]:
            patch["occupation_name"] = occ["occupation_name"]
        if occ["occupation_class"] is not None:
            patch["occupation_class"] = occ["occupation_class"]
    # --- 疾病 / 健康告知 ---
    _extract_diseases(content, current, patch)
    clear_health_phrases = {"无", "没有", "没有疾病", "无疾病", "身体健康", "全都没有", "都没有"}
    explicit_health_clear = (
        pending_elements
        and "diseases" in pending_elements
        and (content in clear_health_phrases or any(word in content for word in _NO_DISEASE_WORDS))
        and not patch.get("diseases")
    )
    if explicit_health_clear:
        patch["diseases"] = []
    if explicit_health_clear or patch.get("diseases") or ("diseases" in patch and patch["diseases"] == []):
        metrics = dict(current.extra_lab_metrics)
        metrics["_health_disclosed"] = True
        patch["extra_lab_metrics"] = metrics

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
    tirads = parse_tirads_grade(content)
    if tirads is not None and 1 <= tirads <= 6:
        patch["tirads_grade"] = int(tirads)
    nodule = parse_nodule_diameter_mm(content)
    if nodule is not None:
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
    elif "肝内钙化斑" in content and re.search(r"无肝功能异常|肝功能无异常|没有肝功能异常", content):
        patch["liver_function_normal"] = True

    on_med = _detect_bool(content, (r"正在服药", r"长期服药", r"有服药", r"需要吃药", r"服用药物"), (r"未服药", r"不吃药", r"没服药", r"无服药"))
    if on_med is not None:
        patch["on_medication"] = on_med
    complication = None
    # “妊娠/孕期并发症”属于意外险专项字段，不写入疾病并发症。
    disease_complication_text = re.sub(
        r"(?:无|没有|有|伴有|并)?(?:妊娠|孕期)(?:并发症|合并症)",
        "",
        content,
    )
    if re.search(r"并发症|合并症", disease_complication_text) or (
        content in {"否", "没有", "无"} and current.diseases and (not pending_elements or "disease_detail" in pending_elements)
    ):
        complication = _detect_bool(
            disease_complication_text,
            (r"有并发症", r"有[^，。；]{0,8}(?:并发症|合并症)"),
            (r"无[^，。；]{0,8}(?:并发症|合并症)", r"没有[^，。；]{0,8}(?:并发症|合并症)", r"无合并症", r"没有", r"否"),
        )
    if complication is not None:
        patch["has_complication"] = complication

    # --- 意外险 ACC-001 专项要素：孕期 / 高危爱好 / 伤残等级 ---
    # 先剔除“妊娠并发症/孕期高血压”等词组，避免把并发症陈述误判成“已怀孕”。
    pregnancy_text = re.sub(
        r"(?:无|没有|有|伴有|并)?(?:妊娠|孕期)(?:并发症|高血压|糖尿病|合并症)",
        "",
        content,
    )
    pregnancy = _detect_bool(
        pregnancy_text,
        (r"怀孕", r"妊娠", r"孕期", r"有孕", r"待产", r"孕周"),
        (r"未怀孕", r"没有怀孕", r"不怀孕", r"未妊娠", r"不在孕期", r"未孕", r"没孕"),
    )
    # 被保险人本人孕期才计入；“我太太/妻子怀孕”属于家属情况，不写入本人档案。
    if pregnancy is not None and not re.search(r"(?:老婆|妻子|太太|爱人|女朋友|家属|家人)[^，。；]{0,6}(?:怀孕|妊娠|孕期|待产)", content):
        patch["is_pregnant"] = pregnancy

    pregnancy_complication = _detect_bool(
        content,
        (r"妊娠并发症", r"孕期并发症", r"妊娠高血压", r"妊娠糖尿病", r"孕期合并症"),
        (r"无妊娠并发症", r"没有妊娠并发症", r"无孕期并发症", r"无妊娠高血压", r"无妊娠糖尿病"),
    )
    if pregnancy_complication is not None:
        patch["pregnancy_complication"] = pregnancy_complication

    extreme_sport = re.search(
        r"潜水|跳伞|蹦极|攀岩|滑翔|赛车|高山滑雪|翼装|极限运动|越野摩托|冲浪",
        content,
    )
    if extreme_sport:
        negated = re.search(
            rf"(?:不|没|无|从不|没有)[^，。；]{{0,6}}{re.escape(extreme_sport.group(0))}",
            content,
        )
        patch["hobby"] = "none" if negated else "extreme_sport"
    elif re.search(r"(?:没有|没|无|不)[^，。；]{0,8}(?:爱好|嗜好)", content):
        patch["hobby"] = "none"

    disability = _find_disability_grade(content)
    if disability is not None:
        patch["disability_grade"] = disability

    # 正则跑完后叠加 LLM 结果：大模型优先，正则负责兜底与确定性派生字段。
    llm_patch = _llm_profile_patch(content, current, pending_elements)
    llm_patch = {key: value for key, value in llm_patch.items() if key in CustomerProfile.model_fields}
    if llm_patch:
        patch = _merge_patch(patch, llm_patch)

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
        "severity": lambda a: {"disease_severity": next((normalized for word, normalized in (("轻微", "轻度"), ("轻度", "轻度"), ("中度", "中度"), ("严重", "重度"), ("重度", "重度")) if word in a), None)},
        "disease_grade": lambda a: {"disease_grade": int(m.group(1)) if (m := re.search(r"(?:高血压|病情|分级)?\s*([1-3])\s*级", a)) else None},
        "on_medication": lambda a: {"on_medication": _is_yes(a) if _is_yes(a) or _is_no(a) else None},
        "has_complication": lambda a: {"has_complication": False if _is_no(a) else (True if _is_yes(a) else None)},
        "tirads_grade": lambda a: {"tirads_grade": parse_tirads_grade(a)},
        "nodule_max_diameter_mm": lambda a: {"nodule_max_diameter_mm": parse_nodule_diameter_mm(a)},
        "fasting_glucose_mmol_l": lambda a: {"fasting_glucose_mmol_l": float(m.group(1)) if (m := re.search(r"(\d+(?:\.\d+)?)", a)) else None},
        "hbv_status": lambda a: {"hbv_status": "small_three_positive" if "小三阳" in a else ("big_three_positive" if "大三阳" in a else None)},
        "liver_function_normal": lambda a: {"liver_function_normal": False if re.search(r"有肝功能异常|肝功能异常|异常", a) and not re.search(r"无肝功能异常|没有肝功能异常|肝功能正常", a) else (True if _is_no(a) or re.search(r"正常|无异常", a) else (_is_yes(a) if _is_yes(a) else None))},
        "liver_function": lambda a: {"liver_function_normal": False if _is_yes(a) else (True if _is_no(a) else None)},
        "severity": lambda a: {"disease_severity": next((v for term, v in (("轻微", "轻度"), ("轻度", "轻度"), ("中度", "中度"), ("严重", "重度"), ("重度", "重度")) if term in a), None)},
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
    """解析本轮回答中能识别的疾病树答案；返回是否至少写入了一个答案。

    同一轮输入允许同时补齐多个“数值型”节点（如“TI-RADS 3类，最大径8毫米”），
    避免只吃掉第一个答案、下一轮重复追问。
    """
    text = _normalize_content(content)
    if not text or not profile.diseases:
        return False
    if re.search(r"不吸烟|不抽烟|不喝酒|不饮酒|从不吸烟|从不喝酒", text) and not re.search(r"无并发症|无异常|无肝功能异常|否，|不伴", text):
        return False

    applied_any = False
    for disease in profile.diseases:
        spec = get_branch(disease)
        if not spec:
            continue
        applied_here = False
        for stage in spec.get("stages", []):
            key = stage["key"]
            if _disease_tree_answer(profile, disease, key) is not None:
                continue

            # 1) 选项型答案（轻度/中度/重度、小三阳/大三阳等）
            options = stage.get("options")
            if options:
                matched = next((opt for opt in options if opt in text), None)
                if matched:
                    _record_answer_to_profile(profile, disease, key, matched)
                    applied_here = True
                else:
                    # 选项型节点看不懂就停在本节点，绝不能拿后面的节点顶替。
                    break
                continue

            # 2) 关键词直采
            keyword_hit = False
            for follow in spec.get("keyword_followups", []):
                if follow.get("key") != key:
                    continue
                if any(word in text for word in follow.get("match", ())):
                    _record_answer_to_profile(profile, disease, key, text)
                    applied_here = True
                    keyword_hit = True
                    break
            if keyword_hit:
                continue

            # 3) 数值/分级型节点：优先用专用解析器，避免错抓句中第一个数字
            numeric_key = key in (
                "tirads_grade", "nodule_max_diameter_mm",
                "fasting_glucose_mmol_l", "disease_grade", "heart_rate_bpm",
            )
            if numeric_key:
                answer = _numeric_answer_for(text, key)
                if answer is not None:
                    _record_numeric_answer(profile, disease, key, answer, text)
                    applied_here = True
                    continue
                # 数值型节点没解析到数值：停在本节点，继续追问，不跳到下一个节点。
                break

            # 4) “是/否”型节点：用节点专属语义解析，避免“肝功能正常”被判成不识别
            if _bool_stage(key):
                verdict = _bool_answer_for(text, key)
                if verdict is not None:
                    _record_bool_answer(profile, disease, key, verdict, text)
                    applied_here = True
                break

            # 5) 其余自由文本型节点（现症/程度描述等）：写入原始回答即可
            if _free_text_stage(key):
                _record_answer_to_profile(profile, disease, key, text)
                applied_here = True
                break
            break

        if applied_here:
            applied_any = True
            break
    return applied_any


def _numeric_answer_for(text: str, key: str) -> Any:
    """按疾病树节点类型解析数值答案；解析不到返回 None（不消费该节点）。"""
    if key == "tirads_grade":
        return parse_tirads_grade(text, allow_bare=True)
    if key == "nodule_max_diameter_mm":
        return parse_nodule_diameter_mm(text)
    if key == "heart_rate_bpm":
        return _extract_heart_rate(text)
    if key == "fasting_glucose_mmol_l":
        m = re.search(r"(?:空腹血糖|血糖)?\s*[:：]?\s*(\d{1,2}(?:\.\d+)?)\s*(?:mmol|毫摩尔)?", text, re.IGNORECASE)
        if not m:
            return None
        value = float(m.group(1))
        return value if 2 <= value <= 30 else None
    if key == "disease_grade":
        m = re.search(r"(?:高血压|病情|分级)?\s*([1-3])\s*级", text)
        return int(m.group(1)) if m else None
    return None


def _record_numeric_answer(
    profile: CustomerProfile, disease: str, key: str, value: Any, raw_answer: str
) -> None:
    """数值型节点：把已解析好的值写入标准字段 + 疾病树留痕，避免重复解析出错。"""
    _set_disease_tree_answer(profile, disease, key, raw_answer.strip())
    if key == "heart_rate_bpm":
        metrics = dict(profile.extra_lab_metrics)
        metrics["heart_rate_bpm"] = int(value)
        profile.extra_lab_metrics = metrics
        return
    if key == "tirads_grade":
        profile.tirads_grade = int(value)
    elif key == "nodule_max_diameter_mm":
        profile.nodule_max_diameter_mm = float(value)
    elif key == "fasting_glucose_mmol_l":
        profile.fasting_glucose_mmol_l = float(value)
    elif key == "disease_grade":
        profile.disease_grade = int(value)


def _record_bool_answer(
    profile: CustomerProfile, disease: str, key: str, verdict: bool, raw_answer: str
) -> None:
    """“是/否”型节点：把已判定的布尔值写入标准字段 + 疾病树留痕。"""
    _set_disease_tree_answer(profile, disease, key, raw_answer.strip())
    field_map = {
        "liver_function_normal": "liver_function_normal",
        "liver_function": "liver_function_normal",
        "on_medication": "on_medication",
        "has_complication": "has_complication",
    }
    field = field_map.get(key)
    if field:
        setattr(profile, field, verdict)
    else:
        # 其余是否型节点（现症/切除/复查等）只保留在疾病树留痕里。
        metrics = dict(profile.extra_lab_metrics)
        tree = _get_disease_tree_state(profile)
        tree.setdefault(disease, {})[f"{key}_value"] = verdict
        metrics[DISEASE_TREE_META_KEY] = tree
        profile.extra_lab_metrics = metrics


# 这些阶段是“自由描述型”（现症/程度/类型），客户怎么答都算有效记录，
# 与“是/否”“数值”“选项”型节点区分开，避免把它们误判成看不懂。
_FREE_TEXT_STAGE_KEYS: frozenset[str] = frozenset({
    "current_status", "current_unhealed", "current_or_sequelae",
    "cyst_type", "pathology_type", "current_or_recovered",
})


def _free_text_stage(key: str) -> bool:
    return key in _FREE_TEXT_STAGE_KEYS


def _bool_stage(key: str) -> bool:
    return key in _BOOL_STAGE_KEYS


# “是/否”型节点：必须用节点专属语义解析，避免把“肝功能正常”这种肯定陈述判成无法识别。
_BOOL_STAGE_KEYS: frozenset[str] = frozenset({
    "current_unhealed", "resected", "follow_up_normal", "current_or_sequelae",
    "renal_function_impaired", "cyst_count_and_size", "unilateral", "has_complication",
    "kidney_involved", "years_since_normal", "liver_function_normal", "liver_function",
    "on_medication",
})


def _bool_answer_for(text: str, key: str) -> bool | None:
    """按疾病树“是/否”节点的语义判定答案；无法判定返回 None（保持该节点待答）。"""
    t = _normalize_content(text)
    if key in ("liver_function_normal", "liver_function"):
        if re.search(r"肝功能正常|肝功能无异常|无肝功能异常|没有肝功能异常|肝功正常", t):
            return True
        if re.search(r"肝功能异常|肝功异常|转氨酶升高", t):
            return False
        if re.search(r"^(?:正常|无异常)", t):
            return True
    if key == "on_medication":
        if re.search(r"未服药|不吃药|没服药|无服药|未用药|不用药|不服用", t):
            return False
        if re.search(r"正在服药|长期服药|有服药|需要吃药|服用药物|规律服药|在吃药|使用降糖药|用胰岛素", t):
            return True
    if key == "has_complication":
        if re.search(r"无[^，。；]{0,8}(?:并发症|合并症)|没有[^，。；]{0,8}(?:并发症|合并症)|无并发症|无合并症", t):
            return False
        if re.search(r"有[^，。；]{0,8}(?:并发症|合并症)", t):
            return True
    if key == "resected":
        if re.search(r"未切除|没切除|未手术|没有手术", t):
            return False
        if re.search(r"已切除|切除了|做过手术|已手术", t):
            return True
    if key == "current_unhealed":
        if re.search(r"未愈|没痊愈|仍未痊愈|未治愈|还有症状|仍有症状", t):
            return True
        if re.search(r"已痊愈|痊愈|已治愈|无症状|没有症状", t):
            return False
    if key in ("renal_function_impaired", "kidney_involved", "follow_up_normal", "current_or_sequelae"):
        # 这些节点里“正常/无异常”是阴性答复，必须先判阴性再落到通用是/否。
        if re.search(r"正常|无异常|没有异常|未受损|无受损", t):
            return False
    if _is_no(t):
        return False
    if _is_yes(t):
        return True
    return None



# ---------------------------------------------------------------------------
# 5. 要素完备度与缺项追问
# ---------------------------------------------------------------------------

def _element_is_filled(element_key: str, profile: CustomerProfile, product_code: str | None) -> bool:
    if element_key == _PRODUCT_ELEMENT_KEY:
        return bool(product_code)
    if element_key == "disease_detail":
        health_confirmed = profile.extra_lab_metrics.get("_health_disclosed") is True
        if health_confirmed and not profile.diseases:
            return True
        return any(getattr(profile, f, None) is not None for f in DISEASE_DETAIL_FIELDS)
    if element_key == "diseases":
        return profile.extra_lab_metrics.get("_health_disclosed") is True or bool(profile.diseases)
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


# ---------------------------------------------------------------------------
# 4.2 会话问答摘要（写入 sessions.dialogue_summary，供 M1 落库案件与 PDF 报告展示）
# ---------------------------------------------------------------------------

SUMMARY_MIN_CHARS = 100
SUMMARY_MAX_CHARS = 300


def _num_text(value: float | int | None) -> str:
    if value is None:
        return ""
    return f"{value:g}" if isinstance(value, float) else str(value)


def _basics_sentence(profile: CustomerProfile) -> str:
    parts: list[str] = []
    if profile.age is not None:
        parts.append(f"{profile.age}岁")
    if profile.gender:
        parts.append(str(profile.gender))
    if profile.occupation_name:
        occupation = str(profile.occupation_name)
        if profile.occupation_class is not None:
            occupation += f"（{profile.occupation_class}类职业）"
        parts.append(occupation)
    if profile.height_cm is not None and profile.weight_kg is not None:
        parts.append(f"身高{_num_text(profile.height_cm)}cm、体重{_num_text(profile.weight_kg)}kg")
    if profile.bmi is not None:
        parts.append(f"BMI {_num_text(profile.bmi)}")
    if profile.is_smoking is not None:
        parts.append("有吸烟" if profile.is_smoking else "不吸烟")
    if profile.is_drinking is not None:
        parts.append("有饮酒" if profile.is_drinking else "不饮酒")
    return "、".join(parts)


def _health_sentence(profile: CustomerProfile) -> str:
    if profile.diseases:
        parts = [f"已告知疾病：{'、'.join(profile.diseases)}"]
        details: list[str] = []
        if profile.disease_severity:
            details.append(f"程度为{profile.disease_severity}")
        if profile.disease_grade is not None:
            details.append(f"{profile.disease_grade}级")
        if profile.tirads_grade is not None:
            details.append(f"TI-RADS {profile.tirads_grade}类")
        if profile.nodule_max_diameter_mm is not None:
            details.append(f"结节最大径{_num_text(profile.nodule_max_diameter_mm)}mm")
        if profile.fasting_glucose_mmol_l is not None:
            details.append(f"空腹血糖{_num_text(profile.fasting_glucose_mmol_l)}mmol/L")
        if profile.systolic_bp is not None:
            details.append(f"血压{profile.systolic_bp}/{profile.diastolic_bp or '-'}mmHg")
        if profile.on_medication is not None:
            details.append("正在服药" if profile.on_medication else "未服药")
        if profile.has_complication is not None:
            details.append("有并发症" if profile.has_complication else "无并发症")
        if details:
            parts.append("病情细节为" + "、".join(details))
        return "；".join(parts)
    if profile.extra_lab_metrics.get("_health_disclosed") is True:
        return "健康告知：客户确认目前及既往无疾病、结节或体检异常"
    return ""


def _accident_sentence(profile: CustomerProfile) -> str:
    parts: list[str] = []
    if profile.is_pregnant is not None:
        parts.append("处于孕期" if profile.is_pregnant else "未怀孕")
    if profile.pregnancy_complication is not None:
        parts.append("有妊娠并发症" if profile.pregnancy_complication else "无妊娠并发症")
    if profile.hobby == "extreme_sport":
        parts.append("有潜水/跳伞等高危运动爱好")
    elif profile.hobby == "none":
        parts.append("无高危运动爱好")
    if profile.disability_grade is not None:
        parts.append(f"既往伤残{profile.disability_grade}级")
    return "、".join(parts)


def build_dialogue_summary(
    profile: CustomerProfile,
    recent_replies: list[str] | None = None,
    missing_elements: list[str] | None = None,
) -> str:
    """生成 100~300 字的会话问答摘要：已确认投保要素 + 健康信息 + 待补项。

    仅做事实汇总，不含任何核保结论；长度恒定落在 [100, 300] 区间且非空。
    """
    segments: list[str] = []
    basics = _basics_sentence(profile)
    if basics:
        segments.append(f"客户基本情况：{basics}。")
    health = _health_sentence(profile)
    if health:
        segments.append(f"健康信息：{health}。")
    accident = _accident_sentence(profile)
    if accident:
        segments.append(f"意外险专项要素：{accident}。")

    latest = next((r.strip() for r in reversed(recent_replies or []) if r and r.strip()), "")
    if latest:
        trimmed = latest if len(latest) <= 40 else latest[:40] + "…"
        segments.append(f"客户最近回答：“{trimmed}”。")

    pending_labels = [
        ELEMENT_BY_KEY[key].label
        for key in dict.fromkeys(missing_elements or [])
        if key in ELEMENT_BY_KEY
    ]
    if pending_labels:
        segments.append(f"尚待补充要素：{'、'.join(pending_labels)}。")

    if not segments:
        segments.append("对话已开始，客户尚未提供可结构化的投保要素。")

    summary = "".join(segments)
    padding = (
        "以上信息均由客户在对话中确认，仅用于生成结构化客户档案，"
        "本环节只做要素采集，核保结论以规则引擎结果及保险公司正式核保意见为准。"
    )
    if len(summary) < SUMMARY_MIN_CHARS:
        summary += padding
    if len(summary) < SUMMARY_MIN_CHARS:
        summary += "后续将按投保要素清单继续逐项核对，客户补充信息会实时合并进同一份档案。"
    if len(summary) < SUMMARY_MIN_CHARS:
        summary += "所有要素均以客户在对话中的原话为依据，未做主观推断或结论性判断。"
    return summary[: SUMMARY_MAX_CHARS - 1] + "…" if len(summary) > SUMMARY_MAX_CHARS else summary
