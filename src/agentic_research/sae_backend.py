"""Pinned, local GPT-2 small / residual SAE measurements for the first-letter study.

Only the explicit downloader needs network access. Model loading never invokes a
Hub client, deserializes Python objects, or executes code from an artifact.
"""

import argparse
from collections import defaultdict
import hashlib
from importlib.metadata import version
import math
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

_MODEL = "openai-community/gpt2"
_MODEL_REV = "607a30d783dfa663caf39e06633721c8d4cfcd7e"
_SAE = "jbloom/GPT2-Small-SAEs-Reformatted"
_SAE_REV = "57d08a4fd333fbf18caf3fbea63ceeb88e2f50d9"
_LAYER = 7
_HOOK = f"blocks.{_LAYER}.hook_resid_pre"
_LM_URL = f"https://huggingface.co/{_MODEL}/resolve/{_MODEL_REV}"
_SAE_URL = f"https://huggingface.co/{_SAE}/resolve/{_SAE_REV}/{_HOOK}"
_FILES = {
    "config.json": (_LM_URL, 665, "0daed7749b4f02b8f76240d5444551d7b08712dab4d0adb8239c56ba823bb7b4"),
    "tokenizer.json": (
        _LM_URL, 1355256, "8414cab924d8b9b33013f0d221c5862f365ee9be39c5c2bfae8a5a9e970478a6",
    ),
    "model.safetensors": (
        _LM_URL, 548105171, "248dfc3911869ec493c76e65bf2fcf7f615828b0254c12b473182f0f81d3a707",
    ),
    "cfg.json": (_SAE_URL, 1274, "93d39f5eefeb5c254bf45c871fddc9527619d3626eeb0bd015e5f7330945f88e"),
    "sae_weights.safetensors": (
        _SAE_URL, 151096640, "47bfb75008fdd7ebf068044c0c3a212606aaa3f5dc05f1d1a7cffe502002c0b6",
    ),
}


def _verify(path):
    _, size, digest = _FILES[path.name]
    if not path.is_file() or path.is_symlink() or path.stat().st_size != size:
        raise ValueError(f"Missing or invalid experiment artifact: {path.name}")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"Experiment artifact hash mismatch: {path.name}")


def verify_weights(directory):
    """Offline verification also works in the base installation without torch."""
    for name in _FILES:
        _verify(Path(directory) / name)


class _PublicRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        host = dest.hostname or ""
        if (dest.scheme != "https" or dest.username is not None or dest.port not in (443, None)
                or not (host in {"huggingface.co", "cas-bridge.xethub.hf.co"} or host.endswith(".cdn.hf.co"))):
            raise ValueError("Unexpected redirect downloading experiment weights")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_weights(directory):
    """Fetch only missing artifacts, verifying bytes before moving them into place."""
    directory = Path(directory)
    directory.mkdir(exist_ok=True, parents=True)
    opener = build_opener(_PublicRedirect())
    for name, (base, size, _) in _FILES.items():
        dest = directory / name
        if dest.exists():
            _verify(dest)
            continue
        with TemporaryDirectory(dir=directory) as tmp:
            path = Path(tmp) / name
            with opener.open(f"{base}/{name}", timeout=60) as response, path.open("xb") as file:
                while chunk := response.read(1024 * 1024):
                    if file.tell() + len(chunk) > size:
                        raise ValueError(f"Oversized experiment artifact: {name}")
                    file.write(chunk)
            _verify(path)
            path.replace(dest)


# Single leading-space tokens. Query words are disjoint from the demonstrations
# and the separate words used to calibrate the two prompt templates.
_WORDS = {
    "A": """
        about also after again against around another allow always away able already appear
        actually available author along according among access asked across anything above
        amount almost added address accept anyone affect average areas addition allowed approach
        additional arrest assist avoid announced attacks alone appears allows although aware
        associated arch actions actual adult ahead active absolute appeared apparent apply agree
        alleged adding adjust activities achieve assault assess animals attract asking aspect
        agreed amazing annual allowing arms arrested attend arrived afford accused appoint
        announce apart accounts absolutely alcohol applied affected apparently agencies advance
        adapt attorney ancient advanced aircraft accepted approved attempts adults acts agents
        audio anywhere adds articles apps alive assets assert assistance admitted amounts
        abandon armed anyway authors assume architect arguments array accurate argued acting
        attached aside argue attacked
    """.split(),
    "B": """
        been back because being before between both best better build become based believe
        behind below begin bring began became base billion broad built brought beyond books
        benefits biggest basic blog bottom burn basis becomes beat background brief brand born
        believed beautiful batter becoming bomb bound broken belong businesses bigger boost
        believes bought bodies bright bringing beer begins basically bare broke boot banks
        browser bull boys battery blow brings buildings blocks broadcast buying breaking bonus
        bench bunch blind bath breath blame busy behalf barely beauty borrow bills barrel
        beliefs brew behaviour blank bars butter begun bowl brothers breaks burning basketball
        backed beings bytes birds battles blocked buck bits brilliant burden boxes bureau
        biological bias bold birthday belt bind beneath ballot burst beating badly bugs balls
        bother brands boards bacteria
    """.split(),
}
_DEMOS = "apple banana atom ball angel boss ant book answer black art boy aunt box".split()


def _examples(seed, encode):
    rng = random.Random(seed)
    rows = []
    for label, pool in _WORDS.items():
        words = rng.sample(pool, len(pool))
        for length, n, targets in (("short", 4, words[:64]), ("long", 14, words[64:])):
            prefix = "Choose A or B.\n" + "".join(
                f" {w} starts with {w[0].upper()}\n" for w in _DEMOS[:n]
            )
            for word in targets:
                prompt = f"{prefix} {word} starts with"
                rows.append(dict(id=word, word=word, label=label, group=f"{label}-{length}",
                                 prompt=prompt, token_count=len(encode(prompt))))
    return rows


