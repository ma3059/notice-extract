from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
import orjson
import os
import yaml

logger = logging.getLogger("llm_service")


@dataclass(frozen=True)
class VLLMConfig:
    base_url: str
    model: str
    timeout_seconds: int
    temperature: float
    max_tokens: int


def _default_root() -> Path:
    env_root = os.getenv("NOTICE_EXTRACT_ROOT")
    if env_root:
        return Path(env_root)
    return Path(__file__).resolve().parents[3]


def _load_models_cfg() -> VLLMConfig:
    root = _default_root()
    cfg_path = os.getenv("MODELS_CONFIG", str(root / "configs" / "models.yaml"))
    if not Path(cfg_path).exists():
        fallback = Path("/app/configs/models.yaml")
        if fallback.exists():
            cfg_path = str(fallback)

    with open(cfg_path, "r", encoding="utf-8") as f:
        y = yaml.safe_load(f)

    v = y["vllm"]
    return VLLMConfig(
        base_url=v["base_url"].rstrip("/"),
        model=v["model"],
        timeout_seconds=int(v.get("timeout_seconds", 120)),
        temperature=float(v.get("temperature", 0.0)),
        max_tokens=int(v.get("max_tokens", 2048)),
    )


def _read_prompt(prompt_path: Path) -> str:
    if not prompt_path.exists():
        raise FileNotFoundError(f"Prompt not found: {prompt_path}")
    return prompt_path.read_text(encoding="utf-8").strip()


def _safe_preview(text: str, limit: int = 800) -> str:
    if not text:
        return ""
    return text[:limit].replace("\n", "\\n")


def _strip_code_fence(text: str) -> str:
    t = text.strip()
    t = re.sub(r"^\s*```json\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^\s*```\s*", "", t)
    t = re.sub(r"\s*```\s*$", "", t)
    return t.strip()


def _remove_thinking_block(text: str) -> str:
    """
    Remove Qwen-style thinking block safely.

    Rules:
    1) If </think> exists, keep only the content after it.
    2) If text starts with <think> but no closing </think>, treat it as invalid final answer.
    3) Also remove any complete <think>...</think> blocks appearing anywhere.
    """
    if not text:
        return text

    t = text.strip()

    # Case 1: starts with thinking and has closing tag
    if t.startswith("<think>"):
        end_idx = t.find("</think>")
        if end_idx == -1:
            raise ValueError("Model returned thinking content without final answer")
        t = t[end_idx + len("</think>") :].strip()

    # Case 2: remove any remaining full think blocks
    t = re.sub(r"<think>.*?</think>", "", t, flags=re.DOTALL | re.IGNORECASE).strip()
    return t


def _clean_model_output(text: str) -> str:
    """
    Clean model output before JSON parsing.

    Important:
    - DO NOT cut from the first '{' blindly before removing <think>,
      otherwise examples like {"items":[]} inside reasoning will be mistaken as final answer.
    """
    if not text:
        return text

    t = text.strip()

    # 1) remove qwen thinking first
    t = _remove_thinking_block(t)

    # 2) remove code fences
    t = _strip_code_fence(t)

    # 3) remove common leading noise
    noisy_prefixes = [
        "以下是提取结果：",
        "下面给出JSON结果：",
        "JSON如下：",
        "以下是JSON结果：",
        "下面是提取结果：",
        "请看JSON结果：",
        "输出如下：",
    ]
    for p in noisy_prefixes:
        if t.startswith(p):
            t = t[len(p):].strip()

    return t.strip()


def _extract_first_json_value(text: str) -> Optional[str]:
    """
    Extract first complete JSON object/array from text.
    """
    if not text:
        return None

    t = text.strip()
    if (t.startswith("{") and t.endswith("}")) or (t.startswith("[") and t.endswith("]")):
        return t

    decoder = json.JSONDecoder()
    for i, ch in enumerate(t):
        if ch not in "{[":
            continue
        try:
            _, end = decoder.raw_decode(t[i:])
            return t[i : i + end]
        except Exception:
            continue
    return None


def _normalize_extract_obj(obj: Any) -> Dict[str, Any]:
    """
    Normalize model JSON into {'items': [...]}.
    """
    if isinstance(obj, list):
        return {"items": obj}

    if not isinstance(obj, dict):
        raise ValueError("Model output JSON is neither object nor array")

    if isinstance(obj.get("items"), list):
        return {"items": obj["items"]}

    for key in ["item_list", "results", "result", "data", "list", "rows"]:
        if isinstance(obj.get(key), list):
            return {"items": obj[key]}

    # compat single item object
    single_item_hints = {"类型", "质量层次", "品种名称", "规格", "型号", "数量", "单价", "总金额"}
    if any(k in obj for k in single_item_hints):
        return {"items": [obj]}

    # fallback: first list value
    for value in obj.values():
        if isinstance(value, list):
            return {"items": value}

    raise ValueError("Invalid schema: missing 'items' list")


