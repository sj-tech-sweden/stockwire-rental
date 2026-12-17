"""The Eventory HTTP protocol: one function per call, taking the instance's api_url and headers.

Moved here from the jobs and settings routers without changing what they do. ``set_headers``
builds the auth headers; the others create and update an Eventory booking (job, pack list,
pack list rentals) and mark a pack list scanned out or in. The booking calls raise
HTTPException(502) on failure; the secondary calls and the scans are best-effort.
"""

from __future__ import annotations

import json
import logging
from urllib.error import HTTPError
from urllib.parse import urljoin
from urllib.request import Request

from fastapi import HTTPException

from app.domain.jobs.models import Job

logger = logging.getLogger(__name__)


def _open(req: Request, timeout: int):
    """Open an outbound integration request through the guarded opener (SSRF checks).

    Looked up on the settings router at call time, where the opener lives, so a test or a
    later move of the opener needs no change here.
    """
    from app.domain.settings import router as settings_router

    return settings_router._open_outbound_integration_request(req, timeout=timeout)


def create_job(api_url: str, headers: dict, job: Job, customer_id: str) -> str:
    job_url = urljoin(api_url.rstrip("/") + "/", "jobs")
    body = json.dumps({
        "name": job.job_code,
        "customer_id": customer_id,
        "startDate": job.start_date.isoformat() if job.start_date else None,
        "endDate": job.end_date.isoformat() if job.end_date else None,
        "status": "quotation",
        "note": f"Created from Stockwire job {job.job_code}",
    }).encode("utf-8")
    req = Request(job_url, data=body, headers=headers, method="POST")
    try:
        with _open(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
            job_id = str(data.get("id") or "").strip()
            if not job_id:
                raise HTTPException(status_code=502, detail=f"Eventory API returned no job ID: {data}")
            return job_id
    except HTTPException:
        raise
    except HTTPError as exc:
        error_body = ""
        if exc.fp:
            try:
                error_body = exc.fp.read().decode("utf-8", errors="replace")
            except Exception:
                # Response body may be unreadable — use reason phrase instead
                logger.debug("Eventory best-effort call failed", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"Eventory job creation failed (HTTP {exc.code}): {error_body or str(exc.reason)}"
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to create Eventory job: {exc}") from exc


def create_pack_list(api_url: str, headers: dict, eventory_job_id: str, job_code: str) -> str:
    pl_url = urljoin(api_url.rstrip("/") + "/", "pack-lists")
    body = json.dumps({
        "name": f"Stockwire - {job_code}",
        "job_id": eventory_job_id,
    }).encode("utf-8")
    req = Request(pl_url, data=body, headers=headers, method="POST")
    try:
        with _open(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
            pl_id = str(data.get("id") or "").strip()
            if not pl_id:
                raise HTTPException(status_code=502, detail=f"Eventory API returned no pack list ID: {data}")
            return pl_id
    except HTTPException:
        raise
    except HTTPError as exc:
        error_body = ""
        if exc.fp:
            try:
                error_body = exc.fp.read().decode("utf-8", errors="replace")
            except Exception:
                # Response body may be unreadable
                logger.debug("Eventory best-effort call failed", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"Eventory pack list creation failed (HTTP {exc.code}): {error_body or str(exc.reason)}"
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to create Eventory pack list: {exc}") from exc


def add_pack_list_rental(
    api_url: str, headers: dict, pack_list_id: str, rental_id: str, quantity: int
) -> None:
    plr_url = urljoin(api_url.rstrip("/") + "/", "pack-list-rentals")
    body = json.dumps({
        "packList_id": pack_list_id,
        "rental_id": rental_id,
        "quantity": quantity,
    }).encode("utf-8")
    req = Request(plr_url, data=body, headers=headers, method="POST")
    try:
        with _open(req, timeout=15) as resp:
            status_code = getattr(resp, "status", 200)
            if status_code and status_code >= 400:
                error_body = ""
                try:
                    error_body = resp.read().decode("utf-8", errors="replace")
                except Exception:
                    # Response body may be unreadable
                    logger.debug("Eventory best-effort call failed", exc_info=True)
                raise HTTPException(
                    status_code=502,
                    detail=f"Eventory pack list rental failed (HTTP {status_code}): {error_body}"
                )
    except HTTPException:
        raise
    except HTTPError as exc:
        error_body = ""
        if exc.fp:
            try:
                error_body = exc.fp.read().decode("utf-8", errors="replace")
            except Exception:
                # Response body may be unreadable
                logger.debug("Eventory best-effort call failed", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"Eventory pack list rental failed (HTTP {exc.code}): {error_body or str(exc.reason)}"
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to create Eventory pack list rental: {exc}") from exc


def update_job(api_url: str, headers: dict, eventory_job_id: str, job: Job) -> None:
    job_url = urljoin(api_url.rstrip("/") + "/", f"jobs/{eventory_job_id}")
    body = json.dumps({
        "name": job.job_code,
        "startDate": job.start_date.isoformat() if job.start_date else None,
        "endDate": job.end_date.isoformat() if job.end_date else None,
    }).encode("utf-8")
    req = Request(job_url, data=body, headers=headers, method="PUT")
    try:
        with _open(req, timeout=15):
            pass
    except HTTPException:
        raise
    except HTTPError as exc:
        error_body = ""
        if exc.fp:
            try:
                error_body = exc.fp.read().decode("utf-8", errors="replace")
            except Exception:
                # Response body may be unreadable
                logger.debug("Eventory best-effort call failed", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"Eventory job update failed (HTTP {exc.code}): {error_body or str(exc.reason)}"
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Failed to update Eventory job: {exc}") from exc


def get_or_create_pack_list(api_url: str, headers: dict, eventory_job_id: str, job_code: str) -> str:
    list_url = urljoin(api_url.rstrip("/") + "/", "jobs/list")
    req = Request(list_url, headers=headers, method="GET")
    try:
        with _open(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "[]")
            if isinstance(data, list):
                for item in data:
                    if str(item.get("id") or "") == eventory_job_id:
                        pack_lists = item.get("packLists") or []
                        if pack_lists:
                            return str(pack_lists[0].get("id") or "")
    except Exception:
        # Best-effort: ignore errors from secondary API calls
        logger.debug("Eventory best-effort call failed", exc_info=True)

    return create_pack_list(api_url, headers, eventory_job_id, job_code)


def sync_pack_list_rentals(
    api_url: str, headers: dict, pack_list_id: str, rental_reqs: list, instance_id: str
) -> None:
    list_url = urljoin(api_url.rstrip("/") + "/", f"pack-lists/details/{pack_list_id}")
    req = Request(list_url, headers=headers, method="GET")
    existing_rentals = {}
    try:
        with _open(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
            for item in data.get("rentals") or []:
                rental_id = str(item.get("rental_id") or item.get("id") or "")
                if rental_id:
                    existing_rentals[rental_id] = str(item.get("id") or "")
    except Exception:
        # Best-effort: ignore errors from secondary API calls
        logger.debug("Eventory best-effort call failed", exc_info=True)

    desired_rental_ids = set()
    for req in rental_reqs:
        external_ref = req.product.external_reference or ""
        eventory_rental_id = external_ref.split(":", 1)[1] if ":" in external_ref else ""
        if eventory_rental_id:
            desired_rental_ids.add(eventory_rental_id)

    for rental_id, plr_id in existing_rentals.items():
        if rental_id not in desired_rental_ids:
            delete_pack_list_rental(api_url, headers, plr_id)

    for req in rental_reqs:
        external_ref = req.product.external_reference or ""
        eventory_rental_id = external_ref.split(":", 1)[1] if ":" in external_ref else ""
        if not eventory_rental_id:
            continue
        if eventory_rental_id in existing_rentals:
            plr_id = existing_rentals[eventory_rental_id]
            update_pack_list_rental(api_url, headers, plr_id, req.quantity_required)
        else:
            add_pack_list_rental(
                api_url, headers, pack_list_id, eventory_rental_id, req.quantity_required
            )


def delete_pack_list_rental(api_url: str, headers: dict, plr_id: str) -> None:
    url = urljoin(api_url.rstrip("/") + "/", f"pack-list-rentals/{plr_id}")
    req = Request(url, headers=headers, method="DELETE")
    try:
        with _open(req, timeout=10):
            pass
    except Exception:
        # Best-effort: ignore errors from secondary API calls
        logger.debug("Eventory best-effort call failed", exc_info=True)


def update_pack_list_rental(api_url: str, headers: dict, plr_id: str, quantity: int) -> None:
    url = urljoin(api_url.rstrip("/") + "/", f"pack-list-rentals/{plr_id}")
    body = json.dumps({"quantity": quantity}).encode("utf-8")
    req = Request(url, data=body, headers=headers, method="PUT")
    try:
        with _open(req, timeout=10):
            pass
    except Exception:
        # Best-effort: ignore errors from secondary API calls
        logger.debug("Eventory best-effort call failed", exc_info=True)


def set_headers(headers: dict[str, str], oauth_token: str | None, api_key: str | None) -> None:
    token = str(oauth_token or "").strip()
    key = str(api_key or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    if key:
        headers["X-API-Key"] = key


def scan_out_pack_list(api_url: str, headers: dict[str, str], pack_list_id: str) -> None:
    """Mark an Eventory pack list as scanned out (items dispatched to client)."""
    scan_url = urljoin(api_url.rstrip("/") + "/", f"pack-lists/{pack_list_id}/scan-out")
    req = Request(scan_url, data=b"{}", headers=headers, method="POST")
    try:
        with _open(req, timeout=10):
            pass
    except HTTPError:  # non-2xx response – best-effort, ignore
        logger.debug("Eventory call returned an HTTP error", exc_info=True)
    except Exception:  # network or unexpected error; best-effort
        logger.debug("Eventory call failed", exc_info=True)


def scan_in_pack_list(api_url: str, headers: dict[str, str], pack_list_id: str) -> None:
    """Mark an Eventory pack list as scanned in (items returned from client)."""
    scan_url = urljoin(api_url.rstrip("/") + "/", f"pack-lists/{pack_list_id}/scan-in")
    req = Request(scan_url, data=b"{}", headers=headers, method="POST")
    try:
        with _open(req, timeout=10):
            pass
    except HTTPError:  # non-2xx response – best-effort, ignore
        logger.debug("Eventory call returned an HTTP error", exc_info=True)
    except Exception:  # network or unexpected error; best-effort
        logger.debug("Eventory call failed", exc_info=True)
