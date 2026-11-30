"""Tests for structured video device modeling in Product.specs.

Covers lenient parsing/normalization of ``specs.video`` (roles, counts, standards,
multiviews) and the public Stagewire video-specs endpoint.
"""

from app.domain.inventory.video_spec import (
    VIDEO_ROLE_OPTIONS,
    VIDEO_ROLES,
    VideoSpec,
    normalize_video_spec,
    parse_video_spec,
)

SWITCHER_VIDEO = {
    "role": "switcher",
    "system_standards": ["1080p50", "1080p59.94", "2160p50"],
    "per_input_scalers": False,
    "me_count": 2,
    "usk_per_me": 4,
    "dsk_count": 2,
    "media_players": 2,
    "aux_count": 6,
    "multiviews": [
        {
            "id": 1,
            "name": "MultiView 1",
            "windows": 16,
            "supported_layouts": ["1+15", "2x2", "1+7"],
            "configurable_layout": True,
        }
    ],
    "tally_protocol": "blackmagic_sdi_and_ip",
    "sync_driver": "atem_ip",
}


# ---------------------------------------------------------------------------
# Parsing / normalization
# ---------------------------------------------------------------------------


def test_parse_video_spec_absent():
    assert parse_video_spec({"inputs": 8}) is None
    assert parse_video_spec(None) is None
    assert parse_video_spec([{"connectors": []}]) is None
    assert parse_video_spec({"video": "not-a-dict"}) is None
    assert parse_video_spec({"video": []}) is None


def test_parse_video_spec_valid():
    parsed = parse_video_spec({"video": SWITCHER_VIDEO})
    assert isinstance(parsed, VideoSpec)
    assert parsed.role == "switcher"
    assert parsed.system_standards == ["1080p50", "1080p59.94", "2160p50"]
    assert parsed.me_count == 2
    assert parsed.usk_per_me == 4
    assert parsed.dsk_count == 2
    assert parsed.media_players == 2
    assert parsed.aux_count == 6
    assert parsed.tally_protocol == "blackmagic_sdi_and_ip"
    assert parsed.sync_driver == "atem_ip"


def test_parse_video_spec_partial_uses_defaults():
    parsed = parse_video_spec({"video": {"role": "camera"}})
    assert parsed is not None
    assert parsed.role == "camera"
    assert parsed.system_standards == []
    assert parsed.multiviews == []
    assert parsed.per_input_scalers is False
    assert parsed.me_count is None
    assert parsed.tally_protocol is None


def test_parse_video_spec_empty_block_is_valid():
    # An empty video block is still a video block - expose it with defaults
    # rather than discarding the product's declared video capability.
    parsed = parse_video_spec({"video": {}})
    assert isinstance(parsed, VideoSpec)
    assert parsed.role is None
    assert normalize_video_spec({"video": {}}) == {
        "system_standards": [],
        "per_input_scalers": False,
        "multiviews": [],
    }


def test_parse_video_spec_malformed_fields_degrade():
    parsed = parse_video_spec(
        {
            "video": {
                "role": 42,
                "me_count": "many",
                "system_standards": [1, "1080p50", None],
                "tally_protocol": {"bad": "type"},
                "unknown_vendor_field": "ignored",
            }
        }
    )
    assert parsed is not None
    assert parsed.role is None
    assert parsed.me_count is None
    assert parsed.system_standards == ["1080p50"]
    assert parsed.tally_protocol is None


def test_counts_accept_numeric_strings_and_clamp():
    parsed = parse_video_spec(
        {
            "video": {
                "me_count": "3",
                "usk_per_me": -5,
                "dsk_count": 9999,
                "media_players": 2.8,
                "aux_count": 0,
            }
        }
    )
    assert parsed is not None
    assert parsed.me_count == 3
    assert parsed.usk_per_me == 0  # negatives clamp to zero
    assert parsed.dsk_count == 16  # oversized values clamp to the sane maximum
    assert parsed.media_players == 2
    assert parsed.aux_count == 0


def test_bools_accept_common_spellings():
    parsed = parse_video_spec(
        {
            "video": {
                "per_input_scalers": "yes",
                "multiviews": [{"id": 1, "configurable_layout": "false"}],
            }
        }
    )
    assert parsed is not None
    assert parsed.per_input_scalers is True
    assert parsed.multiviews[0].configurable_layout is False


