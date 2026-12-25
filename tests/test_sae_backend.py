"""Offline fixtures for first-letter prompts, provenance and signed measurements."""

from collections import Counter
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from urllib.request import Request

import numpy as np
import pytest

from agentic_research import sae_backend as backend


def test_balanced_distinct_queries_and_demonstrations():
    rows = backend._examples(17, str.split)
    assert rows == backend._examples(17, str.split)
    assert rows != backend._examples(18, str.split)
    assert len(set(r["word"].casefold() for r in rows)) == 256
    assert len(set(r["prompt"] for r in rows)) == len(set(r["id"] for r in rows)) == 256
    assert Counter(r["group"] for r in rows) == {
        "A-short": 64, "A-long": 64, "B-short": 64, "B-long": 64,
    }
    for r in rows:
        assert r["word"][0].upper() == r["label"]
        assert r["word"] not in backend._DEMOS
        instruction, *demos, query = r["prompt"].splitlines()
        assert instruction == "Choose A or B."
        assert query == f" {r['word']} starts with"
        n = 4 if r["group"].endswith("short") else 14
        assert Counter(demo[-1] for demo in demos) == {"A": n // 2, "B": n // 2}
        assert all(demo.strip()[0].upper() == demo[-1] for demo in demos)


def test_pinned_download_and_offline_corruption_check(monkeypatch, tmp_path):
    data = b"public fixture"
    url = "https://huggingface.co/example/repo/resolve/revision"
    manifest = {"weights.safetensors": (url, len(data), sha256(data).hexdigest())}
    calls = []

    def fetch(address, timeout):
        calls.append(address)
        return BytesIO(data)

    monkeypatch.setattr(backend, "_FILES", manifest)
    monkeypatch.setattr(backend, "build_opener", lambda handler: SimpleNamespace(open=fetch))
    with pytest.raises(ValueError, match="Missing"):
        backend.verify_weights(tmp_path)
    assert not calls
    backend.download_weights(tmp_path)
    backend.verify_weights(tmp_path)
    backend.download_weights(tmp_path)
    dest = tmp_path / "weights.safetensors"
    assert calls == [f"{url}/{dest.name}"]
    assert dest.read_bytes() == data
    dest.write_bytes(data[::-1])
    for operation in (backend.open_backend, backend.download_weights):
        with pytest.raises(ValueError, match="hash mismatch"):
            operation(tmp_path)
    assert dest.read_bytes() == data[::-1]
    assert len(calls) == 1


@pytest.mark.parametrize("data", [b"x", b"bad", b"long"])
def test_download_never_publishes_unverified_artifact(monkeypatch, tmp_path, data):
    manifest = {"config.json": ("https://huggingface.co/test", 3, sha256(b"yes").hexdigest())}
    monkeypatch.setattr(backend, "_FILES", manifest)
    monkeypatch.setattr(backend, "build_opener", lambda _: SimpleNamespace(open=lambda *a, **kw: BytesIO(data)))
    with pytest.raises(ValueError):
        backend.download_weights(tmp_path)
    assert not list(tmp_path.iterdir())


def test_redirect_checks_scheme_and_host():
    handler = backend._PublicRedirect()
    source = Request("https://huggingface.co/repo/file")
    cdn = "https://us.aws.cdn.hf.co/file"
    assert handler.redirect_request(source, None, 302, "", {}, cdn).full_url == cdn
    for bad in ["http://huggingface.co/", "https://huggingface.co.example/", "https://name@huggingface.co/",
                "https://other.hf.co/",
                "https://127.0.0.1/", "https://huggingface.co:9090/"]:
        with pytest.raises(ValueError, match="Unexpected redirect"):
            handler.redirect_request(source, None, 302, "", {}, bad)


def test_signed_edits_group_lengths_restore_order_and_remove_hook_on_error():
    torch = pytest.importorskip("torch")

    class Fixture:
        device = "cpu"
        h = [torch.nn.Identity() for _ in range(8)]
        wte = SimpleNamespace(weight=torch.eye(2))
        fail = False
        skip = False

        def __call__(self, input_ids, use_cache):
            x = torch.stack((input_ids, 4 - input_ids), dim=-1).float()
            y = x if self.skip else self.h[7](x)
            # Editing any position except the last one would change the prefix.
            torch.testing.assert_close(y[:, :-1], x[:, :-1])
            if self.fail:
                raise RuntimeError("interrupted")
            return SimpleNamespace(last_hidden_state=y)

    b = backend._Backend.__new__(backend._Backend)
    b.model = Fixture()
    b.metadata = {"d_sae": 2}
    b.answer_ids = [0, 1]
    b.sae = {"W_enc": torch.eye(2), "W_dec": torch.tensor([[1., -2.], [-1., 1.]]),
             "b_dec": torch.tensor([0.5, 0.]), "b_enc": torch.tensor([0., 0.25])}
    b._encode = lambda prompt: list(map(int, prompt))
    rows = [dict(prompt="13", label="A"), dict(prompt="231", label="B"), dict(prompt="24", label="A")]
    before, acts = b.measure(rows)
    np.testing.assert_array_equal(before, [2, -2, 4])
    np.testing.assert_array_equal(acts, [[0.5, 0], [0, 1.25], [1.5, 0]])
    assert b.last_diagnostics["accuracy"] == 1.0
    assert b.last_diagnostics["mean_answer_mass"] == pytest.approx(1.0)
    assert b.last_diagnostics["mean_l0"] == 1.0
    for delta in (0, -0.125, 0.125):
        scores, unused = b.measure(rows, feature=0, delta=delta)
        assert unused is None
        np.testing.assert_array_equal(scores, before + delta * 3)
    b.model.fail = True
    with pytest.raises(RuntimeError, match="interrupted"):
        b.measure(rows, feature=1, delta=1)
    b.model.fail = False
    np.testing.assert_array_equal(b.measure(rows)[0], before)
    b.model.skip = True
    with pytest.raises(RuntimeError, match="hook invocation"):
        b.measure(rows, feature=1, delta=1)
    for kwargs in ({"delta": 3}, {"feature": -1}, {"feature": 2}, {"feature": 1, "delta": float("nan")}):
        with pytest.raises(ValueError):
            b.measure(rows, **kwargs)
