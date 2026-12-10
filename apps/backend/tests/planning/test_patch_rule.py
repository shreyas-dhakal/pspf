from app.engines.treatment.rules import applicable_options


def _k(state):
    return applicable_options(lifecycle_state=state, exposed="unknown", fixed_versions=["2.32.0"], evidence_flags=set())


def test_patch_offered_when_fix_exists_and_lifecycle_unknown():
    assert "patch" in _k(None) and "patch" in _k("unknown")


def test_patch_withheld_when_verifiably_out_of_support():
    assert "patch" not in _k("eol")


def test_no_patch_without_fixed_version():
    assert "patch" not in applicable_options(lifecycle_state="supported", exposed="unknown",
                                             fixed_versions=[], evidence_flags=set())
