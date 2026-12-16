"""13种重点疾病树状追问配置（成员B / M2）。

数据来源：d:/作业/程序设计/作业材料.xlsx 工作表「作业材料」。
仅保留采集阶段需要的“疾病名称 + 问题链 + 可选答案”，不落任何核保结论。
所有追问结果最终都写入统一的 CustomerProfile.extra_lab_metrics / 标准字段，
不另建独立档案体系。

问题链字段：
- disease: 与 CustomerProfile.diseases 中标准中文名一致
- aliases: 触发关键词
- stages: 分支问题节点；question 是面向客户的问题，options 用于解析回答
- followup_by_keyword: 没有明确阶段问题时，按回答中的关键词直接采集
"""
from __future__ import annotations

from typing import Any


class DiseaseBranchSpec(dict[str, Any]):
    """普通 dict 子类，仅供类型语义提示，不引入额外依赖。"""


# 13 种重点疾病（名称严格沿用作业材料.xlsx），顺序与 Excel 行序一致。
DISEASE_BRANCHES: dict[str, DiseaseBranchSpec] = {
    "支气管扩张": DiseaseBranchSpec(
        category="呼吸系统疾病",
        aliases=("支气管扩张", "支扩", "bronchiectasis"),
        stages=[
            {"key": "current_unhealed", "question": "关于支气管扩张：请问目前是否仍未痊愈、仍有症状？请回答“是/否”。"},
            {"key": "severity", "question": "请问支气管扩张的程度是轻微、中度还是严重？", "options": ("轻微", "中度", "严重")},
        ],
        keyword_followups=[
            {"key": "current_unhealed", "match": ("未愈", "现症", "仍有症状", "仍有感染")},
            {"key": "severity", "match": ("轻微", "中度", "严重")},
        ],
    ),
    "咽峡炎": DiseaseBranchSpec(
        category="呼吸系统疾病",
        aliases=("咽峡炎", "疱疹性咽峡炎", "angina pharyngis"),
        stages=[{"key": "current_status", "question": "请问咽峡炎目前是现症未愈，还是已经痊愈？"}],
    ),
    "肠息肉": DiseaseBranchSpec(
        category="消化系统疾病",
        aliases=("肠息肉", "结肠息肉", "直肠息肉", "intestinal polyp"),
        stages=[
            {"key": "resected", "question": "关于肠息肉：是否已经通过肠镜确诊并手术切除？请回答“是/否”。"},
            {"key": "pathology_type", "question": "请问术后病理类型是单纯性腺瘤，还是多发性/复发性息肉？", "options": ("单纯性腺瘤", "多发性息肉", "复发性息肉")},
            {"key": "follow_up_normal", "question": "复查肠镜结果是否正常？请回答“是/否”。"},
        ],
    ),
    "肛裂": DiseaseBranchSpec(
        category="消化系统疾病",
        aliases=("肛裂", "anal fissure"),
        stages=[{"key": "current_status", "question": "请问肛裂目前是急性、慢性，还是已经痊愈？"}],
    ),
    "肝内钙化斑": DiseaseBranchSpec(
        category="消化系统疾病",
        aliases=("肝内钙化斑", "肝钙化斑", "肝内钙化灶", "calcified plaques in the liver"),
        stages=[{"key": "liver_function", "question": "请问肝内钙化斑是否伴有肝功能异常或其他症状？请回答“是/否”。"}],
    ),
    "窦性心动过速": DiseaseBranchSpec(
        category="心血管类疾病",
        aliases=("窦性心动过速", "心动过速", "心跳快", "sinus tachycardia"),
        stages=[
            {"key": "current_or_sequelae", "question": "关于窦性心动过速：目前是否仍有发作或后遗症？请回答“是/否”。"},
            {"key": "heart_rate_bpm", "question": "请问平时静息心率大约是多少次/分？"},
        ],
    ),
    "不完全左束支传导阻滞": DiseaseBranchSpec(
        category="心血管类疾病",
        aliases=("不完全左束支传导阻滞", "左束支传导阻滞", "束支传导阻滞", "incomplete left bundle branch block"),
        stages=[{"key": "current_status", "question": "请问不完全左束支传导阻滞是首次发现且无症状，还是有胸痛、晕厥等症状？"}],
    ),
    "脑中风": DiseaseBranchSpec(
        category="心血管类疾病",
        aliases=("脑中风", "脑梗", "脑梗塞", "脑卒中", "脑缺血", "cerebral ischemic stroke"),
        stages=[{"key": "current_status", "question": "请问脑中风目前属于现症、恢复期，还是既往已稳定？"}],
    ),
    "肾囊肿": DiseaseBranchSpec(
        category="泌尿系统疾病",
        aliases=("肾囊肿", "renal cysts"),
        stages=[
            {"key": "cyst_type", "question": "关于肾囊肿：请问是多囊肾、简单囊肿，还是复杂囊肿？", "options": ("多囊肾", "简单囊肿", "复杂囊肿")},
            {"key": "renal_function_impaired", "question": "请问是否有肾功能受损？请回答“是/否”。"},
            {"key": "cyst_count_and_size", "question": "请问是否每侧肾≤2个囊肿，且单个囊肿小于5cm？请回答“是/否”。"},
        ],
    ),
    "肾积水": DiseaseBranchSpec(
        category="泌尿系统疾病",
        aliases=("肾积水", "hydronephrosis"),
        stages=[
            {"key": "current_unhealed", "question": "关于肾积水：目前是否仍未治愈？请回答“是/否”。"},
            {"key": "unilateral", "question": "请问是否为单侧肾积水？请回答“是/否”。"},
            {"key": "has_complication", "question": "是否有腰痛、血尿、蛋白尿或泌尿系统感染等并发症？请回答“是/否”。"},
        ],
    ),
    "尿道炎": DiseaseBranchSpec(
        category="泌尿系统疾病",
        aliases=("尿道炎", "urethritis"),
        stages=[{"key": "current_status", "question": "请问尿道炎目前是现症未愈，还是既往已治愈？"}],
    ),
    "过敏性紫癜": DiseaseBranchSpec(
        category="血液系统疾病",
        aliases=("过敏性紫癜", "紫癜", "henoch-schonlein purpura"),
        stages=[
            {"key": "current_unhealed", "question": "关于过敏性紫癜：目前是否仍未痊愈？请回答“是/否”。"},
            {"key": "kidney_involved", "question": "是否累及肾脏，且尿常规、肾功能检查正常？请回答“是/否”。"},
            {"key": "years_since_normal", "question": "距离肾功能正常已超过2年吗？请回答“是/否”。"},
        ],
    ),
    "白血病": DiseaseBranchSpec(
        category="血液系统疾病",
        aliases=("白血病", "leukaemia", "leukemia"),
        stages=[{"key": "current_status", "question": "请问白血病目前是治疗中、缓解期，还是已治愈多年？"}],
    ),
}

