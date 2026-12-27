"""A narrow executable estimator contract for paired intervention experiments."""

import ast
import hashlib
import json
import math
import operator
import os
from pathlib import Path

MODEL = "GPT-2 Small · blocks.7.hook_resid_pre · SAE"
TASK = """First-letter prediction on GPT-2 Small with a matching sparse autoencoder (SAE).
Use two letters A/B crossed with two prompt lengths, equal numbers per cell.
Short and long prompts contain 4 and 14 balanced demonstrations respectively. Length is
confounded with demonstration content. Use the last token before block 7 and logit(' A')
minus logit(' B'). On development, require variance and >=3 positive activations per cell,
select the four highest absolute pooled slopes and estimate pooled versus within-cell
OLS slopes (one common slope after cell demeaning) on each latent. A separate holdout measures
the effects of signed SAE decoder edits at epsilon and half epsilon in fit-set SD units.
Compare paired absolute prediction error using 1 - within MAE / pooled MAE.
The PI chooses one analysis_mode before any pilot, which takes precedence over narrative.
"full" uses only signed full-dose edits for primary MAEs and the interval, with a separate
half-dose sensitivity check. Compare full and half central derivatives in EACH cell.
"joint" weights both doses equally for primary MAEs and the interval, checking central
derivative stability across all prompts per direction. Stability is mean absolute
derivative difference divided by mean absolute half-dose derivative. Use the worst
discrepancy over the prescribed checks. Never switch modes after a pilot.
The target is at least 50% reduction, with a stratified paired 95% bootstrap interval.
A pilot on the first direction checks local stability. Require A/B accuracy above 0.5
and a relative central derivative discrepancy <=0.25. Check all four directions in the
final. Require interval lower bound >=0.5 for support, upper bound <0.5 for rejection,
otherwise inconclusive. Any failed diagnostics make the final inconclusive.
Only the edit size may change between pilots. No selection on final measurements.
A positive result cannot establish that the grouping variables cause the discrepancy."""
DESIGN = """Check the exact question and its references against the available experiment.
Return {"applicable":boolean,"hypothesis":string,"method":string,"controls":string,
"limits":string,"epsilon":number,"n_per_group":integer,"analysis_mode":"full" or "joint"}.
Recommend one mode and use its exact endpoint and stability rules in the method.
Set applicable false if the question cannot be answered by this task or does not target the
specified reduction. Do not substitute a different question. Address the relevant objection
and give operational predictions, conditions for falsification and limits on interpretation.
Choose an initial small nonzero perturbation epsilon between 0.04 and 0.25 in fit-set SD,
leaving room for a half-dose sensitivity check. Choose 16 to 32 examples per group per split.
These are real measurements yet to be made. Use concise Chinese for PI-facing text."""
IMPLEMENT = """Write the executable analysis kernel for the planned measurement. Return {"source":string}.
Write exactly two plain Python function definitions with a colon and indented return.
def slopes(xy, xx, wxy, wxx) returns the pair (pooled OLS slope, within-group OLS slope).
xy and xx are the sums of centered cross-products and centered squared activations.
wxy and wxx are their within-group counterparts. All denominators are positive.
def effect(plus, minus, step) returns the two-sided central derivative of the logit contrast
from the two signed observations with positive step. Each function body must be a single return.
Use parameter names, numeric literals, tuples and +-*/ only. No imports, calls, annotations,
assignments, defaults, tests, decorators, or explanatory strings. No markdown."""
REVIEW = """Review pilot diagnostics and decide how to adjust the intervention size on development
data. Return {"analysis":string,"next_step":string,"next_epsilon":number}.
Explain stability and coverage. Recommend one distinct size between 0.01 and 0.5 SD to check
sensitivity before finalization. Prefer half the current size for nonlinearity or robustness,
or increase for numerical noise. Do not change features, examples, seed, question, threshold or
estimators. If measurement is infeasible, recommend stopping. Never infer final success from a pilot.
Use concise Chinese."""
ANALYZE = """Return {"finding":string,"limitations":string,"next_step":string} in Chinese.
Interpret only the supplied frozen measurements. Report the MAEs, relative reduction,
stratified paired interval and stability in context. Respect the measured verdict and its
direction. Discuss uncertainty, confounding, model and prompt dependence, and a useful follow-up.
Do not claim causality from error reduction or tuning on final outcomes. Do not invent data."""