def _salvage_items_from_broken_json(text: str) -> Optional[Dict[str, Any]]:
    """
    Best-effort salvage when full JSON is invalid:
    - Try to locate items array region
    - Incrementally extract top-level {...} item objects
    - Keep only objects that can be parsed individually
    """
    if not text:
        return None

    t = text.strip()
    i = t.find('"items"')
    if i < 0:
        return None

    lb = t.find("[", i)
    if lb < 0:
        return None

    # if closing ] is missing, use tail as-is and rely on object scanning
    rb = t.rfind("]")
    arr_text = t[lb + 1: rb] if rb > lb else t[lb + 1:]

    items = []
    depth = 0
    in_str = False
    escape = False
    start = -1

    for idx, ch in enumerate(arr_text):
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
            continue

        if ch == '"':
            in_str = True
            continue

        if ch == "{":
            if depth == 0:
                start = idx
            depth += 1
            continue

        if ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start >= 0:
                    chunk = arr_text[start:idx + 1]
                    try:
                        obj = orjson.loads(chunk)
                        if isinstance(obj, dict):
                            items.append(obj)
                    except Exception:
                        pass
                    start = -1

    if items:
        return {"items": items}
    return None


def _escape_control_chars_in_json_strings(s: str) -> str:
    """
    Escape raw control chars within JSON strings (e.g. literal newlines from model output).
    """
    out: list[str] = []
    in_str = False
    escape = False

    for ch in s:
        if in_str:
            if escape:
                out.append(ch)
                escape = False
                continue

            if ch == "\\":
                out.append(ch)
                escape = True
                continue

            if ch == '"':
                out.append(ch)
                in_str = False
                continue

            # JSON strings cannot contain raw control chars
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                out.append("\\r")
                continue
            if ch == "\t":
                out.append("\\t")
                continue

            out.append(ch)
            continue

        out.append(ch)
        if ch == '"':
            in_str = True

    return "".join(out)


def _try_parse_with_trimmed_suffix(cleaned: str, max_trim: int = 1200) -> Optional[Dict[str, Any]]:
    """
    Try to recover when model appends a broken tail near the end.
    Keep JSON prefix ending at a plausible object close and parse it.
    """
    if not cleaned:
        return None

    end = cleaned.rfind("}")
    if end < 0:
        return None

    trimmed = 0
    while end >= 0 and trimmed <= max_trim:
        cand = cleaned[: end + 1]
        try:
            return _normalize_extract_obj(orjson.loads(cand))
        except Exception:
            prev = cleaned.rfind("}", 0, end)
            if prev < 0:
                break
            trimmed += (end - prev)
            end = prev

    return None


def _parse_json_strict(text: str) -> Dict[str, Any]:
    cleaned = _clean_model_output(text)

    try:
        return _normalize_extract_obj(orjson.loads(cleaned))
    except Exception:
        pass

    repaired = _escape_control_chars_in_json_strings(cleaned)
    if repaired != cleaned:
        try:
            return _normalize_extract_obj(orjson.loads(repaired))
        except Exception:
            pass

    j = _extract_first_json_value(repaired)
    if j:
        try:
            return _normalize_extract_obj(orjson.loads(j))
        except Exception:
            pass

    trimmed_obj = _try_parse_with_trimmed_suffix(repaired)
    if trimmed_obj is not None:
        return _normalize_extract_obj(trimmed_obj)

    salvaged = _salvage_items_from_broken_json(repaired)
    if salvaged is not None:
        return _normalize_extract_obj(salvaged)

    raise ValueError("No JSON value found in model output")


def _log_usage(task_log: logging.Logger, data: Dict[str, Any]) -> None:
    usage = data.get("usage") or {}
    pt = usage.get("prompt_tokens")
    ct = usage.get("completion_tokens")
    tt = usage.get("total_tokens")
    if pt is not None or ct is not None or tt is not None:
        task_log.info(
            "llm usage | prompt_tokens=%s | completion_tokens=%s | total_tokens=%s",
            pt, ct, tt,
        )
    else:
        task_log.info("llm usage | (no usage returned by vLLM)")