# 高频疾病也保留简洁追问链，避免“13种重点疾病”以外疾病无分支可问。
HIGH_FREQUENCY_BRANCHES: dict[str, DiseaseBranchSpec] = {
    "高血压": DiseaseBranchSpec(
        category="高频疾病",
        aliases=("高血压", "血压高"),
        stages=[
            {"key": "disease_grade", "question": "关于高血压：请问是1级、2级还是3级？"},
            {"key": "blood_pressure", "question": "请问目前血压大约是多少？例如 135/85 mmHg。"},
            {"key": "on_medication", "question": "目前是否规律服用降压药？请回答“是/否”。"},
        ],
    ),
    "甲状腺结节": DiseaseBranchSpec(
        category="高频疾病",
        aliases=("甲状腺结节", "甲状腺肿物"),
        stages=[
            {"key": "tirads_grade", "question": "关于甲状腺结节：请问 TI-RADS 分级是几类？"},
            {"key": "nodule_max_diameter_mm", "question": "请问结节最大径是多少毫米？"},
        ],
    ),
    "糖尿病": DiseaseBranchSpec(
        category="高频疾病",
        aliases=("糖尿病", "血糖高"),
        stages=[
            {"key": "fasting_glucose_mmol_l", "question": "关于糖尿病：请问空腹血糖大约是多少 mmol/L？"},
            {"key": "on_medication", "question": "目前是否使用降糖药或胰岛素？请回答“是/否”。"},
        ],
    ),
    "乙型病毒性肝炎": DiseaseBranchSpec(
        category="高频疾病",
        aliases=("乙肝", "乙型肝炎", "乙肝携带", "小三阳", "大三阳"),
        stages=[
            {"key": "hbv_status", "question": "关于乙肝：请问是小三阳、大三阳，还是仅病毒携带？", "options": ("小三阳", "大三阳", "仅携带")},
            {"key": "liver_function_normal", "question": "请问肝功能是否正常？请回答“是/否”。"},
        ],
    ),
    "脂肪肝": DiseaseBranchSpec(
        category="高频疾病",
        aliases=("脂肪肝", "肝脂肪浸润"),
        stages=[
            {"key": "disease_severity", "question": "关于脂肪肝：请问是轻度、中度还是重度？", "options": ("轻度", "中度", "重度")},
            {"key": "liver_function_normal", "question": "请问肝功能是否正常？请回答“是/否”。"},
        ],
    ),
}

ALL_BRANCHES: dict[str, DiseaseBranchSpec] = {**DISEASE_BRANCHES, **HIGH_FREQUENCY_BRANCHES}


def normalize_disease_name(text: str) -> str | None:
    """从完整用户输入中识别疾病标准名（长名优先，避免“脑梗”误盖“脑中风”）。"""
    if not text:
        return None
    lowered = text.lower()
    candidates: list[tuple[int, str]] = []
    for disease, spec in ALL_BRANCHES.items():
        for alias in (*spec.get("aliases", ()), disease):
            if alias.lower() in lowered:
                candidates.append((len(alias), disease))
                break
    if not candidates:
        return None
    return sorted(candidates, key=lambda item: item[0], reverse=True)[0][1]


def get_branch(disease: str) -> DiseaseBranchSpec | None:
    return ALL_BRANCHES.get(disease)
