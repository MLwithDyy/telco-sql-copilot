from telco_copilot.sop_rag import load_sop_chunks, retrieve_sop


def test_loads_all_six_sop_sections():
    chunks = load_sop_chunks()
    assert len(chunks) == 6
    assert chunks[0].sop_id == "SOP-01"


def test_retrieves_relevant_sop_chunk_by_keywords():
    results = retrieve_sop("target jam MTTR gangguan fiber cut segmen enterprise", top_k=2)
    assert len(results) >= 1
    assert results[0].sop_id == "SOP-02"


def test_returns_empty_for_out_of_scope_query():
    results = retrieve_sop("prakiraan cuaca hujan kota banjarmasin hari ini", top_k=2)
    assert results == []
