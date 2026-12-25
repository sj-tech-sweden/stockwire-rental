"""Give the suggested categories a 3D model

Only categories that have none, and not when someone chose one that they follow now: on a category
above, or on the product type.

Revision ID: 0153
Revises: 0152
Create Date: 2027-02-04
"""

import sqlalchemy as sa

from alembic import op

revision = "0153"
down_revision = "0152"
branch_labels = None
depends_on = None

# A copy of MODEL_BY_CATEGORY_PATH in app/domain/inventory/category_models.py as it was here.
MODEL_BY_CATEGORY_PATH = {
    "audio > speakers": "speaker",
    "audio > microphones": "microphone",
    "audio > mixers": "mixer",
    "audio > playback": "rack_unit",
    "audio > wireless": "wireless_receiver",
    "audio > soundcards": "audio_interface",
    "audio > interfaces": "audio_interface",
    "audio > headphones": "headphones",
    "audio > amplifiers": "rack_unit",
    "audio > cables": "cable_coil",
    "lighting > fixtures": "par_light",
    "lighting > led panels": "panel_light",
    "lighting > follow spots": "follow_spot",
    "lighting > strobes": "strobe",
    "lighting > uv lights": "led_bar",
    "lighting > control": "lighting_desk",
    "lighting > dimmers": "rack_unit",
    "lighting > cables": "cable_coil",
    "lighting > power": "power_distro",
    "lighting > gels": "roll",
    "lighting > clamps": "clamp",
    "rigging > truss": "truss",
    "rigging > motors": "chain_hoist",
    "rigging > hardware": "clamp",
    "rigging > chain hoists": "chain_hoist",
    "rigging > safety lines": "cable_coil",
    "rigging > shackles": "shackle",
    "rigging > slings": "cable_coil",
    "video > displays": "screen",
    "video > projectors": "projector",
    "video > cameras": "camera",
    "video > switchers": "video_switcher",
    "video > recorders": "rack_unit",
    "video > cables": "cable_coil",
    "video > converters": "converter",
    "power > distribution": "power_distro",
    "power > cables": "cable_coil",
    "power > ups": "rack_unit",
    "power > generators": "generator",
    "power > adapters": "converter",
    "staging > decks": "stage_deck",
    "staging > legs": "stage_leg",
    "staging > drapes": "drape",
    "staging > backdrops": "drape",
    "staging > flooring": "roll",
    "staging > tables": "table",
    "accessories > cases": "flight_case",
    "accessories > adapters": "converter",
    "accessories > clamps": "clamp",
    "accessories > labels": "tape_roll",
    "consumables > tape": "tape_roll",
    "consumables > batteries": "battery",
    "consumables > cleaning": "fluid_can",
    "consumables > gaffer tape": "tape_roll",
    "effects > smoke machines": "hazer",
    "effects > haze machines": "hazer",
    "effects > confetti": "confetti_cannon",
    "effects > bubble machines": "hazer",
    "effects > fans": "fan",
    "effects > fluids": "fluid_can",
    "effects > smoke fluid": "fluid_can",
    "effects > haze fluid": "fluid_can",
    "lamps": "lamp_bulb",
    "tools": "toolbox",
    "networking > switches": "network_switch",
    "networking > cables": "cable_coil",
    "networking > routers": "network_switch",
    "networking > access points": "access_point",
    "networking > patch panels": "network_switch",
}

categories = sa.table("inventory_categories", sa.column("id"), sa.column("name"), sa.column("parent_id"))
models = sa.table(
    "product_models", sa.column("scope"), sa.column("ref"), sa.column("base_model"), sa.column("fit"), sa.column("turn")
)


def upgrade() -> None:
    db = op.get_bind()
    chosen = {(scope, ref) for scope, ref in db.execute(sa.select(models.c.scope, models.c.ref))}
    # A category goes before the product type, so a new one would take over from a type's model.
    # Cases don't follow what their category is for, so a model for them is not in the way.
    if any(scope == "product_type" and ref != "case" for scope, ref in chosen):
        return
    by_id = {row.id: row for row in db.execute(sa.select(categories))}
    new = []
    for category in by_id.values():
        line = []
        row = category
        while row is not None and row not in line:
            line.append(row)
            row = by_id.get(row.parent_id)
        path = " > ".join(one.name.strip().lower() for one in reversed(line))
        base_model = MODEL_BY_CATEGORY_PATH.get(path)
        if base_model and not any(("category", str(one.id)) in chosen for one in line):
            new.append({"scope": "category", "ref": str(category.id), "base_model": base_model, "fit": "contain", "turn": 0})
    if new:
        op.bulk_insert(models, new)


def downgrade() -> None:
    # The models stay: which of them someone has chosen since can't be told, and 0152 can use them all.
    pass
