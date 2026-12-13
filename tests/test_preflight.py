import pytest

from lab_preflight import migrations, ROOT, validate_target


def test_migrations():
    files = migrations(ROOT / "supabase")
    assert [f.name for f in files[:2]] == ["20261213000100_lab.sql", "20261213000200_quote_drafts.sql"]


def test_single_ref():
    ref = "a"*20
    validate_target(ref, ref, {ref})


@pytest.mark.parametrize("approved,linked", [
    (set(), "a"*20), ({"a"*20}, "b"*20), ({"a"*20, "b"*20}, "a"*20), ({"a"*20}, "")])
def test_invalid_link(approved, linked):
    with pytest.raises(SystemExit):
        validate_target("a"*20, linked, approved)
