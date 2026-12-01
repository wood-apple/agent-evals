from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from typing import Self


class SandboxError(Exception):
    pass


class Sandbox:
    def __init__(self, root: Path):
        self.root = root.resolve()

    @classmethod
    def create(cls, fixtures: dict[str, str]) -> Self:
        path = Path(tempfile.mkdtemp(prefix="evals-"))
        sandbox = cls(path)
        for path, text in fixtures.items():
            sandbox.write(path, text)
        return sandbox

    def __enter__(self) -> Self:
        return self

    def __exit__(self, exc_type, exc, tb):
        self.cleanup()

    def resolve(self, path: str) -> Path:
        full_path = (self.root / path).resolve()
        if not full_path.is_relative_to(self.root):
            raise SandboxError(f"{path!r} is outside the workspace")
        return full_path

    def read(self, path: str) -> str:
        return self.resolve(path).read_text()

    def write(self, path: str, text: str) -> None:
        target = self.resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def files(self) -> list[str]:
        return sorted(
            p.relative_to(self.root).as_posix()
            for p in self.root.rglob("*")
            if p.is_file()
        )

    def reset(self, fixtures: dict[str, str]) -> None:
        for path in self.root.iterdir():
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
        for path, text in fixtures.items():
            self.write(path, text)

    def cleanup(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def env(self) -> dict[str, str]:
        return {"PATH": os.environ.get("PATH", ""), "HOME": str(self.root)}
