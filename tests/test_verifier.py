from docket.kernel.verifier import Verifier
from docket.models.core import Claim
from docket.tools.retrieval import Passage

DOC_ID = "sc-012e230ed552c956"


def _clean_quote(verifier: Verifier) -> str:
    text = verifier._clean_text(DOC_ID) or ""
    words = text.split()
    return " ".join(words[10:22])


def test_court_quote_locks_to_clean_v1():
    verifier = Verifier()
    quote = _clean_quote(verifier)
    passage = Passage(
        document_id=DOC_ID,
        source_version="rag_plain",
        text=quote,
        source_start=0,
        source_end=len(quote),
        chunk_id="chunk",
        score=1.0,
        profile="plain",
    )
    claim = Claim(
        sentence=quote,
        label=DOC_ID,
        quote=quote,
        span=None,
        verified=False,
    )
    checked = verifier.verify([claim], [passage])[0]
    assert checked.verified
    assert checked.span is not None
    start, end = checked.span
    clean = verifier._clean_text(DOC_ID) or ""
    assert clean[start:end] == quote


def test_unsupported_quote_is_rejected():
    verifier = Verifier()
    passage = Passage(
        document_id=DOC_ID,
        source_version="clean_v1",
        text="ORDER",
        source_start=0,
        source_end=5,
        chunk_id="chunk",
        score=1.0,
        profile="plain",
    )
    claim = Claim(
        sentence="this fabricated quotation does not appear in the judgment text here",
        label=DOC_ID,
        quote="this fabricated quotation does not appear in the judgment text here",
        span=None,
        verified=False,
    )
    checked = verifier.verify([claim], [passage])[0]
    assert not checked.verified


def test_metadata_prefix_is_not_a_court_quote():
    verifier = Verifier()
    quote = "DOCUMENT CONTEXT -> COURT: Punjab and Haryana High Court extra words here"
    claim = Claim(
        sentence=quote,
        label=DOC_ID,
        quote=quote,
        span=None,
        verified=False,
    )
    checked = verifier.verify([claim], [])[0]
    assert not checked.verified
