from app.engines.treatment.rules import applicable_options


def test_patch_requires_relevant_supported_fix():
    assert "patch" not in applicable_options(
        lifecycle_state="eol", exposed="public", fixed_versions=["2.0"], evidence_flags=set()
    )
    assert "patch" in applicable_options(
        lifecycle_state="supported", exposed="internal", fixed_versions=["1.2.3"], evidence_flags=set()
    )


def test_replacement_and_retirement_need_evidence():
    assert applicable_options(
        lifecycle_state="eol", exposed="unknown", fixed_versions=[], evidence_flags=set()
    ) == {"accept"}
    assert "replace" in applicable_options(
        lifecycle_state="eol", exposed="unknown", fixed_versions=[], evidence_flags={"replacement_validated"}
    )
    assert "retire" not in applicable_options(
        lifecycle_state="eol", exposed="unknown", fixed_versions=[], evidence_flags={"retirement_validated"},
        has_dependents=True,
    )

