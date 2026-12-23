"""知识与解释服务（成员B / M2，防 404 权威链接加固版）。

职责：
1. 读取成员E提供的 35 病种权威校验知识库（仓库内置完整副本 + 外部交付包路径双支持）；
2. 命中知识库（含标准疾病归一与多级别名匹配）：直接采用已 100% 校验有效的权威 URL、更新时间与五分类补充资料；
3. 冷门疾病兜底：大模型仅生成科普解释与资料建议，严禁大模型手写文章路径 URL，由后端确定性覆写为默沙东官方检索直达链接
   https://www.msdmanuals.cn/home/SearchResults?query=<URL编码疾病名>；
4. 术语人话翻译 + 标体改善建议；
5. 只输出 openapi.yaml#/components/schemas/KnowledgeEnrichmentBundle 结构。

本模块不做核保判定。
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.core.config import MEMBER_E_PACK_DIR
from app.engine.normalizer import canonicalize_disease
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
    MEMBER_E_PACK_DIR / "medical_knowledge_base.json",
    MEMBER_E_PACK_DIR / "medical_knowledge.json",
    Path(__file__).resolve().parents[3] / "deliverables" / "medical_knowledge_base.json",
    _LOCAL_KB,
)

_MATERIAL_KEYS = (
    "outpatient_records", "inpatient_records", "blood_and_lab", "imaging", "pathology",
)
_SOURCE_KEYS = ("source_name", "article_title", "url", "last_updated")
_TRAILING_URL_PUNCT = ".,;，。；、)）】>\"'"
_GENERIC_AMBIGUOUS_TERMS = frozenset({
    "结节", "囊肿", "息肉", "结石", "炎症", "感染", "异常", "疾病", "肿瘤", "钙化", "偏高", "增宽",
})
_PAREN_SUFFIX_RE = re.compile(r"[（(][^）)]*[）)]")


def build_msd_search_source(disease_name: str) -> dict[str, str]:
    """为知识库未收录的冷门疾病生成 100% 可达的默沙东官方搜索直达来源（严禁采用大模型编造的文章路径）。"""
    clean_name = re.sub(r"\s+", " ", (disease_name or "").strip()) or "常见疾病"
    encoded_query = quote(clean_name, safe="")
    return {
        "source_name": "默沙东诊疗手册大众版",
        "article_title": f"“{clean_name}”官方医学检索直达",
        "url": f"https://www.msdmanuals.cn/home/SearchResults?query={encoded_query}",
        "last_updated": datetime.now().strftime("%Y-%m-%d"),
    }


def _sanitize_url(raw_url: str) -> str:
    """清理 URL 首尾空白与意外粘连的标点符号，防止 PDF/HTML 链接失效。"""
    return (raw_url or "").strip().rstrip(_TRAILING_URL_PUNCT)


def load_knowledge_base() -> dict[str, Any]:
    """优先加载环境变量或成员E交付包；仓库内置 _LOCAL_KB 已同步完整 35 病种 60 条校验 URL。"""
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
    source = {k: str(value.get(k) or "").strip() for k in _SOURCE_KEYS}
    source["url"] = _sanitize_url(source["url"])
    if not source["source_name"] or not source["url"].startswith(("https://", "http://")):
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


def _candidate_terms_for_entry(key: str, item: dict[str, Any]) -> list[str]:
    terms: list[str] = []
    raw_aliases = item.get("aliases", []) if isinstance(item, dict) else []
    for raw in (key, _PAREN_SUFFIX_RE.sub("", key).strip(), *(str(a) for a in raw_aliases)):
        cleaned = raw.strip()
        if cleaned and cleaned not in terms:
            terms.append(cleaned)
    return terms


def _find_kb_disease(kb: dict[str, Any], disease_name: str) -> tuple[str, dict[str, Any]] | None:
    """严格优先匹配成员E 35病种知识库（支持规则引擎同源别名归一 + 最长医学词条优先匹配）。"""
    raw_q = (disease_name or "").strip()
    if not raw_q:
        return None

    diseases = kb.get("diseases", {})
    if isinstance(diseases, dict):
        items = [(str(key), item) for key, item in diseases.items() if isinstance(item, dict)]
    elif isinstance(diseases, list):
        items = [(str(item.get("disease_name") or ""), item) for item in diseases if isinstance(item, dict)]
    else:
        return None

    canonical_q = canonicalize_disease(raw_q).strip()
    query_variants = list(dict.fromkeys(q for q in (raw_q, canonical_q, _PAREN_SUFFIX_RE.sub("", raw_q).strip()) if q))

    # 第 1 层：精确匹配（名称 / 去括号主名 / 全部别名，大小写不敏感）
    entry_terms: list[tuple[str, dict[str, Any], list[str]]] = [
        (key, item, _candidate_terms_for_entry(key, item)) for key, item in items if key
    ]
    for q in query_variants:
        q_low = q.lower()
        for key, item, terms in entry_terms:
            if any(q_low == t.lower() for t in terms):
                return key, item

    # 第 2 层：查询词包含知识库标准词/别名（按词长降序，确保“甲状腺癌”优先命中恶性肿瘤而非甲状腺）
    indexed_terms: list[tuple[int, str, str, dict[str, Any]]] = []
    for key, item, terms in entry_terms:
        for t in terms:
            if len(t) >= 2:
                indexed_terms.append((len(t), t, key, item))
    indexed_terms.sort(key=lambda row: row[0], reverse=True)

    for q in query_variants:
        q_low = q.lower()
        for _, t, key, item in indexed_terms:
            if t.lower() in q_low:
                return key, item

    # 第 3 层：知识库词条包含查询词（排除无器官限定的泛化词如“囊肿”“结节”，防止“肝囊肿”误命中“肾囊肿”）
    for q in query_variants:
        if len(q) < 2 or q in _GENERIC_AMBIGUOUS_TERMS:
            continue
        q_low = q.lower()
        for _, t, key, item in indexed_terms:
            if q_low in t.lower():
                return key, item

    return None


def _call_llm_json(system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
    """调用 OpenAI 兼容 chat completions；无密钥/失败返回 None，由调用方做确定性兜底。"""
    if "PYTEST_CURRENT_TEST" not in os.environ:
        try:
            from dotenv import load_dotenv
            from app.core.config import BACKEND_DIR
            load_dotenv(BACKEND_DIR / ".env", override=True)
        except Exception:
            pass
    api_key = os.environ.get("LLM_API_KEY")
    if not api_key or api_key.lower().startswith("your_api_key"):
        logger.warning("LLM_API_KEY 未配置，跳过LLM兜底")
        return None
    try:
        import openai
        from openai import OpenAI
    except ImportError:
        logger.warning("openai 未安装，跳过LLM兜底")
        return None
    try:
        base_url = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        model_name = os.environ.get("LLM_CHAT_MODEL", "gpt-4o")
        client_kwargs: dict[str, Any] = {"api_key": api_key, "base_url": base_url, "timeout": 15.0, "max_retries": 0}
        if any(d in base_url.lower() for d in (".aliyuncs.com", ".cn/", ".deepseek.com", ".volces.com")) and hasattr(openai, "DefaultHttpxClient"):
            client_kwargs["http_client"] = openai.DefaultHttpxClient(trust_env=False, timeout=15.0)
        client = OpenAI(**client_kwargs)
        create_kwargs: dict[str, Any] = {
            "model": model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "max_tokens": 1024,
        }
        is_qwen3 = "qwen3" in model_name.lower()
        try:
            resp = client.chat.completions.create(
                **create_kwargs,
                **({"extra_body": {"enable_thinking": False}} if is_qwen3 else {}),
            )
        except openai.BadRequestError as bad_req:
            if is_qwen3 and "enable_thinking" in str(bad_req):
                resp = client.chat.completions.create(**create_kwargs)
            else:
                raise
        data = json.loads(resp.choices[0].message.content or "{}")
        return data if isinstance(data, dict) else None
    except Exception as exc:
        logger.exception("LLM调用失败: %s", exc)
        return None


def _fallback_card(disease_name: str) -> dict[str, Any]:
    """无LLM密钥时的确定性冷门病兜底卡片，强制绑定默沙东官方搜索直达链接（0 404）。"""
    return {
        "disease_id": None,
        "disease_name": disease_name,
        "plain_explanation": "该疾病暂未收录在本地高频知识库，建议结合正规医疗机构专科诊断说明与复查报告综合评估。",
        "underwriting_focus": "通常需要结合门诊病历、实验室检查报告与近期影像随访结果综合查看。",
        "jargon_translation": "简单说，当前疾病需结合具体临床分期、治疗恢复情况与复查客观资料进一步评估。",
        "reversible_advice": None,
        "required_materials": {
            "outpatient_records": ["近期专科门诊病历或诊断证明"],
            "inpatient_records": [],
            "blood_and_lab": ["近期相关血液/生化检验报告"],
            "imaging": ["近期相关影像或专科检查报告"],
            "pathology": [],
        },
        "missing_material_impact": "缺少门诊病历或客观检查资料时，无法细化风险分层，通常需补充复查资料或转人工核保。",
        "authoritative_sources": [build_msd_search_source(disease_name)],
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
    """严格契约输出的核心逻辑：
    - 常见 35 病种命中知识库（按 disease_id 去重合并）：100% 采用成员E实测有效的权威文章 URL；
    - 知识库以外冷门病：绝不信任或采用大模型手写的文章 URL，统一强制覆写为默沙东官方 SearchResults 直达链接。
    """
    kb = load_knowledge_base()
    requested = list(dict.fromkeys([str(d).strip() for d in (diseases or []) if str(d).strip()]))

    # 若客户 BMI 偏高（>=24）且未显式把“体重指数增高”写入 diseases，可按需提供或仅按显式异常匹配；
    # 这里严格保持对 requested 逐项匹配，并对同一 disease_id 去重避免重复卡片（如同时写了“小三阳”和“乙肝”）。
    bundle = _empty_bundle()
    card_names: list[str] = []
    seen_card_keys: set[str] = set()

    for disease in requested:
        hit = _find_kb_disease(kb, disease)
        if hit:
            _, item = hit
            card = _normalize_card(item, fallback_name=disease)
            if card:
                dedup_key = card.get("disease_id") or card["disease_name"]
                if dedup_key in seen_card_keys:
                    continue
                seen_card_keys.add(dedup_key)
                bundle["disease_cards"].append(card)
                card_names.append(card["disease_name"])
        else:
            if disease in seen_card_keys:
                continue
            seen_card_keys.add(disease)
            safe_search_source = build_msd_search_source(disease)
            prompt = COLD_DISEASE_FALLBACK_USER_PROMPT_TEMPLATE.format(disease_name=disease)
            llm_data = _call_llm_json(COLD_DISEASE_FALLBACK_SYSTEM_PROMPT, prompt)
            normalized_llm = _normalize_bundle(llm_data) if llm_data else None
            if normalized_llm and normalized_llm["disease_cards"]:
                card = normalized_llm["disease_cards"][0]
                card["disease_id"] = None
                card["disease_name"] = disease
                # 【防 404 铁律】严禁使用大模型手写拼凑的任何 URL，强制使用默沙东官方搜索直达链接！
                card["authoritative_sources"] = [safe_search_source]
                bundle["disease_cards"].append(card)
                bundle["reversible_actions"].extend(normalized_llm["reversible_actions"])
                card_names.append(disease)
            else:
                bundle["disease_cards"].append(_fallback_card(disease))
                card_names.append(disease)

    # 术语翻译 + 可逆改善建议：用于整体解释，严格不改变 disease_cards 结构及其权威 URL。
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
