"""The 3D models that the suggested categories start with."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.inventory.models import InventoryCategory, ProductModel

# From the path of a suggested category (DEFAULT_CATEGORY_PREFILL_PATHS) in lower case to a model in
# the npm package @sj-tech-sweden/3d-models. The categories below it follow it. Left out: categories whose things
# look like none of the models, such as pyro, cable ties and connectors.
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


def _path_and_ids_above(db: Session, category: InventoryCategory) -> tuple[str, list[str]]:
    names = [category.name]
    ids: list[str] = []
    parent_id = category.parent_id
    while parent_id is not None and str(parent_id) not in ids:
        parent = db.get(InventoryCategory, parent_id)
        if parent is None:
            break
        names.append(parent.name)
        ids.append(str(parent.id))
        parent_id = parent.parent_id
    return " > ".join(name.strip().lower() for name in reversed(names)), ids


def give_default_model(db: Session, category: InventoryCategory) -> None:
    """Choose the model of a category that was just created from the suggestions.

    Not when a category above it already has one: then it follows that choice.
    """
    path, above = _path_and_ids_above(db, category)
    base_model = MODEL_BY_CATEGORY_PATH.get(path)
    if base_model is None:
        return
    refs = [str(category.id), *above]
    if db.scalar(select(ProductModel.id).where(ProductModel.scope == "category", ProductModel.ref.in_(refs)).limit(1)):
        return
    db.add(ProductModel(scope="category", ref=str(category.id), base_model=base_model))
    db.flush()
