"""Convert graphical profiles into public routes and private session keys. Probe one model at a time."""

from time import monotonic
from urllib.parse import unquote
import uuid

from .budget import BudgetExceeded
from .model_router import (
    _FIELDS, _IDENTIFIER, _check_adapter, _reserve_cost, _settle, _transport, _validate_key, _validate_profile,
)

_PROMPT = 'Return only the JSON object {"ok":true}.'
_CHECK = {"role": "connection", "instructions": _PROMPT}
_REJECTIONS = {
    400: "请求参数不受支持，请检查模型的 JSON 输出和令牌上限。",
    401: "认证失败，请核对密钥与厂商。",
    403: "访问被拒绝，请检查密钥和模型权限。",
    404: "找不到模型或接口，请核对模型 ID 与地址。",
    405: "接口不接受此请求，请检查服务地址。",
    422: "接口拒绝请求参数，请核对模型与输出格式。",
    429: "服务限流或额度不足，请检查厂商配额。",
}


class SetupError(ValueError):
    """An operator-facing message that never includes request or provider data."""


def make_routes(profiles, *, archived=False):
    """Build the same frozen router configuration used by the CLI, without storing key values."""
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= 32:
        raise SetupError("请配置 1 至 32 个模型。")
    specs, keys = {}, {}
    for index, row in enumerate(profiles, 1):
        if (not isinstance(row, dict) or not _FIELDS <= row.keys()
                or row.keys() - _FIELDS - {"id", "base_url", "key"}):
            raise SetupError("请完整填写厂商、模型 ID、价格和输出上限。")
        name = row.get("id")
        if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name) or name in specs:
            raise SetupError("配置名需唯一，请使用 1 至 100 个英文字母、数字、点、横线或下划线。")
        spec = {k: row[k] for k in _FIELDS}
        spec["api_key_env"] = f"WORKSPACE_MODEL_{index}"
        if row["provider"] == "compatible":
            spec["base_url"] = row.get("base_url")
        elif row.get("base_url", "") != "":
            raise SetupError("只有兼容服务可以填写自定义接口地址。")
        try:
            _validate_profile(spec)
        except ValueError:
            raise SetupError("请核对厂商、模型 ID、单价、输出上限及接口地址。远程兼容接口需 HTTPS 且不可含密钥或查询参数。") from None
        key = row.get("key", "")
        if not archived:
            try:
                _validate_key(spec, key)
            except ValueError as exc:
                raise SetupError(str(exc)) from None
        specs[name] = spec
        keys[name] = key

    # An accidental paste into a public field, even on a different row, would be persisted.
    for name, spec in specs.items():
        url = spec.get("base_url", "")
        public = (name, spec["model"], url, unquote(url))
        if any(key and key in field for key in keys.values() for field in public):
            raise SetupError("请仅在密钥栏中填写 API 密钥。")
    names = list(specs)
    return dict(profiles=specs, default=names[0], judges=(names * 3)[:3]), keys


def probe(profile, budget):
    """Test JSON generation and account for it without committing to this route for future work."""
    if budget.simulated:
        raise SetupError("离线演示预算不能用于连接测试。")
    config, keys = make_routes([profile])
    name = config["default"]
    spec = config["profiles"][name]
    try:
        _check_adapter(spec)
    except ValueError:
        raise SetupError("请安装模型适配器（models）后重试。") from None
    spec["max_output_tokens"] = min(128, spec["max_output_tokens"])
    spec["timeout"] = 30
    driver = _transport(spec, api_key=keys[name])
    uid = uuid.uuid4().hex
    hold = _reserve_cost(spec, _PROMPT, _CHECK)
    try:
        budget.reserve(uid, "connection", hold, details=dict(profile=name, **{k: spec[k] for k in _FIELDS}))
    except BudgetExceeded:
        raise SetupError("未发出测试请求，请检查可用预算及待核对费用。") from None
    start = monotonic()
    try:
        reply = driver.complete_json(_PROMPT, _CHECK)
    except Exception:
        # Never forward transport exceptions, upstream messages or response bodies to the browser.
        reply = None
    finally:
        elapsed = round(1000 * (monotonic() - start))
        failure = _REJECTIONS.get(driver.http_status)
        paid = _settle(budget, uid, driver, spec, hold, rejected=bool(failure), report_model=False)
    if failure:
        raise SetupError(failure)
    if paid is None:
        raise SetupError("未取得有效用量回执，费用待核对，已暂停后续调用。")
    if not isinstance(reply, dict) or reply.get("ok") is not True:
        raise SetupError("连接测试失败，请检查服务地址、模型 ID 和 JSON 输出支持。")
    return dict(ok=True, cost=paid, tokens=driver.usage["prompt_tokens"] + driver.usage["completion_tokens"],
                latency_ms=elapsed)
