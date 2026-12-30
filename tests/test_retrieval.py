from docket.tools.retrieval import Retriever, load_example_query_vector


def test_plain_profile_search_uses_saved_example_vector():
    retriever = Retriever("plain")
    vector = load_example_query_vector(0)
    hits = retriever.search(
        "Whether a disputed no-dues certificate prevents a further payment claim.",
        k=3,
        query_vector=vector,
    )
    assert hits
    assert hits[0].document_id.startswith("sc-")
    assert hits[0].text
    assert "DOCUMENT CONTEXT" not in hits[0].text


def test_metadata_profile_does_not_cite_context_prefix():
    retriever = Retriever("metadata")
    vector = load_example_query_vector(0)
    hits = retriever.search(
        "Whether a disputed no-dues certificate prevents a further payment claim.",
        k=3,
        query_vector=vector,
    )
    assert hits
    assert all(not hit.text.startswith("DOCUMENT CONTEXT") for hit in hits)
