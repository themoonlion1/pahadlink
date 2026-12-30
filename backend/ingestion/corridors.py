"""
Corridors to import, in rollout order. Adding a corridor means adding an entry here:
geometry, distance and districts always come from the source, never from this file.

``via`` forces a routing variant through a named place. ``expect_districts`` is a
cross-check - an import whose geometry misses one of these is rejected, because it means
an endpoint was matched to the wrong place.
"""

DISTRICTS = {          # name -> LGD district code (as tagged in OSM, and used by CAP alerts)
    "Almora": "45", "Bageshwar": "46", "Champawat": "48",
    "Nainital": "51", "Pithoragarh": "53", "Udham Singh Nagar": "56",
}

CORRIDORS = [
    {"key": "almora-dwarahat", "a": "Almora", "b": "Dwarahat",
     "variants": [{"name": "fastest"}, {"name": "via Ranikhet", "via": "Ranikhet"}],
     "expect_districts": ["Almora"]},
    {"key": "haldwani-almora", "a": "Haldwani", "b": "Almora",
     "variants": [{"name": "fastest"}], "expect_districts": ["Nainital", "Almora"]},
    {"key": "almora-bageshwar", "a": "Almora", "b": "Bageshwar",
     "variants": [{"name": "fastest"}], "expect_districts": ["Almora", "Bageshwar"]},
    {"key": "bageshwar-pithoragarh", "a": "Bageshwar", "b": "Pithoragarh",
     "variants": [{"name": "fastest"}], "expect_districts": ["Bageshwar", "Pithoragarh"]},
    {"key": "haldwani-champawat", "a": "Haldwani", "b": "Champawat",
     "variants": [{"name": "fastest"}],
     "expect_districts": ["Nainital", "Udham Singh Nagar", "Champawat"]},
]