# ---------------------------------------------------------------------------
# Roles
# ---------------------------------------------------------------------------


def test_all_video_roles_are_supported():
    assert VIDEO_ROLES == set(VIDEO_ROLE_OPTIONS)
    assert VIDEO_ROLES == {
        "switcher",
        "recorder",
        "player",
        "encoder",
        "converter",
        "camera",
        "display",
        "other",
    }
    for role in VIDEO_ROLES:
        parsed = parse_video_spec({"video": {"role": role}})
        assert parsed is not None and parsed.role == role


def test_role_is_case_insensitive_and_unknown_roles_degrade():
    assert parse_video_spec({"video": {"role": " Switcher "}}).role == "switcher"
    assert parse_video_spec({"video": {"role": "video-wall"}}).role is None
    assert parse_video_spec({"video": {"role": ""}}).role is None


# ---------------------------------------------------------------------------
# Multiviews
# ---------------------------------------------------------------------------


def test_multiviews_parsed_and_normalized():
    normalized = normalize_video_spec({"video": SWITCHER_VIDEO})
    assert normalized is not None
    assert normalized["multiviews"] == [
        {
            "id": 1,
            "name": "MultiView 1",
            "windows": 16,
            "supported_layouts": ["1+15", "2x2", "1+7"],
            "configurable_layout": True,
        }
    ]


def test_multiviews_skip_junk_entries_and_apply_defaults():
    parsed = parse_video_spec(
        {
            "video": {
                "multiviews": [
                    None,
                    "not-a-multiview",
                    {"id": "2", "windows": 9999, "supported_layouts": "1+15"},
                ]
            }
        }
    )
    assert parsed is not None
    assert len(parsed.multiviews) == 1
    multiview = parsed.multiviews[0]
    assert multiview.id == 2
    assert multiview.windows == 256
    assert multiview.supported_layouts == ["1+15"]
    assert multiview.name is None
    assert multiview.configurable_layout is False


def test_non_list_multiviews_becomes_empty():
    parsed = parse_video_spec({"video": {"multiviews": {"id": 1}}})
    assert parsed is not None
    assert parsed.multiviews == []


# ---------------------------------------------------------------------------
# Normalization
# ---------------------------------------------------------------------------


def test_normalize_video_spec_drops_unset_fields():
    normalized = normalize_video_spec({"video": {"role": "player", "aux_count": 2}})
    assert normalized == {
        "role": "player",
        "system_standards": [],
        "per_input_scalers": False,
        "aux_count": 2,
        "multiviews": [],
    }


def test_normalize_video_spec_absent_is_none():
    assert normalize_video_spec({"inputs": 1}) is None
    assert normalize_video_spec(None) is None


# ---------------------------------------------------------------------------
# Public Stagewire video-specs endpoint
# ---------------------------------------------------------------------------


def test_video_specs_endpoint(client):
    create = client.post(
        "/api/v1/inventory/products",
        json={
            "sku": "BM-ATEM-4K",
            "name": "ATEM 4K Switcher",
            "specs": {"inputs": 8, "outputs": 6, "video": SWITCHER_VIDEO},
        },
    )
    assert create.status_code in (200, 201), create.text
    product_id = create.json()["id"]

    for path in (
        f"/api/v1/public/products/{product_id}/video-specs",
        f"/api/v1/stockwire/products/{product_id}/video-specs",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["role"] == "switcher"
        assert body["video"]["me_count"] == 2
        assert body["me_count"] == 2  # flat fields mirror device-specs
        assert body["multiviews"] == normalize_video_spec({"video": SWITCHER_VIDEO})["multiviews"]


def test_video_specs_endpoint_absent_and_unknown_product(client):
    create = client.post(
        "/api/v1/inventory/products",
        json={"sku": "AUDIO-ONLY", "name": "Audio Console", "specs": {"inputs": 16}},
    )
    assert create.status_code in (200, 201), create.text
    product_id = create.json()["id"]

    resp = client.get(f"/api/v1/public/products/{product_id}/video-specs")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"role": None, "video": {}}

    assert client.get("/api/v1/public/products/999999/video-specs").status_code == 404
