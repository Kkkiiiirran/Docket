from docket.kernel.reporter import Reporter
from docket.models.core import Claim


def test_reporter_drops_unverified_claims():
    reporter = Reporter()
    claims = [
        Claim(
            sentence="kept",
            label="R1",
            quote="ordinary notice period is 14 days",
            span=(0, 10),
            verified=True,
        ),
        Claim(
            sentence="dropped",
            label="R2",
            quote="payment is due in 10 days",
            span=None,
            verified=False,
        ),
    ]
    kept = reporter.keep(claims)
    assert len(kept) == 1
    assert kept[0].label == "R1"
    assert reporter.outcome(claims, required=True) == "success"
    assert reporter.outcome([claims[1]], required=True) == "abstained"
