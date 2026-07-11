from codeagent.retrieval.chunker import chunk_python, chunk_repo

SRC = '''\
import os


CONST = 1


def foo(x):
    return x + 1


class Bar:
    """doc"""
    attr = 2

    def method(self, y):
        return y * 2
'''


def test_chunk_python_functions_classes_methods():
    chunks = chunk_python("m.py", SRC)
    kinds = {(c.kind, c.name) for c in chunks}
    assert ("function", "foo") in kinds
    assert ("class", "Bar") in kinds
    assert ("function", "method") in kinds  # methods are chunked too
    assert ("module", "<module>") in kinds
    foo = next(c for c in chunks if c.name == "foo")
    assert "return x + 1" in foo.text and foo.start_line <= foo.end_line
    header = next(c for c in chunks if c.kind == "module")
    assert "import os" in header.text


def test_chunk_python_syntax_error_falls_back_to_blocks():
    chunks = chunk_python("bad.py", "def (:\n  still indexed\n")
    assert chunks and all(c.kind == "block" for c in chunks)
    assert "still indexed" in chunks[0].text


def test_chunk_repo_walks_py_files(tmp_path):
    (tmp_path / "a.py").write_text(SRC)
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "b.py").write_text("def bar():\n    return 2\n")
    (tmp_path / "notpy.txt").write_text("ignore me")
    paths = {c.path for c in chunk_repo(tmp_path)}
    assert "a.py" in paths and "pkg/b.py" in paths
