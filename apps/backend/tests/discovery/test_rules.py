import socket
from datetime import date
from types import SimpleNamespace
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from app.collectors.security import extract_repository, public_addresses
from app.collectors.registry import validate_descriptors
from app.engines.legacy_classification.rules import classify
from app.engines.lifecycle.resolve import lifecycle_state, resolve_cycle
from app.engines.normalisation.identity import Observation, canonical_key, compare_versions
from app.engines.vulnerability.matching import osv_match


def test_legacy_requires_both_categories():
    assert classify({"end_of_life": True})[0] == "potential_legacy"
    assert classify({"end_of_life": True, "no_longer_cost_effective": True})[0] == "confirmed_legacy"
    assert classify({"end_of_life": False, "out_of_support_and_extended_support": False,
                     "no_longer_cost_effective": True})[0] == "not_legacy"
    assert classify({})[0] == "insufficient_information"
    state, criteria, missing = classify({"end_of_life": True}, conflicts={"no_longer_cost_effective"})
    assert state == "conflicting_evidence"
    assert criteria["end_of_life"]["value"] == "true"
    assert "no_longer_cost_effective" in missing


def test_identity_preserves_deployments():
    first = Observation(name="Example", asset_type="library", purl="pkg:pypi/Example@1.0", version="1.0")
    repeat = first.model_copy(update={"purl": "pkg:pypi/example@1.0"})
    assert canonical_key(first, "host-a") == canonical_key(repeat, "host-a")
    assert canonical_key(first, "host-a") != canonical_key(first, "host-b")


def test_versions_and_osv():
    assert compare_versions("pypi", "1.0rc1", "1.0") == -1
    assert compare_versions("npm", "1.0.0-beta.2", "1.0.0-beta.11") == -1
    affected = {"package": {"ecosystem": "PyPI", "name": "example"},
                "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}, {"fixed": "2.0"}]}]}
    assert osv_match("pkg:pypi/example@1.0", affected) is True
    assert osv_match("pkg:pypi/example@2.0", affected) is False
    assert osv_match("pkg:pypi/other@1.0", affected) is None


@pytest.mark.parametrize("filename,data", [("../escaped", b"1"), ("huge", b"0" * 1_000_000)])
def test_archive_rejects_traversal_and_bomb(tmp_path, filename, data):
    archive = tmp_path / "input.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        output.writestr(filename, data)
    destination = tmp_path / "checkout"
    destination.mkdir()
    with pytest.raises(ValueError):
        extract_repository(archive, destination)
    assert not list(destination.iterdir())


def test_rejects_mixed_public_and_private_dns(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [
        (socket.AF_INET, 1, 6, "", ("1.1.1.1", 443)),
        (socket.AF_INET, 1, 6, "", ("127.0.0.1", 443)),
    ])
    with pytest.raises(ValueError):
        public_addresses("github.com")


def test_lifecycle_distinguishes_available_and_verified_extended_support():
    today = date(2026, 12, 10)
    release = {"name": "3.10", "eoasFrom": "2025-01-01", "eolFrom": "2028-01-01",
               "eoesFrom": "2028-01-01", "isEoas": True}
    assert resolve_cycle("3.10.12", {"releases": [{"name": "3.1"}, release]}) is release
    assert lifecycle_state(release, [], today)[0] == "end_standard_support"
    record = SimpleNamespace(entitlement="extended", end_date=date(2027, 1, 1), start_date=None, id="support")
    assert lifecycle_state(release, [record], today)[0] == "extended_support"
    disputed = SimpleNamespace(entitlement="none_verified", end_date=None, start_date=None, id="disputed")
    assert lifecycle_state(release, [record, disputed], today)[0] == "conflicting"
    assert lifecycle_state(None, [], today)[0] == "unknown"


def test_registry_disallows_alternative_layer_sources():
    blob = {"digest": f"sha256:{'a' * 64}", "size": 17}
    layer = {**blob, "mediaType": "application/vnd.oci.image.layer.v1.tar+gzip"}
    validate_descriptors({"config": blob, "layers": [layer]})
    with pytest.raises(ValueError):
        validate_descriptors({"config": blob, "layers": [{**layer, "urls": ["https://127.0.0.1"]}]})


def test_scanner_cache_paths_follow_cli_defaults(monkeypatch, tmp_path):
    from app.collectors.tools import scanner_cache_dirs

    monkeypatch.delenv("GRYPE_DB_CACHE_DIR", raising=False)
    monkeypatch.delenv("TRIVY_CACHE_DIR", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert scanner_cache_dirs() == (tmp_path / "grype" / "db", tmp_path / "trivy")
