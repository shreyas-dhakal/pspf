import re
from datetime import UTC, date, datetime, timedelta

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version
from packageurl import PackageURL
from sqlalchemy import or_, select

from app.core.evidence import record_evidence
from app.engines.lifecycle.client import lifecycle_data
from app.engines.normalisation.store import scoped
from app.models import LifecycleRecord, TechnologyProduct, TechnologyVersion, VendorSupportRecord

ALIASES = {"python3": "python", "node": "nodejs", "postgres": "postgresql", "mssql": "mssqlserver",
           "microsoft-sql-server": "mssqlserver", "red-hat-enterprise-linux": "rhel",
           "windows-server": "windows-server", "mac-os-x": "macos", "dotnet": "dotnet"}


def slug_for(asset, catalog):
    name = re.sub(r"[^a-z0-9]+", "-", asset.name.lower()).strip("-")
    candidates = [name]
    if asset.purl:
        package = PackageURL.from_string(asset.purl)
        if package.type not in {"apk", "deb", "rpm"}:
            candidates.append(re.sub(r"[^a-z0-9]+", "-", package.name.lower()).strip("-"))
    if asset.cpe:
        parts = re.split(r"(?<!\\):", asset.cpe.lower())
        index = 4 if parts[1] == "2.3" else 3
        if len(parts) > index:
            candidates.append(re.sub(r"[^a-z0-9]+", "-", parts[index]).strip("-"))
    targets = {ALIASES.get(candidate, candidate) for candidate in candidates}
    for item in (catalog or []):
        if isinstance(item, str):
            if item in targets:
                return item
            continue
        aliases = [item.get("name"), *(item.get("aliases") or [])]
        label = re.sub(r"[^a-z0-9]+", "-", (item.get("label") or "").lower()).strip("-")
        if targets.intersection(aliases) or label in candidates:
            return item["name"]
    return None


def resolve_cycle(version, data):
    if not version or not data:
        return None
    candidates = []
    prefix = version.strip().removeprefix("v").lower()
    for row in data if isinstance(data, list) else data.get("releases", []):
        cycle = str(row.get("cycle") or row["name"]).lower()
        if prefix == cycle or re.match(rf"^{re.escape(cycle)}[.\-+_]", prefix):
            candidates.append((len(cycle), row))
            continue
        version_range = row.get("versionRange") or (row.get("custom") or {}).get("versionRange")
        if version_range:
            try:
                if Version(prefix) in SpecifierSet(version_range):
                    candidates.append((0, row))
            except (InvalidVersion, InvalidSpecifier):
                continue
    candidates.sort(key=lambda entry: entry[0], reverse=True)
    return candidates[0][1] if candidates and (len(candidates) == 1 or candidates[0][0] > candidates[1][0]) else None


def date_value(value):
    return date.fromisoformat(value) if isinstance(value, str) else None


def lifecycle_state(cycle, entitlements, today):
    cycle = cycle or {}
    standard = date_value(cycle.get("eoasFrom") or cycle.get("support"))
    end = date_value(cycle.get("eolFrom") or cycle.get("eol"))
    extended = date_value(cycle.get("eoesFrom") or cycle.get("extendedSupport"))
    active = [row for row in entitlements if (row.start_date is None or row.start_date <= today)
              and (row.end_date is None or today <= row.end_date)]
    conflicting = {row.entitlement for row in active}
    if "none_verified" in conflicting and len(conflicting) > 1:
        return "conflicting", standard, extended, {"support_record_ids": [str(row.id) for row in active]}
    if "custom" in conflicting or "extended" in conflicting:
        state = "custom" if "custom" in conflicting else "extended_support"
        dates = [row.end_date for row in active if row.end_date and row.entitlement in {"extended", "custom"}]
        return state, standard, max(dates) if dates else extended, None
    if "standard" in conflicting:
        signed = [row.end_date for row in active if row.end_date and row.entitlement == "standard"]
        standard = max(signed) if signed else None
        return ("approaching_eos" if standard and standard <= today + timedelta(days=180) else "supported",
                standard, extended, None)
    if cycle.get("isEol") is True or cycle.get("eol") is True or (end and end <= today):
        return "eol", standard or end, extended, None
    if extended and extended <= today:
        return "end_all_verified_support", standard, extended, None
    if cycle.get("isEoas") is True or cycle.get("support") is True or (standard and standard <= today):
        return "end_standard_support", standard, extended, None
    deadline = standard or end
    if deadline and deadline <= today + timedelta(days=180):
        return "approaching_eos", deadline, extended, None
    if (deadline and deadline > today) or cycle.get("isMaintained") is True or cycle.get("eol") is False:
        return "supported", deadline, extended, None
    return "unknown", standard, extended, None


