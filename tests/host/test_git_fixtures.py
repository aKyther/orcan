"""Git fixtures give every consumer a private repository and checkout."""

import subprocess

import pytest

pytestmark = pytest.mark.integration


def git(repo, *args, check=True):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=check,
    )


@pytest.mark.parametrize(
    "factory_name, template_name, committed",
    [
        ("git_repo_factory", "git_template", False),
        ("committed_git_repo_factory", "committed_git_template", True),
    ],
    ids=["empty", "committed"],
)
def test_mutating_one_checkout_leaves_sibling_and_template_unchanged(
    tmp_path, request, factory_name, template_name, committed
):
    create = request.getfixturevalue(factory_name)
    template = request.getfixturevalue(template_name)
    first, second = [create(tmp_path / name) for name in ("first", "second")]

    git(first, "config", "--local", "orcan-test.fixture", "private")
    (first / "private.txt").write_text("only first")
    if committed:
        git(first, "branch", "private")

    assert git(first, "config", "--local", "--get", "orcan-test.fixture").stdout.strip() == "private"
    for other in (second, template):
        assert git(other, "config", "--local", "--get", "orcan-test.fixture", check=False).returncode == 1
        assert not (other / "private.txt").exists()
        if committed:
            assert git(other, "branch", "--list", "private").stdout == ""
