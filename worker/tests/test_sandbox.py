import pytest

from evals.sandbox import Sandbox, SandboxError


def test_fixtures_are_seeded():
    with Sandbox.create({"names.txt": "bob\n", "data/sales.csv": "a,b\n"}) as box:
        assert box.files() == ["data/sales.csv", "names.txt"]
        assert box.read("data/sales.csv") == "a,b\n"


def test_writes_create_parent_folders():
    with Sandbox.create({}) as box:
        box.write("out/report.txt", "done")
        assert box.read("out/report.txt") == "done"


@pytest.mark.parametrize("path", ["../escape.txt", "a/../../escape.txt", "/etc/passwd"])
def test_paths_outside_the_workspace_are_rejected(path):
    with Sandbox.create({}) as box, pytest.raises(SandboxError):
        box.read(path)


def test_symlinks_cannot_point_outside(tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("hidden answer")

    with Sandbox.create({}) as box:
        (box.root / "link.txt").symlink_to(secret)

        with pytest.raises(SandboxError):
            box.read("link.txt")


def test_cleanup_removes_the_folder():
    with Sandbox.create({"a.txt": "x"}) as box:
        root = box.root

    assert not root.exists()


def test_reset_restores_the_fixtures_and_nothing_else():
    with Sandbox.create({"a.txt": "original"}) as box:
        box.write("a.txt", "changed")
        box.write("notes/memo.md", "remember this")

        box.reset({"a.txt": "original"})

        assert box.files() == ["a.txt"]
        assert box.read("a.txt") == "original"
