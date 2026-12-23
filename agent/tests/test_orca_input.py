import pytest

from orca_agent.orca_input import rewrite_resources


def test_rewrite_keeps_unrelated_pal_block_fields():
    source = "! SP PAL8\n%pal\n nprocs 8\n foo 1\nend\n%maxcore 999\n* xyz 0 1\nH 0 0 0\n*\n"
    with pytest.raises(ValueError):
        rewrite_resources(source, 4, 4096)
    source = source.replace(" PAL8", "")
    rewritten = rewrite_resources(source, 4, 4096)
    assert "nprocs 4" in rewritten
    assert "foo 1" in rewritten
    assert "%maxcore 768" in rewritten
    assert "* xyz 0 1" in rewritten


def test_insert_resources():
    rewritten = rewrite_resources("! SP\n", 2, 4096)
    assert "nprocs 2" in rewritten
    assert "%maxcore 1536" in rewritten
