from docket.tools.encoder import Encoder


def test_encoder_refuses_when_weights_are_forced_missing(monkeypatch):
    encoder = Encoder(local_files_only=True)

    def boom(*_args, **_kwargs):
        raise OSError("weights missing")

    monkeypatch.setattr(
        "sentence_transformers.SentenceTransformer",
        boom,
    )
    try:
        encoder.encode("a new research question")
        raise AssertionError("expected encoder refusal")
    except RuntimeError as exc:
        assert "bge-m3" in str(exc)
