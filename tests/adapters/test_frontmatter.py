from skillctl.adapters.frontmatter import (
    metadata_from_frontmatter,
    parse_allowed_tools,
    parse_frontmatter,
)


def test_parses_common_frontmatter_fields():
    parsed = parse_frontmatter(
        "---\n"
        "name: demo\n"
        "description: A demo skill.\n"
        'license: "MIT"\n'
        "compatibility: Requires git\n"
        "allowed-tools: Bash(git:*) Read\n"
        "metadata:\n"
        "  author: alice\n"
        "  version: 1.2\n"
        "---\n"
        "\n"
        "# Demo\n"
    )

    assert parsed.values["name"] == "demo"
    assert parsed.body == "# Demo\n"
    assert parsed.metadata == {"author": "alice", "version": "1.2"}
    metadata = metadata_from_frontmatter(parsed)
    assert metadata.description == "A demo skill."
    assert metadata.license == "MIT"
    assert metadata.compatibility == "Requires git"
    assert metadata.allowed_tools == ("Bash(git:*)", "Read")
    assert dict(metadata.metadata) == {"author": "alice", "version": "1.2"}


def test_parses_block_scalars_and_lists():
    parsed = parse_frontmatter(
        "---\n"
        "description: >\n"
        "  first line\n"
        "  second line\n"
        "allowed-tools:\n"
        "  - Bash\n"
        "  - Read\n"
        "---\n"
        "Body\n"
    )

    assert parsed.values["description"] == "first line second line"
    assert parsed.values["allowed-tools"] == "Bash, Read"


def test_parses_literal_block_scalar_preserving_newlines():
    parsed = parse_frontmatter("---\ndescription: |\n  one\n  two\n---\nBody\n")

    assert parsed.values["description"] == "one\ntwo"


def test_no_frontmatter_returns_full_text():
    parsed = parse_frontmatter("# Heading\n")

    assert parsed.values == {}
    assert parsed.body == "# Heading\n"


def test_unterminated_frontmatter_is_treated_as_body():
    text = "---\nname: demo\n# Heading\n"
    parsed = parse_frontmatter(text)

    assert parsed.values == {}
    assert parsed.body == text


def test_parse_allowed_tools_variants():
    assert parse_allowed_tools("[Bash, Read, Write]") == (
        "Bash",
        "Read",
        "Write",
    )
    assert parse_allowed_tools("\"Bash\", 'Read'") == ("Bash", "Read")
    assert parse_allowed_tools(None) == ()
    assert parse_allowed_tools("Bash(git:*) WebFetch") == (
        "Bash(git:*)",
        "WebFetch",
    )
