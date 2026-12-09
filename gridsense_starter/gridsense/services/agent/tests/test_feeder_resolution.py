import pytest


@pytest.mark.parametrize("consumer_ref, area, text, feeder, method", [
    ("M000396", "Palm Grove Colony", "fuse keeps tripping", "F08", "consumer_ref"),
    (None, "Church Street", "Voltage fluctuation", "F11", "area_text"),
    (None, None, "bijli nahi hai Palm Grove Colony mein", "F08", "text_mention"),
    (None, None, "No power. Meter number M000359.", "F08", "meter_in_text"),
    (None, "  temple ROAD. ", "no power", "F01", "area_text"),
    (None, "Temple Road since morning", "no power", "F01", "area_text"),
    (None, None, "Power outage on feeder 8", "F08", "feeder_id"),
    (None, "F01", "Voltage fluctuation", "F01", "feeder_id"),
])
def test_resolves(resolver, consumer_ref, area, text, feeder, method):
    r = resolver.resolve(consumer_ref, area, text)
    assert (r.feeder_id, r.method) == (feeder, method)


@pytest.mark.parametrize("consumer_ref, area, text, method", [
    ("M000396", "Temple Road", "no power", "conflict"),
    (None, None, "No power at Temple Road and Church Street", "ambiguous"),
    (None, None, "power problem", "unmatched"),
    (None, "Unknown Nagar", "no power", "unmatched"),
    (None, "Temple Road", "No power on F08", "conflict"),
])
def test_never_guesses(resolver, consumer_ref, area, text, method):
    r = resolver.resolve(consumer_ref, area, text)
    assert r.feeder_id is None and r.confidence == 0.0 and r.method == method


def test_place_names_are_not_read_as_facilities(resolver):
    assert "hospital" not in resolver.strip_place_names("light went off, Hospital Road. whole colony dark")
