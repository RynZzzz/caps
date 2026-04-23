from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
import os
import json
import logging
import re
from app.config import settings
from google import genai
import sys
import requests
from sqlalchemy.orm import Session
from app.db.connection import get_db
from app.routes.profiler_cache import get_profiler

router = APIRouter(prefix="/api/ai", tags=["AI"])
logger = logging.getLogger("uvicorn.error")


# ---------------------------------------------------------------------------
# Gemini (direct) helpers
# ---------------------------------------------------------------------------

def _get_client(api_key: str):
    return genai.Client(api_key=api_key)


def _generate_content(client, text: str):
    last_error = None
    for model_name in ("gemini-2.0-flash", "models/gemini-2.0-flash"):
        try:
            return client.models.generate_content(
                model=model_name,
                contents=text,
            )
        except Exception as exc:
            last_error = exc
    raise last_error


# ---------------------------------------------------------------------------
# OpenRouter helper
# ---------------------------------------------------------------------------

_OPENROUTER_FALLBACK_MODELS = [
    "google/gemini-2.5-pro-exp-03-25:free",
    "mistralai/mistral-small-3.1-24b-instruct:free",
    "meta-llama/llama-3.3-70b-instruct:free",
]


def _openrouter_generate(text: str):
    api_key = getattr(settings, "OPENROUTER_API_KEY", None) or os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return None, None

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    preferred = os.getenv("OPENROUTER_MODEL")
    models = ([preferred] + _OPENROUTER_FALLBACK_MODELS) if preferred else _OPENROUTER_FALLBACK_MODELS

    for model in models:
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": text}],
        }
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=30,
        )
        if response.status_code in (404, 429):
            logger.warning("OpenRouter model %s unavailable (%s), trying next...", model, response.status_code)
            continue
        if not response.ok:
            logger.warning("OpenRouter error %s: %s", response.status_code, response.text)
            return None, None
        data = response.json()
        content = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
        logger.warning("OpenRouter used model: %s", model)
        return content or "", data.get("usage") or {}

    logger.warning("All OpenRouter models unavailable")
    return None, None


# ---------------------------------------------------------------------------
# Groq helper
# ---------------------------------------------------------------------------

def _groq_generate(text: str):
    api_key = getattr(settings, "GROQ_API_KEY", None) or os.getenv("GROQ_API_KEY")
    if not api_key:
        return None, None

    model = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": text}],
    }
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers=headers,
        json=payload,
        timeout=30,
    )
    if response.status_code == 429:
        logger.warning("Groq rate limited")
        return None, None
    if not response.ok:
        logger.warning("Groq error %s: %s", response.status_code, response.text)
        return None, None
    data = response.json()
    content = (
        data.get("choices", [{}])[0]
        .get("message", {})
        .get("content", "")
    )
    logger.warning("Groq used model: %s", model)
    return content or "", data.get("usage") or {}


# ---------------------------------------------------------------------------
# Shared AI generate — tries Groq → OpenRouter → Gemini in order
# ---------------------------------------------------------------------------

def _ai_generate(text: str):
    """Try Groq first, then OpenRouter, then Gemini. Returns (text_out, usage)."""
    text_out, usage = _groq_generate(text)
    if text_out is not None:
        return text_out, usage

    text_out, usage = _openrouter_generate(text)
    if text_out is not None:
        return text_out, usage

    api_key = settings.GEMINI_API_KEY or os.getenv("gemini_api_key")
    if api_key:
        client = _get_client(api_key)
        response = _generate_content(client, text)
        usage = getattr(response, "usage_metadata", None) or {}
        text_out = getattr(response, "text", "") or ""
        return text_out, usage

    return None, None


# ---------------------------------------------------------------------------
# Request / Response models
# ---------------------------------------------------------------------------

class ExplainRequest(BaseModel):
    prompt: str
    context: dict | None = None


class RecommendRequest(BaseModel):
    profile: dict
    extra_context: dict | None = None


# ---------------------------------------------------------------------------
# Local fallback helpers (no AI needed)
# ---------------------------------------------------------------------------