def _raise_for_http_error(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return

    raw_text = resp.text or ""
    err_msg = ""
    try:
        err_obj = resp.json()
        if isinstance(err_obj, dict):
            if isinstance(err_obj.get("error"), dict):
                err_msg = (
                    err_obj["error"].get("message")
                    or err_obj["error"].get("detail")
                    or str(err_obj["error"])
                )
            else:
                err_msg = (
                    err_obj.get("detail")
                    or err_obj.get("message")
                    or str(err_obj)
                )
        else:
            err_msg = str(err_obj)
    except Exception:
        err_msg = raw_text.strip()

    msg_lower = (err_msg or "").lower()
    if any(k in msg_lower for k in [
        "maximum context length",
        "context length",
        "prompt is too long",
        "prompt too long",
        "too many tokens",
        "tokens exceed",
        "exceeded the max",
        "input too large",
    ]):
        raise RuntimeError(f"Model context length exceeded. Raw error: {err_msg}")

    raise RuntimeError(f"LLM request failed (HTTP {resp.status_code}): {err_msg}")


def _extract_finish_reason_from_response(data: Dict[str, Any]) -> Optional[str]:
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return None
    reason = choices[0].get("finish_reason")
    if reason is None:
        return None
    return str(reason)


def _extract_content_from_response(data: Dict[str, Any]) -> str:
    choices = data.get("choices") or []
    if not choices:
        raise ValueError("No choices returned by model")

    choice0 = choices[0]

    # chat/completions
    msg = choice0.get("message")
    if isinstance(msg, dict):
        content = msg.get("content", "")
        if isinstance(content, list):
            texts = []
            for part in content:
                if isinstance(part, dict) and part.get("type") == "text":
                    texts.append(part.get("text", ""))
            content = "".join(texts)
        if isinstance(content, str) and content.strip():
            return content

    # completions
    text = choice0.get("text", "")
    if isinstance(text, str) and text.strip():
        return text

    raise ValueError("Empty completion text from model output")


async def _post_chat_completions(
    cfg: VLLMConfig,
    system_prompt: str,
    user_prompt: str,
    enforce_json: bool = False,
) -> httpx.Response:
    """
    Prefer chat/completions and explicitly disable Qwen thinking.
    """
    url = f"{cfg.base_url}/chat/completions"
    payload = {
        "model": cfg.model,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "chat_template_kwargs": {
            "enable_thinking": False
        },
    }
    if enforce_json:
        # 尽量约束服务端返回合法 JSON（部分服务端可能不支持）
        payload["response_format"] = {"type": "json_object"}

    timeout = httpx.Timeout(
        timeout=cfg.timeout_seconds,
        connect=min(cfg.timeout_seconds, 30),
        read=cfg.timeout_seconds,
        write=min(cfg.timeout_seconds, 30),
    )
    async with httpx.AsyncClient(timeout=timeout) as client:
        return await client.post(url, json=payload)


async def _post_completions_fallback(
    cfg: VLLMConfig,
    system_prompt: str,
    user_prompt: str,
) -> httpx.Response:
    """
    Fallback for servers that do not support chat/completions.
    Keep a very hard JSON-only guard.
    """
    url = f"{cfg.base_url}/completions"
    json_guard = (
        "你必须直接输出且只能输出1个合法JSON对象。"
        "输出第一个字符必须是{，最后一个字符必须是}。"
        "禁止输出任何解释、分析、思考过程、前言、后记、markdown、代码块、```json标记。"
        "禁止输出“好的”“首先”“下面给出”“我来分析”等文字。"
        "若无法提取，输出{\"items\":[]}。"
    )
    prompt = f"{system_prompt}\n\n{user_prompt}\n\n{json_guard}".strip()

    payload = {
        "model": cfg.model,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
        "prompt": prompt,
        "stop": ["</think>", "\n好的", "\n首先", "\n下面给出", "\n以下是", "```"],
    }

    timeout = httpx.Timeout(
        timeout=cfg.timeout_seconds,
        connect=min(cfg.timeout_seconds, 30),
        read=cfg.timeout_seconds,
        write=min(cfg.timeout_seconds, 30),
    )
    async with httpx.AsyncClient(timeout=timeout) as client:
        return await client.post(url, json=payload)


async def chat_extract_items(
    candidates_text: str,
    prompts_dir: Path,
    task_log: logging.Logger,
    retries: int = 1,
    allow_empty_items: bool = True,
) -> Dict[str, Any]:
    """
    Call vLLM OpenAI-compatible API and return parsed dict:
      {"items":[...]}
    Strategy:
    1) prefer /chat/completions with thinking disabled
    2) fallback to /completions only when chat endpoint unsupported
    """
    cfg = _load_models_cfg()

    system_prompt = _read_prompt(prompts_dir / "extract_items.system.md")
    user_tpl = _read_prompt(prompts_dir / "extract_items.user.md")
    user_prompt = user_tpl.replace("{{CANDIDATES}}", candidates_text)

    task_log.info(
        "llm prompt meta | candidates_chars=%s | system_chars=%s | user_chars=%s",
        len(candidates_text),
        len(system_prompt),
        len(user_prompt),
    )

    last_err: Optional[Exception] = None

    for attempt in range(retries + 1):
        try:
            used_mode = "chat"
            task_log.info(
                "llm call | attempt=%s | mode=%s | base_url=%s | model=%s",
                attempt + 1,
                used_mode,
                cfg.base_url,
                cfg.model,
            )

            req_user_prompt = user_prompt
            if attempt > 0:
                req_user_prompt = (
                    user_prompt
                    + "\n\n【重试强约束】必须覆盖候选中的全部明细表数据行；"
                    + "若候选含明细行，严禁输出{\"items\":[]}。"
                    + "\n【重试JSON约束】仅输出1个可被标准JSON解析器解析的JSON对象；"
                    + "字符串内禁止原始换行/制表符，必须使用转义；"
                    + "禁止在JSON对象后输出任何额外字符。"
                )

            # 默认走普通 chat（避免 vLLM structured output 兼容问题）
            resp = await _post_chat_completions(cfg, system_prompt, req_user_prompt, enforce_json=False)

            # only fallback when endpoint unsupported
            if resp.status_code in (404, 405, 501):
                used_mode = "completions"
                task_log.warning(
                    "chat/completions unsupported (status=%s), fallback to completions",
                    resp.status_code,
                )
                resp = await _post_completions_fallback(cfg, system_prompt, user_prompt)

            _raise_for_http_error(resp)

            data = resp.json()
            _log_usage(task_log, data)

            finish_reason = _extract_finish_reason_from_response(data)
            content = _extract_content_from_response(data)
            task_log.info(
                "llm response received | mode=%s | finish_reason=%s | chars=%s",
                used_mode,
                finish_reason,
                len(content),
            )

            if not isinstance(content, str) or not content.strip():
                raise ValueError("Empty completion text from model output")

            cleaned = _clean_model_output(content)
            task_log.info(
                "llm response cleaned | chars=%s | preview=%s",
                len(cleaned),
                _safe_preview(cleaned, 400),
            )

            # 若服务端因为长度截断，优先给出更明确错误
            if finish_reason and str(finish_reason).lower() == "length":
                raise ValueError(
                    f"Model output truncated by max_tokens (finish_reason=length). cleaned_chars={len(cleaned)}"
                )

            try:
                obj = _parse_json_strict(cleaned)
            except Exception as pe:
                # 记录尾部，便于判断是否在 JSON 中途截断
                tail = cleaned[-300:] if cleaned else ""
                task_log.warning(
                    "llm json parse failed | finish_reason=%s | cleaned_chars=%s | tail=%s",
                    finish_reason,
                    len(cleaned),
                    _safe_preview(tail, 300),
                )
                preview = _safe_preview(content, 1200)
                raise ValueError(
                    f"Model output is not valid JSON. finish_reason={finish_reason}; cleaned_chars={len(cleaned)}; preview={preview}"
                ) from pe

            # 兜底：若解析后 items 为空，先做一次加强重试，避免模型保守返回空数组
            if not isinstance(obj.get("items"), list):
                raise ValueError("Invalid schema after parse/salvage: missing items list")

            if len(obj["items"]) == 0:
                if allow_empty_items:
                    task_log.info(
                        "llm returned empty items | attempt=%s | allow_empty_items=true",
                        attempt + 1,
                    )
                    return obj
                if attempt < retries:
                    task_log.warning(
                        "llm returned empty items | attempt=%s | retry_with_guard=true",
                        attempt + 1,
                    )
                    continue
                raise ValueError("Parsed JSON but items is empty")

            if "items" not in obj or not isinstance(obj["items"], list):
                raise ValueError("Invalid schema: missing 'items' list")

            return obj

        except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError, httpx.WriteError) as e:
            last_err = e
            task_log.warning(
                "llm network failed | attempt=%s | err_type=%s | err=%r",
                attempt + 1,
                type(e).__name__,
                e,
            )
            continue

        except Exception as e:
            last_err = e
            task_log.warning(
                "llm failed | attempt=%s | err_type=%s | err=%r",
                attempt + 1,
                type(e).__name__,
                e,
            )
            # 格式/解析/schema 错误不盲重试
            break

    err_type = type(last_err).__name__ if last_err else "UnknownError"
    raise RuntimeError(
        f"llm extract failed after retries. last_err_type={err_type}; last_err={last_err!r}"
    )