_FILES = ("config.json", "tokenizer.json", "model.safetensors", "sae_weights.safetensors", "cfg.json")


def weight_directory():
    return Path(os.environ.get("XUNZHENG_SAE_DIR") or Path.home() / "Xunzheng/weights/gpt2-sae")


def available():
    from importlib.util import find_spec
    return (all((weight_directory() / name).is_file() for name in _FILES)
            and all(find_spec(name) for name in ("torch", "numpy", "safetensors", "tokenizers", "transformers")))


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


class ProtocolError(ValueError):
    """The model supplied an unusable protocol or estimator."""


def fields(obj, *names):
    if not isinstance(obj, dict) or any(not isinstance(obj.get(k), str) or not obj[k].strip()
                                        or len(obj[k]) > 3000 for k in names):
        raise ProtocolError("Expected nonempty bounded fields")
    return {k: obj[k].strip() for k in names}


def number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ProtocolError("Outside the approved bounds")
    return value


def design(answer):
    plan = fields(answer, "hypothesis", "method", "controls", "limits")
    if answer.get("applicable") is not True:
        raise ProtocolError("Question outside the registered protocol")
    n = answer.get("n_per_group")
    if type(n) is not int or not 16 <= n <= 32:
        raise ProtocolError("Invalid group size")
    config = dict(seed=42, n_per_group=n, epsilon=number(answer.get("epsilon"), 0.04, 0.25), bootstrap=2000)
    if "analysis_mode" in answer:
        if answer["analysis_mode"] not in ("full", "joint"):
            raise ProtocolError("Unsupported analysis")
        config["analysis_mode"] = answer["analysis_mode"]
    return plan, config


# No Python code object is created. The entire executable language is scalar arithmetic.
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def _expression(node, env):
    if isinstance(node, ast.Name) and node.id in env:
        return env[node.id]
    if isinstance(node, ast.Constant):
        return float(number(node.value, -100, 100))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        return _expression(node.operand, env) * (-1 if isinstance(node.op, ast.USub) else 1)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        result = _OPS[type(node.op)](_expression(node.left, env), _expression(node.right, env))
        if math.isfinite(result):
            return result
    raise ProtocolError("Only finite arithmetic on the declared arguments is supported")


class Estimator:
    """Interpret the two functions, checking the contract before any model inference."""

    def __init__(self, source):
        try:
            if not isinstance(source, str) or len(source) > 1600:
                raise ProtocolError("Invalid program size")
            module = ast.parse(source)
            if sum(1 for _ in ast.walk(module)) > 100 or len(module.body) != 2:
                raise ProtocolError("Expected two small functions")
            self.slopes = self._body(module.body[0], "slopes", ["xy", "xx", "wxy", "wxx"])
            self.derivative = self._body(module.body[1], "effect", ["plus", "minus", "step"])
            if not isinstance(self.slopes, ast.Tuple) or len(self.slopes.elts) != 2:
                raise ProtocolError("Expected two slopes")
            for x, y, w, z in ((-9, 4, 1, 2), (6, 3, -12, 4), (0, 5, 0, 3)):
                a, b = self(x, y, w, z)
                if not (math.isclose(a, x / y) and math.isclose(b, w / z)
                        and math.isclose(self.effect(x, w, z), (x - w) / (2 * z))):
                    raise ProtocolError("Estimator failed its reference checks")
        except (SyntaxError, ArithmeticError, RecursionError, TypeError) as exc:
            raise ProtocolError("Invalid estimator") from exc

    @staticmethod
    def _body(fn, name, expected):
        if not isinstance(fn, ast.FunctionDef):
            raise ProtocolError("Expected function definitions")
        args = fn.args
        if (fn.name != name or fn.decorator_list or fn.returns or getattr(fn, "type_params", None)
                or args.vararg or args.kwarg or args.kwonlyargs or args.posonlyargs or args.defaults
                or [a.arg for a in args.args] != expected or any(a.annotation for a in args.args)
                or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return)):
            raise ProtocolError("Unexpected function signature or statement")
        return fn.body[0].value

    def __call__(self, xy, xx, wxy, wxx):
        env = dict(xy=float(xy), xx=float(xx), wxy=float(wxy), wxx=float(wxx))
        return tuple(_expression(node, env) for node in self.slopes.elts)

    def effect(self, plus, minus, step):
        return _expression(self.derivative, dict(plus=float(plus), minus=float(minus), step=float(step)))