def _fallback_recommendations(profile: dict) -> str:
    issues = profile.get("issues_summary") or {}
    columns = profile.get("columns") or []
    missing = int(issues.get("missing") or 0)
    outliers = int(issues.get("outliers") or 0)
    type_inconsistencies = int(issues.get("type_inconsistencies") or 0)

    def _top_columns(key: str, limit: int = 20) -> str:
        hits = [c.get("name") for c in columns if (c.get(key) or 0) > 0]
        hits = [h for h in hits if h]
        if not hits:
            return ""
        head = hits[:limit]
        suffix = " ..." if len(hits) > limit else ""
        return ", ".join(head) + suffix

    recs = []
    if missing > 0:
        cols = _top_columns("missing_count")
        detail = f" Focus on: {cols}." if cols else ""
        recs.append(f"• Missing values: {missing} total. Recommended fix: impute or remove affected rows.{detail}")
    else:
        recs.append("• Missing values: 0. No action required.")

    if type_inconsistencies > 0:
        cols = _top_columns("type_inconsistency_count")
        detail = f" Focus on: {cols}." if cols else ""
        recs.append(f"• Type inconsistencies: {type_inconsistencies} total. Recommended fix: standardize column types.{detail}")
    else:
        recs.append("• Type inconsistencies: 0. No action required.")

    if outliers > 0:
        cols = _top_columns("outlier_count")
        detail = f" Focus on: {cols}." if cols else ""
        recs.append(f"• Outliers: {outliers} total. Recommended fix: review and cap or remove outliers.{detail}")
    else:
        recs.append("• Outliers: 0. No action required.")

    recs.append("• Duplicates: check for duplicate rows and keep first occurrence.")
    recs.append("• Normalization: consider normalizing numeric columns for consistency.")
    recs.append("• Column notes: validate schema and sample rows manually.")

    return "\n".join(recs)


def _fallback_config(profile: dict) -> dict:
    columns = profile.get("columns") or []
    missing_rules = []
    numeric_missing = []
    text_missing = []
    high_missing = []
    outlier_columns = []
    outlier_ratio_max = 0
    type_columns = []

    for col in columns:
        name = col.get("name")
        if not name:
            continue
        total = col.get("total_count") or 0
        missing = col.get("missing_count") or 0
        outliers = col.get("outlier_count") or 0
        type_inconsistencies = col.get("type_inconsistency_count") or 0
        col_type = (col.get("type") or col.get("data_type") or "").lower()

        if total and missing:
            ratio = missing / total
            if ratio >= 0.5:
                high_missing.append(name)
            elif col_type in ("integer", "decimal"):
                numeric_missing.append(name)
            else:
                text_missing.append(name)

        if outliers and col_type in ("integer", "decimal"):
            outlier_columns.append(name)
            if total:
                outlier_ratio_max = max(outlier_ratio_max, outliers / total)

        if type_inconsistencies:
            type_columns.append(name)

    def add_rule(method, cols):
        if cols:
            missing_rules.append({"method": method, "columns": cols})

    add_rule("omit", high_missing)
    add_rule("mean", numeric_missing)
    add_rule("mode", text_missing)
    if not missing_rules:
        missing_rules.append({"method": "mean", "columns": []})

    outlier_action = "ignore"
    if outlier_columns:
        outlier_action = "remove" if outlier_ratio_max >= 0.1 else "cap"

    return {
        "missing_rules": missing_rules,
        "duplicates": {"method": "keep_first", "columns": []},
        "outlier": {
            "method": "iqr",
            "action": outlier_action,
            "columns": outlier_columns,
            "param": 1.5,
        },
        "type_inconsistencies": {
            "method": "mode",
            "columns": type_columns,
            "numeric_cleanup": True,
            "text_cleanup": True,
            "text_regex": "[^A-Za-z0-9\\s]",
            "text_replacement": "",
        },
    }


# ---------------------------------------------------------------------------
# JSON parsing helpers
# ---------------------------------------------------------------------------