class _Backend:
    def __init__(self, directory):
        import torch
        from safetensors.torch import load_file
        from tokenizers import Tokenizer
        from transformers import GPT2Config, GPT2Model

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        config = GPT2Config.from_json_file(str(directory / "config.json"))
        self.model = GPT2Model(config).float()
        weights = load_file(str(directory / "model.safetensors"))
        # The original checkpoint also serialized GPT-2's fixed causal masks.
        for i in range(config.n_layer):
            weights.pop(f"h.{i}.attn.bias", None)
        self.model.load_state_dict(weights, strict=True)
        self.model.to(device).eval()
        self.sae = load_file(str(directory / "sae_weights.safetensors"), device=device)
        (a,), (b,) = (self.tokenizer.encode(letter).ids for letter in (" A", " B"))
        self.answer_ids = [a, b]
        self.metadata = {
            "model": _MODEL, "model_revision": _MODEL_REV, "sae": _SAE, "sae_revision": _SAE_REV,
            "sha256": {name: digest for name, (_, _, digest) in _FILES.items()},
            "hook": _HOOK, "position": -1, "d_sae": self.sae["W_dec"].shape[0],
            "encoding": "ReLU((centered_residual - b_dec) @ W_enc + b_enc)",
            "intervention": "residual + delta * W_dec[feature]",
            "score": "logit(' A') - logit(' B')", "answer_ids": self.answer_ids,
            "bos": config.bos_token_id, "device": device, "dtype": "float32",
            "versions": {p: version(p) for p in ("torch", "transformers", "safetensors", "tokenizers", "numpy")},
        }
        self.last_diagnostics = {}

    def _encode(self, prompt):
        return [self.model.config.bos_token_id] + self.tokenizer.encode(prompt).ids

    def examples(self, seed):
        return _examples(seed, self._encode)

    def _forward(self, ids, feature, delta):
        """Read or add to the final token before block 7, preserving the SAE residual error."""
        captured = []

        def hook(module, inputs):
            hidden = inputs[0]
            captured.append(hidden[:, -1].clone() if feature is None else None)
            if feature is None:
                return None
            edited = hidden.clone()
            edited[:, -1] += delta * self.sae["W_dec"][feature]
            return (edited, *inputs[1:])

        handle = self.model.h[_LAYER].register_forward_pre_hook(hook)
        try:
            output = self.model(input_ids=ids, use_cache=False)
        finally:
            handle.remove()
        if len(captured) != 1:
            raise RuntimeError("Expected exactly one GPT-2 residual hook invocation")
        # This checkpoint ties the unembedding to the token embeddings.
        logits = output.last_hidden_state[:, -1] @ self.model.wte.weight.T
        return logits, captured[0]

    def measure(self, rows, feature=None, delta=0.0):
        """Return per-prompt signed margins and (only on baseline) natural activations."""
        import numpy as np
        import torch

        if not rows or not math.isfinite(delta) or (feature is None and delta != 0):
            raise ValueError("Invalid batch or intervention")
        width = self.metadata["d_sae"]
        if feature is not None and (type(feature) is not int or not 0 <= feature < width):
            raise ValueError("Invalid SAE feature")
        tokens = [self._encode(row["prompt"]) for row in rows]
        groups = defaultdict(list)
        for i, ids in enumerate(tokens):
            groups[len(ids)].append(i)
        scores = np.empty(len(rows), dtype=np.float32)
        acts = np.empty((len(rows), width), dtype=np.float32) if feature is None else None
        mass = error = energy = 0.0
        with torch.inference_mode():
            for indices in groups.values():
                for start in range(0, len(indices), 32):
                    batch = indices[start:start + 32]
                    ids = torch.tensor([tokens[i] for i in batch], device=self.model.device)
                    logits, h = self._forward(ids, feature, delta)
                    a, b = self.answer_ids
                    scores[batch] = (logits[:, a] - logits[:, b]).cpu().numpy()
                    if acts is None:
                        continue
                    mass += logits.softmax(-1)[:, self.answer_ids].sum().item()
                    # SAELens gpt2-small-res-jb uses TransformerLens centered writes.
                    # GPT-2 is pre-LN, so centering the accumulated residual here
                    # removes the same per-token constant. No variance scaling.
                    h = h - h.mean(dim=-1, keepdim=True)
                    sae = self.sae
                    x = torch.relu((h - sae["b_dec"]) @ sae["W_enc"] + sae["b_enc"])
                    acts[batch] = x.cpu().numpy()
                    error += (x @ sae["W_dec"] + sae["b_dec"] - h).square().sum().item()
                    energy += h.square().sum().item()
        if acts is not None:
            signs = np.array([1 if row["label"] == "A" else -1 for row in rows])
            self.last_diagnostics = {
                "accuracy": float(np.mean(scores * signs > 0)), "mean_answer_mass": mass / len(rows),
                "mean_l0": float((acts > 0).sum(axis=1).mean()),
                "relative_reconstruction_error": math.sqrt(error / energy),
            }
        return scores, acts


def open_backend(path):
    """Verify all pinned files before loading. No automatic downloads."""
    verify_weights(path)
    return _Backend(Path(path))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download or verify pinned first-letter study weights")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--verify-only", action="store_true", help="Verify offline, fail on missing files")
    args = parser.parse_args()
    if args.verify_only:
        verify_weights(args.directory)
    else:
        download_weights(args.directory)
    print("Verified GPT-2 and SAE experiment weights.")
