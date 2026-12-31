"""Independent hand cases for a product received 120 seconds before the deadline."""

from example_processing import Processing, process

from theatryx.studio.extensions import DeliveryEvidence, DeliveryInputs


def test_hand_cases():
    d = DeliveryEvidence(
        request="test",
        platform="sat",
        receiver="ground",
        collected_mb=60,
        delivered_mb=60,
        acquisition_start="2025-01-01T23:55:00Z",
        acquisition_end="2025-01-01T23:56:00Z",
        completion_utc="2025-01-01T23:59:00Z",
        deadline="2025-01-02T00:01:00Z",
        complete=True,
        reason="",
    )
    for seconds, margin in [(0, 120), (119, 1), (120, 0), (121, -1)]:
        out = process(DeliveryInputs(delivery=d), Processing(processing_s=seconds))
        assert out.margin_s == margin and out.ready == (margin >= 0)
    for changes in [
        dict(complete=False, delivered_mb=30),
        dict(completion_utc=None),
        dict(collected_mb=0),
    ]:
        partial = d.model_copy(update=changes)
        out = process(DeliveryInputs(delivery=partial), Processing())
        assert out.ready_utc is out.margin_s is out.ready is None