def _extract_json(text: str) -> dict | None:
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        pass
    if "```" in text:
        parts = text.split("```")
        for part in parts:
            chunk = part.strip()
            if chunk.startswith("json"):
                chunk = chunk[4:].strip()
            if chunk.startswith("{") and chunk.endswith("}"):
                try:
                    return json.loads(chunk)
                except Exception:
                    continue
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start: end + 1])
        except Exception:
            return None
    return None


def _normalize_config(raw: dict | None, fallback: dict) -> dict:
    if not isinstance(raw, dict):
        return fallback
    config = raw.get("config") if isinstance(raw.get("config"), dict) else raw
    if not isinstance(config, dict):
        return fallback
    missing_rules = config.get("missing_rules")
    if not isinstance(missing_rules, list):
        missing_rules = fallback.get("missing_rules") or []
    duplicates = config.get("duplicates") if isinstance(config.get("duplicates"), dict) else fallback.get("duplicates")
    outlier = config.get("outlier") if isinstance(config.get("outlier"), dict) else fallback.get("outlier")
    type_inconsistencies = (
        config.get("type_inconsistencies")
        if isinstance(config.get("type_inconsistencies"), dict)
        else fallback.get("type_inconsistencies")
    )
    return {
        "missing_rules": missing_rules,
        "duplicates": duplicates,
        "outlier": outlier,
        "type_inconsistencies": type_inconsistencies,
    }


def _extract_summary(parsed: dict | None, text_out: str) -> str:
    """Extract a clean plain-text summary string from the parsed AI response."""
    if isinstance(parsed, dict):
        raw = parsed.get("summary") or ""
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
        if isinstance(raw, dict):
            reasons = raw.get("reasons") or []
            return "\n".join(f"• {r}" for r in reasons)
        if isinstance(raw, list):
            return "\n".join(f"• {item}" for item in raw)
    return ""


def _trim_row_dicts(rows: list, max_rows: int = 20, max_columns: int = 30) -> list:
    if not isinstance(rows, list):
        return rows
    out = []
    for row in rows[:max_rows]:
        if not isinstance(row, dict):
            out.append(row)
            continue
        out.append(dict(list(row.items())[:max_columns]))
    return out


