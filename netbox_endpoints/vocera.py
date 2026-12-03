"""Import of Vocera Administration Console device exports.

The Vocera "Devices" CSV export has no header row and always has these
10 columns, in this order:

    MAC Address, Serial Number, Label, Status, Tracking Date, Owner,
    Notes, Site, Shared Device?, Disable Device?

A header row, if one was added by hand, is detected and skipped.
"""

import csv
import io
import re
from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from .models import Endpoint, EndpointStatusChoices, EndpointType

MAC_RE = re.compile(r"^[0-9A-F]{12}$")

# Vocera device status -> Endpoint status
STATUS_MAP = {
    "active": EndpointStatusChoices.STATUS_ACTIVE,
    "spare": EndpointStatusChoices.STATUS_STAGED,
    "unregistered": EndpointStatusChoices.STATUS_STAGED,
    "lost": EndpointStatusChoices.STATUS_OFFLINE,
    "pending rma": EndpointStatusChoices.STATUS_OFFLINE,
    "sent for repair": EndpointStatusChoices.STATUS_OFFLINE,
    "received for repair": EndpointStatusChoices.STATUS_OFFLINE,
    "rma'ed": EndpointStatusChoices.STATUS_DECOMMISSIONED,
    "retired": EndpointStatusChoices.STATUS_DECOMMISSIONED,
}

# Fields a re-import keeps in sync with Vocera
SYNC_FIELDS = ["serial", "name", "status", "description", "comments"]

BATCH_SIZE = 1000

VOCERA_MAC_PREFIX = "00:09:EF"  # Vocera OUI


def vocera_configured():
    """True if any endpoint type's manufacturer is Vocera."""
    return EndpointType.objects.filter(manufacturer__name__icontains="vocera").exists()


def serial_key(serial):
    """Badge-model fingerprint of a Vocera serial: first letter + length.

    Vocera serials encode the model this way, e.g. K/H/J + 12 chars = B3000n,
    E/F/G + 12 = B3000, S + 14 = V5000.
    """
    serial = (serial or "").strip()
    return (serial[:1].upper(), len(serial)) if serial else None


def learn_serial_types():
    """Map serial_key -> EndpointType from Vocera badges already in NetBox.

    Keys seen with more than one type are dropped as ambiguous.
    """
    seen = {}
    rows = (
        Endpoint.objects.filter(mac_address__istartswith=VOCERA_MAC_PREFIX)
        .exclude(serial="")
        .values_list("serial", "endpoint_type_id")
    )
    for serial, type_id in rows:
        seen.setdefault(serial_key(serial), set()).add(type_id)
    unique = {key: next(iter(ids)) for key, ids in seen.items() if len(ids) == 1}
    types = EndpointType.objects.in_bulk(set(unique.values()))
    return {key: types[type_id] for key, type_id in unique.items()}


def normalize_mac(value):
    """Return XX:XX:XX:XX:XX:XX, or None if value is not a MAC address."""
    mac = re.sub(r"[^0-9A-Fa-f]", "", value or "").upper()
    if not MAC_RE.match(mac):
        return None
    return ":".join(mac[i : i + 2] for i in range(0, 12, 2))


def decode(raw):
    """Decode uploaded bytes (Vocera exports are UTF-8 or Windows-1252)."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


@dataclass
class ImportResult:
    rows: int = 0
    created: list = field(default_factory=list)
    updated: list = field(default_factory=list)
    unchanged: int = 0
    skipped: int = 0
    duplicates: int = 0
    errors: list = field(default_factory=list)
    status_counts: dict = field(default_factory=dict)
    type_counts: dict = field(default_factory=dict)
    fallback_count: int = 0


def parse_rows(text):
    """Yield (line_number, record_dict or error_str) for each data row."""
    for lineno, row in enumerate(csv.reader(io.StringIO(text)), start=1):
        if not row or not any(cell.strip() for cell in row):
            continue
        row = [cell.strip() for cell in row]
        mac = normalize_mac(row[0])
        if mac is None:
            if lineno == 1:
                continue  # header row
            yield lineno, f"invalid MAC address {row[0]!r}"
            continue
        if len(row) < 4:
            yield lineno, f"expected 10 columns, found {len(row)}"
            continue
        row += [""] * (10 - len(row))
        vocera_status = row[3]
        status = STATUS_MAP.get(vocera_status.lower())
        if status is None:
            yield lineno, f"unknown Vocera status {vocera_status!r}"
            continue
        yield lineno, {
            "mac_address": mac,
            "serial": row[1][:50],
            "name": row[2][:100],
            "status": status,
            "vocera_status": vocera_status,
            "description": row[5],
            "comments": row[6],
        }


def run_import(text, endpoint_type, site, skip_decommissioned=False, commit=False):
    """Create new endpoints and update existing ones (matched by MAC).

    New endpoints get their type from the serial number (learned from Vocera
    badges already in NetBox), else endpoint_type, and the given site.
    Existing endpoints keep their type and site and only have SYNC_FIELDS
    updated. Nothing is written unless commit=True.
    """
    result = ImportResult()
    records = {}
    for lineno, rec in parse_rows(text):
        result.rows += 1
        if isinstance(rec, str):
            result.errors.append(f"Line {lineno}: {rec}")
            continue
        if skip_decommissioned and rec["status"] == EndpointStatusChoices.STATUS_DECOMMISSIONED:
            result.skipped += 1
            continue
        if rec["mac_address"] in records:
            result.duplicates += 1
        records[rec["mac_address"]] = rec
        result.status_counts[rec["vocera_status"]] = result.status_counts.get(rec["vocera_status"], 0) + 1

    existing = {
        e.mac_address: e
        for e in Endpoint.objects.filter(mac_address__in=list(records)).only("id", "mac_address", *SYNC_FIELDS)
    }

    serial_types = learn_serial_types()
    now = timezone.now()
    to_create, to_update = [], []
    for mac, rec in records.items():
        values = {f: rec[f] for f in SYNC_FIELDS}
        endpoint = existing.get(mac)
        if endpoint is None:
            etype = serial_types.get(serial_key(rec["serial"]))
            if etype is None:
                etype = endpoint_type
                result.fallback_count += 1
            result.type_counts[etype.model] = result.type_counts.get(etype.model, 0) + 1
            to_create.append(Endpoint(mac_address=mac, endpoint_type=etype, site=site, **values))
        elif any(getattr(endpoint, f) != v for f, v in values.items()):
            for f, v in values.items():
                setattr(endpoint, f, v)
            endpoint.last_updated = now
            to_update.append(endpoint)
        else:
            result.unchanged += 1

    result.created = to_create
    result.updated = to_update

    if commit:
        with transaction.atomic():
            Endpoint.objects.bulk_create(to_create, batch_size=BATCH_SIZE)
            Endpoint.objects.bulk_update(to_update, SYNC_FIELDS + ["last_updated"], batch_size=BATCH_SIZE)

    return result
