from codeagent.retrieval.bm25 import BM25, tokenize_code


def test_tokenize_splits_snake_and_camel():
    assert tokenize_code("get_page_content") == ["get", "page", "content"]
    toks = tokenize_code("HTTPError was raised")
    assert "http" in toks and "error" in toks and "raised" in toks
    assert tokenize_code("resolveRedirects") == ["resolve", "redirects"]


def test_bm25_ranks_relevant_doc_first():
    docs = [
        "the session headers are dropped when following a redirect",
        "parsing the json response body",
        "connection pool timeout configuration",
    ]
    bm = BM25([tokenize_code(d) for d in docs])
    top = bm.top_k(tokenize_code("session headers lost on redirect"), k=3)
    assert top[0] == 0


def test_bm25_idf_downweights_common_terms():
    # non-negative IDF variant log(1 + (N-n+0.5)/(n+0.5)): a term in every doc gets LOW idf,
    # a rare term gets HIGH idf, and idf never goes negative.
    docs = [["the", "cat"], ["the", "dog"], ["the", "bird"]]
    bm = BM25(docs)
    assert bm.idf["cat"] > bm.idf["the"]  # rare term discriminates more
    assert bm.idf["the"] >= 0.0


def test_bm25_empty_query_is_zero():
    bm = BM25([tokenize_code("a bb cc"), tokenize_code("dd ee ff")])
    assert bm.scores([]) == [0.0, 0.0]
