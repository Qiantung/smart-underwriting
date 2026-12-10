"""标准客户档案预处理、派生指标计算与 265 项疾病同义归一化器（成员 A - M1 核心）"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.schemas.common import CustomerProfile

ASSETS_DICT_PATH = Path(__file__).resolve().parents[1] / "assets" / "disease_dictionary.json"

# 临床常见体检报告表述 -> (标准疾病名, 默认严重程度或None)
SURFACE_PHRASE_MAP: dict[str, tuple[str | None, str | None]] = {
    "轻至中度脂肪肝": ("脂肪肝", "轻度"),
    "轻度脂肪肝": ("脂肪肝", "轻度"),
    "中度脂肪肝": ("脂肪肝", "中度"),
    "重度脂肪肝": ("脂肪肝", "重度"),
    "屈光不正,矫正视力欠佳": ("屈光不正", None),
    "屈光不正，矫正视力欠佳": ("屈光不正", None),
    # 纯数值指标提示语（由 BMI 规则直接裁决，不当作未知未覆盖疾病告警）
    "体重指数增高": (None, None),
    "BMI偏高": (None, None),
    "BMI过高": (None, None),
}

# 良性非核保关注体检描述（未命中规则时不强制触发转人工工单）
BENIGN_NON_ESCALATION_FINDINGS: set[str] = {
    "屈光不正",
    "近视",
    "远视",
    "散光",
}

SEVERITY_ALIAS_MAP: dict[str, str] = {
    "mild": "轻度",
    "轻度": "轻度",
    "轻至中度": "轻度",
    "moderate": "中度",
    "中度": "中度",
    "severe": "重度",
    "重度": "重度",
}

HBV_STATUS_ALIAS_MAP: dict[str, str] = {
    "small_three_positive": "small_three_positive",
    "小三阳": "small_three_positive",
    "乙肝小三阳": "small_three_positive",
    "big_three_positive": "big_three_positive",
    "大三阳": "big_three_positive",
    "乙肝大三阳": "big_three_positive",
}

HOBBY_ALIAS_MAP: dict[str, str] = {
    "extreme_sport": "extreme_sport",
    "极限运动": "extreme_sport",
    "none": "none",
    "无": "none",
}


@lru_cache(maxsize=1)
def load_disease_dictionary() -> tuple[dict[str, str], list[str]]:
    """返回 (raw_or_alias_to_standard_name, sorted_all_standard_diseases)"""
    alias_map: dict[str, str] = {
        "乙型病毒性肝炎": "乙肝",
        "乙肝": "乙肝",
        "mental_illness": "精神疾病",
        "hepatic_fibrosis": "肝纤维化",
    }
    standard_names: list[str] = []
    seen: set[str] = set()

    if ASSETS_DICT_PATH.exists():
        data = json.loads(ASSETS_DICT_PATH.read_text(encoding="utf-8"))
        for top_d in data.get("top30_diseases", []):
            if top_d and top_d not in seen:
                seen.add(top_d)
                standard_names.append(top_d)
        for entry in data.get("disease_values", []):
            raw_v = str(entry["raw_value"]).strip()
            std_v = str(entry["standard_name"]).strip()
            alias_map[raw_v] = std_v
            alias_map[raw_v.lower()] = std_v
            if raw_v.startswith("disease_"):
                stripped = raw_v[len("disease_") :]
                alias_map[stripped] = std_v
            if std_v and std_v not in seen:
                seen.add(std_v)
                standard_names.append(std_v)

    return alias_map, standard_names


def canonicalize_disease(name: str) -> str:
    """将任意原始疾病名/英文编码/disease_前缀名同义归一为标准疾病名称"""
    s = str(name or "").strip()
    if not s:
        return ""
    if s in SURFACE_PHRASE_MAP:
        mapped, _ = SURFACE_PHRASE_MAP[s]
        if mapped is None:
            return ""
        s = mapped
    if s.startswith("disease_"):
        s = s[len("disease_") :].strip()
    alias_map, _ = load_disease_dictionary()
    if s in alias_map:
        return alias_map[s]
    if s.lower() in alias_map:
        return alias_map[s.lower()]
    return s


def coerce_bool(val: Any) -> bool | None:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    s = str(val).strip().lower()
    if s in {"true", "1", "yes", "y", "是", "有"}:
        return True
    if s in {"false", "0", "no", "n", "否", "无"}:
        return False
    return None


def normalize_customer_profile(profile: CustomerProfile | dict[str, Any]) -> CustomerProfile:
    """对输入客户档案执行派生计算（BMI、血压分级）与字段同义归一"""
    raw = profile.model_dump() if isinstance(profile, CustomerProfile) else dict(profile)

    # 1. 布尔与枚举容错归一
    for b_key in (
        "is_smoking",
        "is_drinking",
        "on_medication",
        "has_complication",
        "liver_function_normal",
        "is_pregnant",
        "pregnancy_complication",
    ):
        if b_key in raw:
            raw[b_key] = coerce_bool(raw[b_key])

    if raw.get("gender") in {"男", "M", "male"}:
        raw["gender"] = "男性"
    elif raw.get("gender") in {"女", "F", "female"}:
        raw["gender"] = "女性"

    sev = raw.get("disease_severity")
    if sev is not None and str(sev).strip():
        raw["disease_severity"] = SEVERITY_ALIAS_MAP.get(str(sev).strip().lower(), SEVERITY_ALIAS_MAP.get(str(sev).strip(), str(sev).strip()))

    hbv = raw.get("hbv_status")
    if hbv is not None and str(hbv).strip():
        raw["hbv_status"] = HBV_STATUS_ALIAS_MAP.get(str(hbv).strip(), str(hbv).strip())

    hobby = raw.get("hobby")
    if hobby is not None and str(hobby).strip():
        raw["hobby"] = HOBBY_ALIAS_MAP.get(str(hobby).strip(), str(hobby).strip())

    # 2. 身高体重自动计算 BMI（保留 1 位小数）
    if raw.get("bmi") is None and raw.get("height_cm") and raw.get("weight_kg"):
        h_m = float(raw["height_cm"]) / 100.0
        if h_m > 0:
            raw["bmi"] = round(float(raw["weight_kg"]) / (h_m * h_m), 1)

    # 3. 疾病列表同义归一与体检复合短语拆解
    inferred_severity: str | None = None
    norm_diseases: list[str] = []
    seen_d: set[str] = set()
    for d in raw.get("diseases") or []:
        d_str = str(d).strip()
        if not d_str or d_str in {"无", "无疾病", "健康", "none", "NONE"}:
            continue
        if d_str in SURFACE_PHRASE_MAP:
            mapped_d, mapped_sev = SURFACE_PHRASE_MAP[d_str]
            if mapped_sev and not inferred_severity:
                inferred_severity = mapped_sev
            if mapped_d is None:
                continue
            d_str = mapped_d
        canon = canonicalize_disease(d_str)
        if canon and canon not in seen_d:
            seen_d.add(canon)
            norm_diseases.append(canon)

    raw["diseases"] = norm_diseases
    if raw.get("disease_severity") is None and inferred_severity is not None:
        raw["disease_severity"] = inferred_severity

    # 4. 高血压等级辅助派生（仅当疾病含高血压且未显式传入 disease_grade 时按就高原则派生）
    if "高血压" in seen_d and raw.get("disease_grade") is None:
        sbp = raw.get("systolic_bp")
        dbp = raw.get("diastolic_bp")
        if sbp is not None or dbp is not None:
            s_val = int(sbp or 0)
            d_val = int(dbp or 0)
            if s_val >= 180 or d_val >= 110:
                raw["disease_grade"] = 3
            elif s_val >= 160 or d_val >= 100:
                raw["disease_grade"] = 2
            elif s_val >= 140 or d_val >= 90:
                raw["disease_grade"] = 1

    return CustomerProfile.model_validate(raw)


def mask_customer_name(name: str | None) -> str:
    s = (name or "").strip()
    if not s:
        return "测试用户A"
    if s.startswith("测试用户") or "*" in s:
        return s
    if len(s) == 2:
        return f"{s[0]}*"
    if len(s) >= 3:
        return f"{s[0]}*{s[-1]}"
    return s


def mask_customer_phone(phone: str | None) -> str:
    s = (phone or "").strip()
    if not s:
        return "138****0001"
    if "*" in s:
        return s
    digits = "".join(ch for ch in s if ch.isdigit())
    if len(digits) == 11:
        return f"{digits[:3]}****{digits[-4:]}"
    return s


def format_elements_display_text(p: CustomerProfile) -> str:
    """生成对齐《核保结论报告模版.pdf》与课件第35页原型的“核保要素”格式化摘要串"""
    parts: list[str] = []
    if p.age is not None:
        parts.append(f"年龄: {p.age}")
    if p.gender:
        parts.append(f"性别: {p.gender}")
    if p.diseases:
        parts.append(f"疾病: {'、'.join(p.diseases)}")
    else:
        parts.append("疾病: 无疾病")
    if p.occupation_class is not None:
        parts.append(f"职业类别: {p.occupation_class}")
    if p.height_cm is not None:
        h_str = f"{int(p.height_cm)}" if float(p.height_cm).is_integer() else f"{p.height_cm}"
        parts.append(f"身高: {h_str}cm")
    if p.weight_kg is not None:
        w_str = f"{int(p.weight_kg)}" if float(p.weight_kg).is_integer() else f"{p.weight_kg}"
        parts.append(f"体重: {w_str}kg")
    if p.bmi is not None:
        parts.append(f"BMI: {p.bmi}")
    if p.disease_grade is not None:
        parts.append(f"等级: {p.disease_grade}")
    if p.disease_severity:
        parts.append(f"病情程度: {p.disease_severity}")
    if p.systolic_bp is not None:
        parts.append(f"收缩压: {p.systolic_bp}")
    if p.diastolic_bp is not None:
        parts.append(f"舒张压: {p.diastolic_bp}")
    if p.on_medication is not None:
        parts.append(f"服药: {'服药' if p.on_medication else '未服药'}")
    if p.has_complication is not None:
        parts.append(f"并发症: {'有' if p.has_complication else '无'}")
    if p.tirads_grade is not None:
        parts.append(f"TI-RADS分级: {p.tirads_grade}级")
    if p.nodule_max_diameter_mm is not None:
        parts.append(f"结节最大径: {p.nodule_max_diameter_mm}mm")
    if p.fasting_glucose_mmol_l is not None:
        parts.append(f"空腹血糖: {p.fasting_glucose_mmol_l}mmol/L")
    if p.hbv_status:
        hbv_cn = "乙肝小三阳" if p.hbv_status == "small_three_positive" else "乙肝大三阳"
        parts.append(f"乙肝状态: {hbv_cn}")
    if p.liver_function_normal is not None:
        parts.append(f"肝功能正常: {'是' if p.liver_function_normal else '否'}")
    if p.years_since_diagnosis is not None:
        parts.append(f"确诊年数: {p.years_since_diagnosis}年")
    if p.is_smoking is not None:
        parts.append(f"吸烟: {'吸烟' if p.is_smoking else '不吸烟'}")
    if p.is_drinking is not None:
        parts.append(f"饮酒: {'饮酒' if p.is_drinking else '不饮酒'}")
    if p.is_pregnant:
        parts.append("怀孕: 是")
    if p.pregnancy_complication:
        parts.append("孕期并发症: 是")
    if p.hobby == "extreme_sport":
        parts.append("爱好: 极限运动")
    if p.disability_grade is not None:
        parts.append(f"伤残等级: {p.disability_grade}级")
    return "，".join(parts)