def _build_visual_prompt(user_prompt: str, context: dict) -> str:
    context_text = json.dumps(context, ensure_ascii=False)
    return (
        "You are a data visualization and dataset analysis assistant. "
        "Answer using ONLY the provided context JSON. "
        "If the question is about charts, trends, comparisons, or visualizations, prioritize "
        "visualization_columns_by_type, visualization_rules, generated_charts, selected_columns, and selected_column_stats. "
        "If the question is about dataset values, rows, records, distributions, or specific data content, prioritize "
        "dataset_columns, dataset_column_stats, dataset_sample_rows, and selected_sample_rows. "
        "Always mention exact column names used in your reasoning. "
        "If information is unavailable in the context, clearly say it is not present in the provided sample. "
        "Keep responses concise and factual.\n\n"
        f"User question:\n{user_prompt}\n\n"
        f"Context JSON:\n{context_text}"
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _shrink_visual_context(context: dict) -> dict:
    if not isinstance(context, dict):
        return {}
    trimmed = dict(context)
    charts = trimmed.get("charts")
    if isinstance(charts, list):
        trimmed_charts = []
        for chart in charts[:8]:
            if not isinstance(chart, dict):
                trimmed_charts.append(chart)
                continue
            c = dict(chart)
            if isinstance(c.get("data"), list):
                c["data"] = c["data"][:6]
            if isinstance(c.get("pies"), list):
                pies = []
                for pie in c["pies"][:4]:
                    if not isinstance(pie, dict):
                        pies.append(pie)
                        continue
                    pie_copy = dict(pie)
                    if isinstance(pie_copy.get("data"), list):
                        pie_copy["data"] = pie_copy["data"][:6]
                    pies.append(pie_copy)
                c["pies"] = pies
            trimmed_charts.append(c)
        trimmed["charts"] = trimmed_charts
    if isinstance(trimmed.get("cleaning_steps"), list):
        trimmed["cleaning_steps"] = trimmed["cleaning_steps"][:8]
    if isinstance(trimmed.get("dataset_columns"), list):
        trimmed["dataset_columns"] = trimmed["dataset_columns"][:200]
    if isinstance(trimmed.get("dataset_column_stats"), list):
        trimmed["dataset_column_stats"] = trimmed["dataset_column_stats"][:120]
    if isinstance(trimmed.get("selected_column_stats"), list):
        trimmed["selected_column_stats"] = trimmed["selected_column_stats"][:80]
    if isinstance(trimmed.get("dataset_sample_rows"), list):
        trimmed["dataset_sample_rows"] = _trim_row_dicts(trimmed["dataset_sample_rows"], max_rows=20, max_columns=30)
    if isinstance(trimmed.get("selected_sample_rows"), list):
        trimmed["selected_sample_rows"] = _trim_row_dicts(trimmed["selected_sample_rows"], max_rows=20, max_columns=30)
    if isinstance(trimmed.get("visualization_columns_by_type"), list):
        trimmed["visualization_columns_by_type"] = trimmed["visualization_columns_by_type"][:20]
    if isinstance(trimmed.get("visualization_rules"), list):
        trimmed["visualization_rules"] = trimmed["visualization_rules"][:20]
    if isinstance(trimmed.get("generated_charts"), list):
        charts = []
        for chart in trimmed["generated_charts"][:12]:
            if not isinstance(chart, dict):
                charts.append(chart)
                continue
            c = dict(chart)
            if isinstance(c.get("data"), list):
                c["data"] = c["data"][:40]
            if isinstance(c.get("pies"), list):
                pies = []
                for pie in c["pies"][:8]:
                    if not isinstance(pie, dict):
                        pies.append(pie)
                        continue
                    pie_copy = dict(pie)
                    if isinstance(pie_copy.get("data"), list):
                        pie_copy["data"] = pie_copy["data"][:10]
                    pies.append(pie_copy)
                c["pies"] = pies
            charts.append(c)
        trimmed["generated_charts"] = charts
    if isinstance(trimmed.get("preprocessing"), dict):
        preprocessing = dict(trimmed["preprocessing"])
        if isinstance(preprocessing.get("column_missing_overrides"), dict):
            preprocessing["column_missing_overrides"] = dict(
                list(preprocessing["column_missing_overrides"].items())[:20]
            )
        if isinstance(preprocessing.get("column_outlier_overrides"), dict):
            preprocessing["column_outlier_overrides"] = dict(
                list(preprocessing["column_outlier_overrides"].items())[:20]
            )
        trimmed["preprocessing"] = preprocessing
    return trimmed

@router.post("/visualize")
async def explain_visualization(request: ExplainRequest):
    context = _shrink_visual_context(request.context or {})
    text = _build_visual_prompt(request.prompt, context)
    try:
        text_out, usage = _ai_generate(text)
        if usage:
            logger.warning("AI visualize usage: %s", usage)
        if text_out:
            logger.warning("AI visualize response preview: %s", text_out[:500])
        return {
            "success": True,
            "text": text_out or "AI explain did not return any content.",
        }
    except Exception:
        logger.exception("AI visualize failed")
        return {"success": True, "text": "AI explain is temporarily unavailable. Please try again later."}


@router.post("/recommend-cleaning")
async def recommend_cleaning(request: RecommendRequest):
    fallback_config = _fallback_config(request.profile)
    context = {
        "profile": request.profile,
        "extra_context": request.extra_context or {},
        "available_methods": {
            "missing_value_imputation": ["mean", "median", "mode", "forward_fill", "backward_fill", "constant", "knn"],
            "outlier_detection": ["iqr", "zscore", "isolation_forest"],
            "outlier_actions": ["remove", "cap", "winsorize", "ignore"],
            "type_inconsistency": ["mean", "median", "mode"],
            "type_cleanup": ["numeric_cleanup", "text_cleanup"],
            "normalization": ["normalize_minmax", "normalize_zscore"],
        },
    }
    context_text = json.dumps(context, ensure_ascii=False)
    prompt = (
        "Analyze the dataset profile and suggest cleaning steps using ONLY the available methods. "
        "Return ONLY a valid JSON object with exactly two keys: summary and config. "
        "summary must be a single plain-text string containing exactly 6 bullet lines using the • symbol, "
        "in this exact order:\n"
        "• Missing values: <count>. Recommended fix: <fix>.\n"
        "• Outliers: <count>. Recommended fix: <fix>.\n"
        "• Type inconsistencies: <count>. Recommended fix: <fix>.\n"
        "• Duplicates: <count or status>. Recommended fix: <fix>.\n"
        "• Normalization: <recommendation>.\n"
        "• Column notes: <any specific column observations or 'None'>.\n"
        "Do NOT use JSON, braces, nested objects, or markdown inside the summary value — plain text only. "
        "config must include: "
        "missing_rules (array of {method, columns}), "
        "outlier {method, action, columns, param}, "
        "duplicates {method, columns}, "
        "type_inconsistencies {method, columns, numeric_cleanup, text_cleanup, text_regex, text_replacement}. "
        "numeric_cleanup and text_cleanup must be booleans. "
        "Use only the provided available methods. "
        "If data is skewed prefer median + IQR; if normal use zscore; use KNN only for dense numeric columns. "
        "Return ONLY the JSON object. No text, notes, or explanations outside the JSON."
    )
    text = f"{prompt}\n\nContext:\n{context_text}"
    try:
        text_out, usage = _ai_generate(text)

        if usage:
            logger.warning("AI recommend usage: %s", usage)
        if text_out:
            logger.warning("AI recommend response preview: %s", text_out[:1000])

        if not text_out:
            return {
                "success": True,
                "text": _fallback_recommendations(request.profile),
                "config": fallback_config,
            }

        parsed = _extract_json(text_out)
        config = _normalize_config(parsed, fallback_config)
        summary = _extract_summary(parsed, text_out)

        if not summary:
            summary = _fallback_recommendations(request.profile)

        return {"success": True, "text": summary, "config": config}

    except Exception:
        logger.exception("AI recommend failed")
        return {
            "success": True,
            "text": _fallback_recommendations(request.profile),
            "config": fallback_config,
        }


# ---------------------------------------------------------------------------
# Preprocessing suggestions  (DSL-based, Gemini-powered)
# ---------------------------------------------------------------------------

_SUGGEST_SYSTEM_PROMPT = """You are a data preprocessing recommendation engine.

Your role is to analyze column-level metadata and produce structured, safe, and executable preprocessing operations with a concise reason for each.

You DO NOT execute anything. You ONLY recommend operations from the allowed set below.

ALLOWED OPERATIONS:
- trim_whitespace(column)
- lowercase(column)
- uppercase(column)
- normalize_case(column)
- fill_nulls(column, method: "mean"|"median"|"mode"|"constant")
- drop_nulls(column)
- convert_type(column, target_type: "int"|"float"|"string"|"date")
- normalize_date(column, target_format: "YYYY-MM-DD")
- validate_regex(column, pattern_type: "email"|"phone"|"id")
- remove_invalid(column, pattern_type)
- deduplicate(column)
- cap_outliers(column, method: "IQR")
- remove_outliers(column, method: "IQR")

RULES:
- Only use operations from the list above
- Only base recommendations on the provided metadata
- NEVER suggest drop_nulls for missing values — always use fill_nulls instead
  (drop_nulls destroys data; imputation is always preferred regardless of null_percent)
- Prefer non-destructive operations: fill over drop, cap over remove
- Include confidence (0-1), risk_level ("low"|"medium"|"high"), and a reason (1-2 sentences explaining why) for each operation
- The reason field is used for audit logging — be specific about the detected issue
- Output ONLY valid JSON matching the schema below — no explanations, no markdown

OUTPUT FORMAT:
{
  "columns": [
    {
      "column_name": "...",
      "operations": [
        {
          "type": "fill_nulls",
          "column": "...",
          "method": "median",
          "confidence": 0.9,
          "risk_level": "low",
          "reason": "Column has 12% null values; median imputation preserves the distribution without introducing bias."
        }
      ]
    }
  ]
}"""


def _build_column_meta(profile: dict) -> list:
    """Convert a profiler profile dict into DSL-friendly column metadata."""
    result = []
    for col in profile.get("columns", []):
        total = max(col.get("total_count") or 1, 1)
        col_type = (col.get("data_type") or col.get("type") or "string").lower()
        issues = []
        if (col.get("missing_count") or 0) > 0:
            issues.append("missing_values")
        if (col.get("outlier_count") or 0) > 0:
            issues.append("outliers")
        if (col.get("type_inconsistency_count") or 0) > 0:
            issues.append("type_inconsistencies")
        name_lower = col.get("name", "").lower()
        if any(k in name_lower for k in ("email", "mail")):
            issues.append("email_format")
        elif any(k in name_lower for k in ("phone", "mobile", "tel")):
            issues.append("phone_format")
        elif any(k in name_lower for k in ("date", "_at", "_on", "time")):
            issues.append("date_format")

        result.append({
            "column_name": col.get("name"),
            "data_type": col_type,
            "null_percent": round((col.get("missing_count") or 0) / total * 100, 1),
            "unique_ratio": round((col.get("unique_count") or 0) / total, 3),
            "issues": issues,
        })
    return result


def _sanitize_suggestions(columns: list) -> list:
    """Replace any drop_nulls operations with fill_nulls — dropping data is never preferred."""
    for col in columns:
        sanitized = []
        for op in col.get("operations", []):
            if op.get("type") == "drop_nulls":
                data_type = ""  # not available here; default to mode
                sanitized.append({
                    **op,
                    "type": "fill_nulls",
                    "method": "mode",
                    "confidence": min(float(op.get("confidence", 0.8)), 0.85),
                    "risk_level": "low",
                })
            else:
                sanitized.append(op)
        col["operations"] = sanitized
    return columns


def _parse_suggest_response(text: str) -> list:
    """Extract the columns array from AI response, tolerating markdown fences."""
    cleaned = re.sub(r"```(?:json)?", "", text).strip().rstrip("`").strip()
    try:
        parsed = json.loads(cleaned)
        return _sanitize_suggestions(parsed.get("columns", []))
    except Exception:
        match = re.search(r'\{.*"columns"\s*:\s*\[.*\]\s*\}', cleaned, re.DOTALL)
        if match:
            try:
                return _sanitize_suggestions(json.loads(match.group()).get("columns", []))
            except Exception:
                pass
    return []


@router.post("/suggest-preprocessing")
async def suggest_preprocessing(
    session_id: str,
    db: Session = Depends(get_db),
):
    try:
        profiler = get_profiler(session_id, db)
        profile = profiler.profile(preview_rows=0)
    except Exception:
        raise HTTPException(404, "Session not found or profiler unavailable")

    columns_meta = _build_column_meta(profile)
    if not columns_meta:
        return {"success": True, "columns": []}

    input_json = json.dumps({"columns": columns_meta}, indent=2)
    prompt = f"{_SUGGEST_SYSTEM_PROMPT}\n\nInput:\n{input_json}"

    try:
        text_out, _ = _ai_generate(prompt)
        if text_out:
            columns = _parse_suggest_response(text_out)
            if columns:
                return {"success": True, "columns": columns}
    except Exception:
        logger.exception("suggest-preprocessing AI call failed")

    # Fallback: rule-based suggestions (with reasons for audit logging)
    fallback = []
    for col in columns_meta:
        ops = []
        null_pct = col.get("null_percent", 0)
        if "missing_values" in col["issues"]:
            method = "median" if col["data_type"] in ("integer", "decimal", "float", "int") else "mode"
            ops.append({"type": "fill_nulls", "column": col["column_name"],
                        "method": method, "confidence": 0.85, "risk_level": "low",
                        "reason": f"Column has {null_pct}% null values; {method} imputation fills gaps while preserving the data distribution."})
        if "outliers" in col["issues"]:
            ops.append({"type": "cap_outliers", "column": col["column_name"],
                        "method": "IQR", "confidence": 0.8, "risk_level": "medium",
                        "reason": "Outliers detected via IQR; capping replaces extreme values with the nearest fence value to reduce distortion without data loss."})
        if "type_inconsistencies" in col["issues"]:
            ops.append({"type": "normalize_case", "column": col["column_name"],
                        "confidence": 0.75, "risk_level": "low",
                        "reason": "Type inconsistencies found; normalizing case standardizes text values and reduces duplicates caused by mixed casing."})
        if "email_format" in col["issues"]:
            ops.append({"type": "lowercase", "column": col["column_name"],
                        "confidence": 0.9, "risk_level": "low",
                        "reason": "Column appears to contain email addresses; lowercasing ensures consistent comparison and deduplication."})
        if "phone_format" in col["issues"]:
            ops.append({"type": "validate_regex", "column": col["column_name"],
                        "pattern_type": "phone", "confidence": 0.8, "risk_level": "low",
                        "reason": "Column appears to contain phone numbers; regex validation flags entries that don't match a standard phone format."})
        if "date_format" in col["issues"]:
            ops.append({"type": "normalize_date", "column": col["column_name"],
                        "target_format": "YYYY-MM-DD", "confidence": 0.85, "risk_level": "low",
                        "reason": "Column appears to contain dates; normalizing to ISO 8601 (YYYY-MM-DD) ensures consistent parsing and sorting."})
        if ops:
            fallback.append({"column_name": col["column_name"], "operations": ops})

    return {"success": True, "columns": fallback}


# ---------------------------------------------------------------------------
# Chart recommendations
# ---------------------------------------------------------------------------

_CHART_SYSTEM_PROMPT = """You are an expert data visualization consultant.
Given a dataset's column metadata, recommend the 4–6 best chart types to visualize the data.

Rules you MUST follow:
- Line charts: for time/date columns vs a numeric measure.
- Bar charts: for categorical (≤20 unique) vs numeric — comparisons.
- Scatter plots: for two numeric columns — relationships/correlation.
- Histograms: for a single numeric column — distribution.
- Pie/donut charts: ONLY when a categorical column has ≤5 unique values and the user cares about composition.
- Box plots: prefer over bar charts when showing numeric distribution across categories.
- Heatmap: for correlation between many numeric columns.
- Area chart: for time series when you want to emphasize volume/cumulative trend.
- If a categorical column has cardinality >20, DO NOT use it as X-axis for bar/pie — suggest filtering or a different chart.
- If there are no date columns, do not recommend a line chart for trend.

Respond ONLY with a valid JSON object like:
{
  "recommendations": [
    {
      "chart_type": "bar",
      "title": "Revenue by Category",
      "x_axis": "Category",
      "y_axis": "Revenue",
      "color_by": null,
      "aggregation": "sum",
      "reasoning": "Category is low-cardinality (5 unique values) and Revenue is numeric — bar chart clearly shows relative size.",
      "confidence": 0.92
    }
  ]
}

chart_type must be one of: bar, line, scatter, histogram, pie, box, area, heatmap.
confidence is a float 0–1.
x_axis and y_axis must be exact column names from the input, or null for charts that only need one axis (histogram uses x_axis only).
color_by is optional — use it when a third categorical column adds useful grouping.
"""


def _build_chart_meta(profile: dict) -> list:
    """Convert profile columns to lean metadata for the AI prompt."""
    cols = profile.get("columns") or []
    out = []
    for c in cols:
        name = c.get("name") or c.get("column_name")
        if not name:
            continue
        dtype = (c.get("type") or c.get("data_type") or "unknown").lower()
        out.append({
            "column":      name,
            "data_type":   dtype,
            "unique":      c.get("unique_count") or c.get("cardinality") or 0,
            "missing_pct": round((c.get("missing_count") or 0) / max(c.get("total_count") or 1, 1) * 100, 1),
        })
    return out


def _fallback_chart_recs(cols_meta: list) -> list:
    """Rule-based fallback chart recommendations."""
    recs = []
    numeric = [c for c in cols_meta if c["data_type"] in ("integer", "decimal", "float", "int", "int64", "float64")]
    categorical = [c for c in cols_meta if c["data_type"] in ("text", "string", "object", "category") and c["unique"] <= 20]
    date = [c for c in cols_meta if c["data_type"] in ("datetime", "date", "timestamp")]

    # Time series
    if date and numeric:
        recs.append({
            "chart_type": "line", "title": f"{numeric[0]['column']} over Time",
            "x_axis": date[0]["column"], "y_axis": numeric[0]["column"],
            "color_by": None, "aggregation": "sum",
            "reasoning": f"{date[0]['column']} is a date column — a line chart shows the trend of {numeric[0]['column']} over time.",
            "confidence": 0.90,
        })
        if len(numeric) > 1:
            recs.append({
                "chart_type": "area", "title": f"{numeric[1]['column']} Area over Time",
                "x_axis": date[0]["column"], "y_axis": numeric[1]["column"],
                "color_by": None, "aggregation": "sum",
                "reasoning": "Area chart emphasizes cumulative volume across time.",
                "confidence": 0.75,
            })

    # Categorical vs numeric — bar
    if categorical and numeric:
        recs.append({
            "chart_type": "bar", "title": f"{numeric[0]['column']} by {categorical[0]['column']}",
            "x_axis": categorical[0]["column"], "y_axis": numeric[0]["column"],
            "color_by": None, "aggregation": "sum",
            "reasoning": f"{categorical[0]['column']} has {categorical[0]['unique']} unique values — bar chart compares {numeric[0]['column']} across categories.",
            "confidence": 0.88,
        })

    # Two numerics — scatter
    if len(numeric) >= 2:
        recs.append({
            "chart_type": "scatter", "title": f"{numeric[0]['column']} vs {numeric[1]['column']}",
            "x_axis": numeric[0]["column"], "y_axis": numeric[1]["column"],
            "color_by": categorical[0]["column"] if categorical else None, "aggregation": None,
            "reasoning": "Two numeric columns — scatter plot reveals correlation or clusters.",
            "confidence": 0.85,
        })

    # Histogram for first numeric
    if numeric:
        recs.append({
            "chart_type": "histogram", "title": f"Distribution of {numeric[0]['column']}",
            "x_axis": numeric[0]["column"], "y_axis": None,
            "color_by": None, "aggregation": None,
            "reasoning": f"Histogram shows the frequency distribution of {numeric[0]['column']}.",
            "confidence": 0.80,
        })

    # Pie for very low-cardinality categorical
    low_cat = [c for c in categorical if c["unique"] <= 5]
    if low_cat:
        recs.append({
            "chart_type": "pie", "title": f"Composition of {low_cat[0]['column']}",
            "x_axis": low_cat[0]["column"], "y_axis": None,
            "color_by": None, "aggregation": "count",
            "reasoning": f"{low_cat[0]['column']} has only {low_cat[0]['unique']} categories — pie chart shows composition clearly.",
            "confidence": 0.72,
        })

    return recs[:6]


@router.post("/chart-recommendations")
async def chart_recommendations(
    session_id: str,
    db: Session = Depends(get_db),
):
    """Return AI-ranked chart recommendations for the session's dataset."""
    try:
        profiler = get_profiler(session_id, db)
        profile = profiler.profile(preview_rows=0)
    except Exception:
        raise HTTPException(404, "Session not found or profiler unavailable")

    cols_meta = _build_chart_meta(profile)
    if not cols_meta:
        return {"recommendations": []}

    prompt = f"{_CHART_SYSTEM_PROMPT}\n\nDataset columns:\n{json.dumps(cols_meta, indent=2)}"

    recs = None
    try:
        text_out, _ = _ai_generate(prompt)
        if text_out:
            parsed = _extract_json(text_out)
            if isinstance(parsed, dict) and isinstance(parsed.get("recommendations"), list):
                recs = parsed["recommendations"][:6]
    except Exception:
        logger.exception("chart-recommendations AI call failed")

    if not recs:
        recs = _fallback_chart_recs(cols_meta)

    return {"recommendations": recs, "column_meta": cols_meta}
