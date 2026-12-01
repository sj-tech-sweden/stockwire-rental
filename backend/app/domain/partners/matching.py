"""Product matching between this instance and a partner instance.

Exact matches (SKU, barcode) are applied automatically; everything else gets
name-based suggestions that an admin confirms, and any two products can still be
linked by hand in the UI.
"""

import re
from collections import defaultdict
from difflib import SequenceMatcher
from typing import Any

MAX_CANDIDATES = 3
MIN_SUGGESTION_SCORE = 0.45
_PREFILTER_LIMIT = 40
_TOKEN_RE = re.compile(r"[a-z0-9åäö]+")


def normalize_text(value: object) -> str:
    return " ".join(str(value or "").casefold().split())


def tokens(value: object) -> set[str]:
    return {token for token in _TOKEN_RE.findall(normalize_text(value)) if len(token) >= 2}


def normalize_barcode(value: object) -> str:
    return re.sub(r"\D", "", str(value or "")).lstrip("0")


def name_score(local: dict[str, Any], remote: dict[str, Any]) -> float:
    local_name = normalize_text(local.get("name"))
    remote_name = normalize_text(remote.get("name"))
    if not local_name or not remote_name:
        return 0.0
    ratio = SequenceMatcher(None, local_name, remote_name).ratio()
    local_tokens, remote_tokens = tokens(local_name), tokens(remote_name)
    union = local_tokens | remote_tokens
    jaccard = len(local_tokens & remote_tokens) / len(union) if union else 0.0
    score = max(ratio, jaccard)
    local_brand = normalize_text(local.get("brand") or local.get("manufacturer"))
    remote_brand = normalize_text(remote.get("brand") or remote.get("manufacturer"))
    if local_brand and local_brand == remote_brand:
        score += 0.1
    if normalize_text(local.get("category")) and normalize_text(local.get("category")) == normalize_text(remote.get("category")):
        score += 0.05
    return min(score, 1.0)


def compute_mapping_suggestions(
    local_products: list[dict[str, Any]],
    remote_products: list[dict[str, Any]],
    existing_mappings: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Return ``auto`` (exact SKU/barcode matches) and ``suggestions`` (name based)."""
    mapped_local = {int(m["local_product_id"]) for m in existing_mappings}
    mapped_remote = {normalize_text(m["remote_product_sku"]) for m in existing_mappings}

    remote_by_sku: dict[str, list[dict[str, Any]]] = defaultdict(list)
    remote_by_barcode: dict[str, list[dict[str, Any]]] = defaultdict(list)
    token_index: dict[str, list[int]] = defaultdict(list)
    available_remote = [r for r in remote_products if normalize_text(r.get("sku")) not in mapped_remote]
    for index, remote in enumerate(available_remote):
        remote_by_sku[normalize_text(remote.get("sku"))].append(remote)
        barcode = normalize_barcode(remote.get("barcode"))
        if barcode:
            remote_by_barcode[barcode].append(remote)
        for token in tokens(remote.get("name")):
            token_index[token].append(index)

    auto: list[dict[str, Any]] = []
    suggestions: list[dict[str, Any]] = []
    claimed_remote: set[str] = set()

    unmapped = [p for p in local_products if int(p["id"]) not in mapped_local]
    pending: list[dict[str, Any]] = []
    for local in unmapped:
        reasons: list[tuple[str, list[dict[str, Any]]]] = [
            ("sku", remote_by_sku.get(normalize_text(local.get("sku")), [])),
        ]
        barcode = normalize_barcode(local.get("barcode"))
        if barcode:
            reasons.append(("barcode", remote_by_barcode.get(barcode, [])))
        matched = next(((reason, found) for reason, found in reasons if len(found) == 1), None)
        if matched and normalize_text(matched[1][0].get("sku")) not in claimed_remote:
            reason, found = matched
            claimed_remote.add(normalize_text(found[0].get("sku")))
            auto.append(
                {
                    "local_product_id": int(local["id"]),
                    "remote_product_sku": found[0]["sku"],
                    "reason": reason,
                }
            )
        else:
            pending.append(local)

    for local in pending:
        counts: dict[int, int] = defaultdict(int)
        for token in tokens(local.get("name")):
            for index in token_index.get(token, []):
                counts[index] += 1
        shortlisted = sorted(counts, key=lambda i: counts[i], reverse=True)[:_PREFILTER_LIMIT]
        scored = []
        for index in shortlisted:
            remote = available_remote[index]
            if normalize_text(remote.get("sku")) in claimed_remote:
                continue
            score = name_score(local, remote)
            if score >= MIN_SUGGESTION_SCORE:
                scored.append((score, remote))
        scored.sort(key=lambda item: item[0], reverse=True)
        if scored:
            suggestions.append(
                {
                    "local_product_id": int(local["id"]),
                    "candidates": [
                        {
                            "remote_product_sku": remote["sku"],
                            "name": remote.get("name") or "",
                            "category": remote.get("category") or "",
                            "score": round(score, 2),
                        }
                        for score, remote in scored[:MAX_CANDIDATES]
                    ],
                }
            )
    return {"auto": auto, "suggestions": suggestions}