def resolve_asset(db, org, asset, catalog, product_cache):
    slug = slug_for(asset, catalog)
    if slug and slug not in product_cache:
        product_cache[slug] = lifecycle_data(db, slug)
    data, fetched_at = product_cache.get(slug, (None, None))
    cycle = resolve_cycle(asset.version, data)
    product = None
    if slug and data:
        from sqlalchemy import text
        if db.bind.dialect.name == "postgresql":
            db.execute(text("select pg_advisory_xact_lock(hashtext('discovery-lifecycle-products'))"))
        product = db.scalar(select(TechnologyProduct).where(TechnologyProduct.eol_slug == slug))
        if not product:
            product = TechnologyProduct(eol_slug=slug, name=data.get("label", slug) if isinstance(data, dict) else slug,
                                        category=data.get("category") if isinstance(data, dict) else None,
                                        aliases=data.get("aliases") if isinstance(data, dict) else None)
            db.add(product)
            db.flush()
        asset.product_id = product.id
        if asset.version:
            version = db.scalar(select(TechnologyVersion).where(
                TechnologyVersion.product_id == product.id, TechnologyVersion.version == asset.version))
            if version is None:
                version = TechnologyVersion(product_id=product.id, version=asset.version)
                db.add(version)
                db.flush()
            if cycle:
                version.cycle = str(cycle.get("cycle") or cycle["name"])
                version.released_at = date_value(cycle.get("releaseDate"))
            asset.version_id = version.id
    targets = [VendorSupportRecord.asset_id == asset.id]
    if asset.product_id:
        targets.append(VendorSupportRecord.product_id == asset.product_id)
    support = list(db.scalars(scoped(VendorSupportRecord, org).where(
        or_(*targets), VendorSupportRecord.evidence_id.is_not(None))))
    today = datetime.now(UTC).date()
    state, standard, extended, conflict = lifecycle_state(cycle, support, today)
    latest = (cycle or {}).get("latest")
    if isinstance(latest, dict):
        latest = latest.get("name")
    support_active = [row for row in support if (row.start_date is None or row.start_date <= today)
                      and (row.end_date is None or row.end_date >= today)]
    details = {"state": state, "standard_support_end": standard, "extended_support_end": extended,
               "latest_known_release": latest, "source": "vendor_support" if support_active else "endoflife.date" if cycle else None,
               "source_conflict": conflict, "verified_at": fetched_at or (datetime.now(UTC) if support_active else None)}
    current = db.scalar(scoped(LifecycleRecord, org).where(
        LifecycleRecord.asset_id == asset.id, LifecycleRecord.is_current).with_for_update())
    if current and current.product_id == asset.product_id and all(getattr(current, key) == value for key, value in details.items()):
        return current
    if current:
        current.is_current = False
    record = LifecycleRecord(organisation_id=org, asset_id=asset.id, product_id=asset.product_id, **details)
    db.add(record)
    db.flush()
    if cycle or support_active:
        record_evidence(db, organisation_id=org, source_type="lifecycle",
                        source_identifier=f"lifecycle:{slug or asset.id}:{asset.version or ''}",
                        source_location=f"https://endoflife.date/{slug}" if slug else None,
                        collector="lifecycle", source_version=asset.version,
                        content={"release": cycle, "installed_version": asset.version,
                                                       "entitlements": [{"id": str(row.id), "provider": row.provider,
                                                                         "type": row.entitlement,
                                                                         "evidence_id": str(row.evidence_id)}
                                                                        for row in support_active]},
                        link_to=[("lifecycle_record", record.id, "source")])
    return record
