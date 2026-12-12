import pytest

from skillctl.domain.errors import InvalidSkillNameError
from skillctl.domain.skill_name import SkillName


@pytest.mark.parametrize(
    "raw",
    ["a", "teach-me", "wp-rest-api", "foo.bar", "foo_bar", "x1", "a" * 64],
)
def test_accepts_valid_names(raw):
    assert SkillName.parse(raw).value == raw


def test_trims_surrounding_whitespace():
    assert SkillName.parse("  teach-me  ").value == "teach-me"


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "-teach",
        "teach-",
        ".hidden",
        "teach me",
        "teach/me",
        "..",
        "UPPER",
        "teach\nme",
        "a" * 65,
    ],
)
def test_rejects_invalid_names(raw):
    with pytest.raises(InvalidSkillNameError):
        SkillName.parse(raw)


def test_names_are_ordered_and_hashable():
    names = {SkillName.parse("b"), SkillName.parse("a")}
    assert [name.value for name in sorted(names)] == ["a", "b"]
    assert str(SkillName.parse("a")) == "a"
