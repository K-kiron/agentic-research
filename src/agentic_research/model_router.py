"""Frozen role routing for a project, with one reservation per outbound attempt."""

from copy import copy, deepcopy
from decimal import Decimal, ROUND_CEILING
import hashlib
from importlib.util import find_spec
import json
import os
import re
import uuid
from urllib.parse import urlsplit

from .budget import BudgetExceeded
from .contracts import finite
from .llm import ChatDriver

_KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY", "google": "GEMINI_API_KEY"}
_FIELDS = {"model", "provider", "input_per_million", "output_per_million", "max_output_tokens"}
_OPTIONAL = {"api_key_env", "timeout", "base_url"}
_IDENTIFIER = re.compile(r"[A-Za-z0-9_.-]{1,100}")
_ROLES = {"agenda", "judge", "questions", "literature", "gap", "proposal", "design", "ideate", "implement",
          "review", "synthesis", "manuscript"}


def _charge(spec, inputs, outputs):
    # One USD per million tokens is one micro-USD per token.
    exact = inputs * Decimal(str(spec["input_per_million"])) + outputs * Decimal(str(spec["output_per_million"]))
    return int(exact.to_integral_value(rounding=ROUND_CEILING))


def _reserve_cost(spec, system, payload):
    size = len(system.encode()) + len(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode())
    return _charge(spec, size + 1024, spec["max_output_tokens"])


def _settle(budget, uid, driver, spec, hold, *, rejected=False, report_model=True):
    usage = dict(driver.usage)
    if report_model:
        usage["reported_model"] = getattr(driver, "reported_model", None)
    inputs, outputs = usage["prompt_tokens"], usage["completion_tokens"]
    paid = _charge(spec, inputs, outputs) if usage["reported_requests"] and inputs > 0 else None
    if not usage["requests"] or not hold:
        paid = 0
    # A definite refusal before generation can be corrected and tested again.
    if rejected and paid is None:
        paid = 0
    budget.settle(uid, paid, tokens=inputs + outputs, usage=usage)
    return paid


def _check_adapter(spec):
    if spec["provider"] != "compatible" and not find_spec("pydantic_ai"):
        raise ValueError("Install the models extra for native providers")


def _validate_key(spec, key):
    if spec["provider"] == "compatible" and key == "":
        if urlsplit(spec["base_url"]).hostname in {"127.0.0.1", "::1", "localhost"}:
            return
    if not isinstance(key, str) or not re.fullmatch(r'[!-~]{1,4096}', key) or '"' in key or "\\" in key:
        raise ValueError("请输入有效的 API 密钥，仅本机兼容服务可留空。")


def _transport(spec, *, api_key=None):
    provider = spec["provider"]
    options = dict(model=spec["model"], timeout=spec.get("timeout", 120),
                   max_output_tokens=spec["max_output_tokens"], api_key=api_key)
    if provider == "compatible":
        return ChatDriver(**options, base_url=spec["base_url"], api_key_env=spec.get("api_key_env", "OPENAI_API_KEY"))
    from .native_models import NativeDriver
    return NativeDriver(**options, provider=provider, api_key_env=spec.get("api_key_env", _KEYS[provider]))


def _validate_profile(spec):
    if not isinstance(spec, dict) or not _FIELDS <= spec.keys() or spec.keys() - _FIELDS - _OPTIONAL:
        raise ValueError("Expected a model, provider, token cap and explicit input/output rates")
    provider = spec["provider"]
    if provider not in (*_KEYS, "compatible"):
        raise ValueError("Unknown model provider")
    if not isinstance(spec["model"], str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,256}", spec["model"]):
        raise ValueError("Invalid model ID")
    if any(not finite(spec[k]) or not 0 <= spec[k] <= 100_000
           for k in ("input_per_million", "output_per_million")):
        raise ValueError("Expected finite, nonnegative USD prices per million tokens")
    limit = spec["max_output_tokens"]
    if type(limit) is not int or not 1 <= limit <= 10_000_000:
        raise ValueError("Expected an explicit output limit")
    if not finite(spec.get("timeout", 120)) or not 0 < spec.get("timeout", 120) <= 3600:
        raise ValueError("Invalid model timeout")
    if (provider == "compatible") != ("base_url" in spec):
        raise ValueError("Only compatible profiles require and accept base_url")
    key = spec.get("api_key_env", _KEYS.get(provider))
    if key is not None:
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_]\w*", key, re.ASCII):
            raise ValueError("Invalid API key variable name")
        owner = {v: k for k, v in _KEYS.items()} | {"GOOGLE_API_KEY": "google"}
        if key.upper() in owner and owner[key.upper()] != provider:
            raise ValueError("Use a dedicated provider key variable")
    elif "api_key_env" in spec:
        raise ValueError("Invalid API key variable name")
    if provider == "compatible":
        driver = _transport(spec)
        if driver._env and not key:
            raise ValueError("Explicit authentication required for this endpoint")


