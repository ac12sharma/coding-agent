import pytest

pytest.importorskip("numpy")

from codeagent.eval.patchutils import files_in_patch
from codeagent.eval.retrieval_eval import format_table, recall_curve
from codeagent.retrieval.chunker import Chunk
from codeagent.retrieval.dense import MockEmbedder
from codeagent.retrieval.index import RepoIndex


def test_files_in_patch_diff_git():
    patch = (
        "diff --git a/src/x.py b/src/x.py\n--- a/src/x.py\n+++ b/src/x.py\n@@ -1 +1 @@\n-a\n+b\n"
        "diff --git a/src/y.py b/src/y.py\n--- a/src/y.py\n+++ b/src/y.py\n"
    )
    assert files_in_patch(patch) == ["src/x.py", "src/y.py"]


def test_files_in_patch_plus_fallback():
    assert files_in_patch("--- a/z.py\n+++ b/z.py\n") == ["z.py"]


def _demo_index():
    chunks = [
        Chunk(
            "sessions.py",
            1,
            2,
            "function",
            "resolve_redirects",
            "def resolve_redirects(self):\n    keep session headers across a redirect",
        ),
        Chunk("models.py", 1, 2, "function", "json", "def json(self):\n    parse response body"),
        Chunk(
            "adapters.py", 1, 2, "function", "send", "def send(self):\n    connection pool timeout"
        ),
    ]
    return RepoIndex.build(root=None, embedder=MockEmbedder(dim=64), chunks=chunks)


@pytest.mark.parametrize("method", ["bm25", "dense", "hybrid"])
def test_recall_curve_finds_gold_file(method):
    idx = _demo_index()
    rc = recall_curve(
        idx, "session headers dropped on redirect", ["sessions.py"], ks=(1, 3), method=method
    )
    assert rc[1] == 1.0  # the relevant file is the top hit for every retriever
    assert rc[3] == 1.0


def test_recall_zero_when_gold_missing_from_topk():
    idx = _demo_index()
    rc = recall_curve(idx, "connection pool timeout", ["sessions.py"], ks=(1,), method="bm25")
    assert rc[1] == 0.0  # top hit is adapters.py, not the gold sessions.py


def test_get_embedder_selects_backend_without_loading_a_model():
    from codeagent.config import Config
    from codeagent.retrieval.dense import get_embedder

    with pytest.raises(ValueError, match="unknown embedder_backend"):
        get_embedder(Config(embedder_backend="nope"))


def test_format_table_marks_best():
    means = {"bm25": {1: 0.5, 5: 0.8}, "hybrid": {1: 0.7, 5: 0.8}}
    table = format_table(means, rows=[{}, {}], ks=(1, 5), methods=["bm25", "hybrid"])
    assert "recall@k over 2 instance" in table
    assert "0.70*" in table  # hybrid best at @1
