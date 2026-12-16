"""知识与解释服务（成员B / M2）。

职责：
1. 读取成员E提供的 medical_knowledge.json；
2. 命中知识库：返回权威科普、来源链接、更新时间、五分类补充资料；
3. 冷门疾病：调用大模型兜底，严格复用同一输出 JSON 格式；
4. 术语人话翻译 + 标体改善建议；
5. 只输出 openapi.yaml#/components/schemas/KnowledgeEnrichmentBundle 结构。

本模块不做核保判定。
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from app.core.config import MEMBER_E_PACK_DIR
from app.knowledge.prompts import (
    COLD_DISEASE_FALLBACK_SYSTEM_PROMPT,
    COLD_DISEASE_FALLBACK_USER_PROMPT_TEMPLATE,
    EXPLANATION_SYSTEM_PROMPT,
    EXPLANATION_USER_PROMPT_TEMPLATE,
)
from app.schemas.common import CustomerProfile

logger = logging.getLogger(__name__)

_LOCAL_KB = Path(__file__).with_name("medical_knowledge.json")
_CANDIDATE_KB_PATHS = (
    Path(os.environ.get("KNOWLEDGE_BASE_PATH", ""))
    if os.environ.get("KNOWLEDGE_BASE_PATH") else None,
    MEMBER_E_PACK_DIR / "medical_knowledge.json",
    MEMBER_E_PACK_DIR / "medical_knowledge_base.json",
    Path(__file__).resolve().parents[3] / "deliverables" / "medical_knowledge_base.json",
    Path(__file__).resolve().parents[3] / "docs" / "contracts" / "samples" / "medical_knowledge.json",
    _LOCAL_KB,
)

_MATERIAL_KEYS = (
    "outpatient_records", "inpatient_records", "blood_and_lab", "imaging", "pathology",
)
_SOURCE_KEYS = ("source_name", "article_title", "url", "last_updated")


def load_knowledge_base() -> dict[str, Any]:
    """外部成员E文件优先；不存在则用 knowledge 目录内置兜底库。"""
    for path in _CANDIDATE_KB_PATHS:
        if path and path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("diseases"):
                    logger.info("知识库加载成功: %s", path)
                    return data
            except Exception as exc:
                logger.warning("知识库文件解析失败 %s: %s", path, exc)
    return json.loads(_LOCAL_KB.read_text(encoding="utf-8"))


def _empty_bundle() -> dict[str, Any]:
    return {
        "overall_jargon_translation": "",
        "reversible_actions": [],
        "disease_cards": [],
    }


def _normalize_materials(value: Any) -> dict[str, list[str]]:
    raw = value if isinstance(value, dict) else {}
    result: dict[str, list[str]] = {}
    for key in _MATERIAL_KEYS:
        items = raw.get(key, [])
        result[key] = [str(x) for x in items] if isinstance(items, list) else []
    return result


def _normalize_source(value: Any) -> dict[str, str] | None:
    if not isinstance(value, dict):
        return None
    source = {k: str(value.get(k) or "") for k in _SOURCE_KEYS}
    if not source["source_name"] or not source["url"]:
        return None
    return source


def _normalize_card(value: Any, fallback_name: str = "") -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    name = str(value.get("disease_name") or fallback_name or "").strip()
    if not name:
        return None
    sources = value.get("authoritative_sources")
    normalized_sources = [s for s in (_normalize_source(x) for x in sources or []) if s]
    card: dict[str, Any] = {
        "disease_id": value.get("disease_id") if isinstance(value.get("disease_id"), str) else None,
        "disease_name": name,
        "plain_explanation": str(value.get("plain_explanation") or ""),
        "underwriting_focus": str(value.get("underwriting_focus") or ""),
        "jargon_translation": str(value.get("jargon_translation") or ""),
        "reversible_advice": (
            str(value.get("reversible_advice"))
            if value.get("reversible_advice") is not None else None
        ),
        "required_materials": _normalize_materials(value.get("required_materials")),
        "missing_material_impact": str(value.get("missing_material_impact") or ""),
        "authoritative_sources": normalized_sources,
    }
    return card


def _normalize_bundle(data: Any) -> dict[str, Any]:
    """任何来源（知识库/LLM）都归一化到同一 KnowledgeEnrichmentBundle 格式。"""
    raw = data if isinstance(data, dict) else {}
    bundle = _empty_bundle()
    bundle["overall_jargon_translation"] = str(raw.get("overall_jargon_translation") or "")
    actions = raw.get("reversible_actions")
    bundle["reversible_actions"] = [str(x) for x in actions if x] if isinstance(actions, list) else []
    cards = raw.get("disease_cards")
    normalized_cards = []
    if isinstance(cards, list):
        for card in cards:
            normalized = _normalize_card(card)
            if normalized:
                normalized_cards.append(normalized)
    bundle["disease_cards"] = normalized_cards
    return bundle


def _find_kb_disease(kb: dict[str, Any], disease_name: str) -> tuple[str, dict[str, Any]] | None:
    diseases = kb.get("diseases", {})
    if isinstance(diseases, dict):
        exact = diseases.get(disease_name)
        if isinstance(exact, dict):
            return disease_name, exact
        items = ((str(key), item) for key, item in diseases.items())
    elif isinstance(diseases, list):
        items = ((str(item.get("disease_name") or ""), item) for item in diseases if isinstance(item, dict))
    else:
        return None

    candidates = list(items)
    for key, item in candidates:
        aliases = item.get("aliases", []) if isinstance(item, dict) else []
        if disease_name == key or disease_name in aliases:
            return key, item
    for key, item in candidates:
        aliases = item.get("aliases", []) if isinstance(item, dict) else []
        if any(disease_name in str(alias) or str(alias) in disease_name for alias in aliases) or disease_name in key or key in disease_name:
            return key, item
    return None


def _call_llm_json(system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
    """调用 OpenAI 兼容 chat completions；无密钥/失败返回 None，由调用方做确定性兜底。"""
    api_key = os.environ.get("LLM_API_KEY")
    if not api_key or api_key.lower().startswith("your_api_key"):
        logger.warning("LLM_API_KEY 未配置，跳过LLM兜底")
        return None
    try:
        from openai import OpenAI
    except ImportError:
        logger.warning("openai 未安装，跳过LLM兜底")
        return None
    try:
        client = OpenAI(
            api_key=api_key,
            base_url=os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        )
        resp = client.chat.completions.create(
            model=os.environ.get("LLM_CHAT_MODEL", "gpt-4o"),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
            response_format={"type": "json_object"},
            max_tokens=2048,
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        return data if isinstance(data, dict) else None
    except Exception as exc:
        logger.exception("LLM调用失败: %s", exc)
        return None


def _fallback_card(disease_name: str) -> dict[str, Any]:
    """无LLM密钥时的确定性兜底卡片，格式与LLM输出完全一致。"""
    return {
        "disease_id": None,
        "disease_name": disease_name,
        "plain_explanation": "该疾病暂未收录在本地知识库，建议以正规医疗机构诊断说明和检查报告为准。",
        "underwriting_focus": "通常需要结合门诊病历、检查报告与近期复查结果综合查看。",
        "jargon_translation": "简单说，就是目前系统没有这个词条的现成科普，需要补充客观资料后再看。",
        "reversible_advice": None,
        "required_materials": {
            "outpatient_records": ["近期门诊病历或诊断证明"],
            "inpatient_records": [],
            "blood_and_lab": ["近期血检/生化报告"],
            "imaging": ["近期影像或心电检查报告"],
            "pathology": [],
        },
        "missing_material_impact": "缺少门诊或检查资料时，无法给出针对性的资料清单。",
        "authoritative_sources": [{
            "source_name": "默沙东诊疗手册大众版",
            "article_title": "疾病与状况首页",
            "url": "https://www.msdmanuals.cn/home",
            "last_updated": "2025-01-01",
        }],
    }


def _profile_summary(profile: CustomerProfile | None) -> str:
    if not profile:
        return "未提供"
    parts = []
    if profile.age is not None:
        parts.append(f"年龄{profile.age}岁")
    if profile.bmi is not None:
        parts.append(f"BMI {profile.bmi}")
    if profile.systolic_bp is not None:
        parts.append(f"血压{profile.systolic_bp}/{profile.diastolic_bp or '-'}")
    if profile.diseases:
        parts.append("疾病：" + "、".join(profile.diseases))
    return "，".join(parts) or "未提供"


def build_enrichment_bundle(
    diseases: list[str] | None,
    customer_profile: CustomerProfile | None,
    conclusion: str | None,
    exclusion_part: str | None,
    extra_rate: float | None,
) -> dict[str, Any]:
    """严格契约输出的核心逻辑。"""
    kb = load_knowledge_base()
    requested = list(dict.fromkeys([str(d).strip() for d in (diseases or []) if str(d).strip()]))
    bundle = _empty_bundle()
    card_names: list[str] = []

    for disease in requested:
        hit = _find_kb_disease(kb, disease)
        if hit:
            _, item = hit
            card = _normalize_card(item, fallback_name=disease)
            if card:
                bundle["disease_cards"].append(card)
                card_names.append(card["disease_name"])
        else:
            prompt = COLD_DISEASE_FALLBACK_USER_PROMPT_TEMPLATE.format(disease_name=disease)
            llm_data = _call_llm_json(COLD_DISEASE_FALLBACK_SYSTEM_PROMPT, prompt)
            normalized_llm = _normalize_bundle(llm_data) if llm_data else None
            if normalized_llm and normalized_llm["disease_cards"]:
                card = normalized_llm["disease_cards"][0]
                card["disease_id"] = None
                card["disease_name"] = disease
                bundle["disease_cards"].append(card)
                bundle["reversible_actions"].extend(normalized_llm["reversible_actions"])
                card_names.append(disease)
            else:
                bundle["disease_cards"].append(_fallback_card(disease))
                card_names.append(disease)

    # 术语翻译 + 可逆改善建议：用于整体解释，严格不改变 disease_cards 结构。
    explanation_prompt = EXPLANATION_USER_PROMPT_TEMPLATE.format(
        conclusion=conclusion or "未提供",
        exclusion_part=exclusion_part or "无",
        extra_rate=extra_rate if extra_rate is not None else "未提供",
        profile_summary=_profile_summary(customer_profile),
        diseases="、".join(card_names) or "无",
    )
    explanation = _call_llm_json(EXPLANATION_SYSTEM_PROMPT, explanation_prompt)
    if explanation:
        normalized = _normalize_bundle(explanation)
        if normalized["overall_jargon_translation"]:
            bundle["overall_jargon_translation"] = normalized["overall_jargon_translation"]
        if normalized["reversible_actions"]:
            bundle["reversible_actions"] = normalized["reversible_actions"]
    else:
        jargon_map = kb.get("jargon_translations", {})
        conclusion_key = (conclusion or "").strip()
        card_translations = [
            card["jargon_translation"] for card in bundle["disease_cards"]
            if card.get("jargon_translation")
        ]
        base_translation = "；".join(card_translations) or jargon_map.get(
            conclusion_key,
            "预核保参考结论仅用于投保前风险沟通，最终以保险公司正式核保意见为准。",
        )
        if exclusion_part and exclusion_part != "-":
            base_translation += f" 除外责任的意思是：{exclusion_part}相关理赔不在本次保障范围内，其他责任通常不受影响。"
        if extra_rate is not None:
            base_translation += f" 加费{extra_rate}%表示保费高于标准费率，但保障责任本身不因此减少。"
        bundle["overall_jargon_translation"] = base_translation

        action_map = kb.get("reversible_actions", {})
        actions: list[str] = []
        for card in bundle["disease_cards"]:
            advice = card.get("reversible_advice")
            if advice:
                actions.append(str(advice))
        if isinstance(action_map, dict):
            for key, items in action_map.items():
                if key in _profile_summary(customer_profile) or key in "、".join(card_names):
                    actions.extend([str(x) for x in items] if isinstance(items, list) else [])
        if not actions:
            actions = [
                "按医嘱定期复查并将报告留存完整",
                "保持规律作息、均衡饮食与适度运动",
                "如有异常指标，优先在正规医疗机构复核确认",
            ]
        bundle["reversible_actions"] = list(dict.fromkeys(actions))[:6]

    return bundle