class _Judge:
    def __init__(self, router, index):
        self.router = router
        self.index = index
        self.model = router.profile("judge", index)
        self.name = f"{router.name}/judge-{index}"

    def respond(self, role, payload):
        if role != "judge":
            raise ValueError("Panel route is only for judging")
        return self.router._respond(role, payload, index=self.index)


class ModelRouter:
    def __init__(self, config, budget, on_event=None, *, shared=False, credentials=None):
        if budget.simulated:
            raise ValueError("Cannot dispatch model calls against a simulated budget")
        self._shared = shared
        if (not isinstance(config, dict) or config.keys() - {"profiles", "roles", "judges", "default", "role_limits"}
                or not {"profiles", "default"} <= config.keys()):
            raise ValueError("Expected profiles and a default model route")
        config = deepcopy(config)
        self._profiles = config["profiles"]
        self._default = config["default"]
        self._roles = config.get("roles", {})
        self._limits = config.get("role_limits", {})
        if not all(isinstance(d, dict) and all(isinstance(k, str) and _IDENTIFIER.fullmatch(k) for k in d)
                   for d in (self._roles, self._profiles, self._limits)):
            raise ValueError("Expected named model profiles, roles and limits")
        if self._roles.keys() - _ROLES or self._limits.keys() - _ROLES:
            raise ValueError("Unknown research role")
        self._judges = config.get("judges", [self._roles.get("judge", self._default)] * 3)
        if not isinstance(self._judges, list) or len(self._judges) != 3:
            raise ValueError("Supply three judge profiles")
        if any(not isinstance(name, str) or name not in self._profiles
               for name in [self._default, *self._roles.values(), *self._judges]):
            raise ValueError("Unknown model profile")
        if any(type(v) is not int or not 0 <= v <= 10**15 for v in self._limits.values()):
            raise ValueError("Role limits must be nonnegative integer micro-USD")
        destinations = {}
        for spec in self._profiles.values():
            _validate_profile(spec)
            provider = spec["provider"]
            variable = spec.get("api_key_env", _KEYS.get(provider))
            if variable:
                target = (provider, urlsplit(spec["base_url"]).netloc.lower() if provider == "compatible" else "")
                if destinations.setdefault(variable.upper(), target) != target:
                    raise ValueError("Use distinct credential variables for different destinations")
        self._credentials = None
        if credentials is not None:
            if not isinstance(credentials, dict) or credentials.keys() != self._profiles.keys():
                raise ValueError("请为所有模型配置提供本次会话的密钥。")
            for alias, spec in self._profiles.items():
                _validate_key(spec, credentials[alias])
            self._credentials = credentials.copy()
        blob = json.dumps(config, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        self.budget = budget
        self.name = "router-v1/" + budget.project_id + "/" + hashlib.sha256(blob).hexdigest()
        self.budget.bind("model-router", self.name)
        self._event = on_event or (lambda *args, **kwargs: None)

    def public_profiles(self):
        """Expose only the routing choices, never the endpoint or credential settings."""
        return [dict(id=name, provider=spec["provider"], model=spec["model"])
                for name, spec in self._profiles.items()]

    def _member_profile(self, member):
        profile = member.get("profile") if isinstance(member, dict) else None
        if not isinstance(profile, str) or profile not in self._profiles:
            raise ValueError("Unknown team member model profile")
        return profile

    def preflight_members(self, members):
        """Verify the configured team before any member incurs a cost."""
        self._preflight({self._member_profile(member) for member in members})

    def panel_profiles(self, members):
        """Identify destinations without exposing endpoint paths or key settings."""
        names = {self._member_profile(member) for member in members}
        result = []
        for info in self.public_profiles():
            if info["id"] not in names:
                continue
            spec = self._profiles[info["id"]]
            url = urlsplit(spec.get("base_url", ""))
            try:
                _validate_key(spec, "")
                required = False
            except ValueError:
                required = True
            result.append(dict(info, origin=f"{url.scheme}://{url.netloc}" if url.scheme else "",
                               required=required))
        return result

    def panel_session(self, members, keys=None):
        """Reuse frozen prices, team limits and ledger without writing to a sealed event stream."""
        session = copy(self)
        session._event = lambda *args, **kwargs: None
        if keys is not None:
            names = {self._member_profile(member) for member in members}
            if not isinstance(keys, dict) or keys.keys() - names:
                raise ValueError("Unknown profile")
            session._credentials = {name: keys.get(name, "") for name in names}
            for name, key in session._credentials.items():
                _validate_key(self._profiles[name], key)
        session.preflight_members(members)
        return session

    def contains_key(self, text):
        return any(key and key in text for key in (self._credentials or {}).values())

    def _preflight(self, profiles):
        """Fail before a paid panel begins if a configured reviewer is unavailable locally."""
        for name in profiles:
            spec = self._profiles[name]
            _check_adapter(spec)
            if self._credentials is not None:
                continue
            variable = spec.get("api_key_env", _KEYS.get(spec["provider"]))
            if variable:
                key = os.getenv(variable)
                if not key or not key.isascii() or not key.isprintable() or " " in key:
                    raise ValueError(f"Missing or invalid API key for model profile {name}")

    def profile(self, role, judge_index=None):
        if judge_index is not None:
            if type(judge_index) is not int or not 1 <= judge_index <= 3:
                raise ValueError("Judge index must be 1, 2 or 3")
            return self._judges[judge_index - 1]
        return self._roles.get(role, self._default)

    def judge(self, index):
        return _Judge(self, index)

    def respond(self, role, payload):
        return self._respond(role, payload)

    def respond_capped(self, role, payload, max_micros):
        if type(max_micros) is not int or max_micros < 0:
            raise ValueError("Invalid per-request budget")
        return self._respond(role, payload, max_micros=max_micros)

    def respond_member(self, role, payload, member, *, group_limit, version, max_micros=None):
        """Use the member's explicit route with the stage's normal protocol and role ceiling."""
        if not isinstance(role, str) or role not in _ROLES or not isinstance(member, dict):
            raise ValueError("Expected a research role and a team member")
        if max_micros is not None and (type(max_micros) is not int or max_micros < 0):
            raise ValueError("Invalid per-request budget")
        return self._respond(role, payload, member=member.copy(), group_limit=group_limit,
                             version=version, max_micros=max_micros)

    def _respond(self, role, payload, **routing):
        system, request, excerpts = ChatDriver.prepare(role, payload)
        result = self.complete_json(role, system, request, **routing)
        return ChatDriver.normalize(role, result, excerpts)

    def complete_json(self, role, system, payload, *, index=None, max_micros=None, member=None,
                      group_limit=None, version=None):
        if member is not None:
            if index is not None:
                raise ValueError("A team member cannot also use a numbered judge route")
            profile = self._member_profile(member)
            self._preflight({profile})
        else:
            profile = self.profile(role, index)
            self._preflight({self._default, *self._roles.values(), *self._judges})
        spec = self._profiles[profile]
        # Use the actual indexed payload, not an estimate from the original source files.
        hold = _reserve_cost(spec, system, payload)
        if max_micros is not None and hold > max_micros:
            raise BudgetExceeded("Call exceeds the authorized request limit", increasable=False)
        driver = _transport(spec, api_key=self._credentials[profile] if self._credentials is not None else None)
        uid = uuid.uuid4().hex
        details = {k: spec[k] for k in _FIELDS}
        details.update(profile=profile, routing=self.name, judge=index)
        self.budget.reserve(uid, role, hold, final=role in {"synthesis", "manuscript"},
                            role_limit=self._limits.get(role), details=details, shared=self._shared,
                            member=member, group_limit=group_limit, version=version)
        fields = {"attempt_id": uid, "role": role}
        if member is not None:
            fields.update(member_id=member["id"], version=version)
        accepted = False
        try:
            self._event("budget.reserved", "已预留模型费用", amount=hold, **fields)
            result = driver.complete_json(system, payload)
            accepted = True
            return result
        finally:
            paid = _settle(self.budget, uid, driver, spec, hold)
            self._event("budget.settled" if accepted and paid is not None else "budget.failed",
                        "模型费用待核对" if paid is None else ("模型费用已结算" if accepted else "模型请求失败，已记账"),
                        amount=paid, **fields)
