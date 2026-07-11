from codeagent.retrieval.hybrid import rrf


def test_rrf_rewards_agreement_across_retrievers():
    bm25 = [2, 0, 1]   # doc 2 ranked first
    dense = [2, 1, 0]  # doc 2 ranked first too
    ranked = [i for i, _ in rrf([bm25, dense])]
    assert ranked[0] == 2


def test_rrf_single_ranking_preserves_order():
    assert [i for i, _ in rrf([[5, 3, 1]])] == [5, 3, 1]


def test_rrf_merges_disjoint_and_normalizes_index_type():
    import numpy as np

    fused = dict(rrf([[np.int64(0)], [1]]))  # numpy + python ints must merge cleanly
    assert set(fused) == {0, 1}
    assert all(isinstance(i, int) for i in fused)
