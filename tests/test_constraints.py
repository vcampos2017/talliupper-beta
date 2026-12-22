"""RL-77: installs use the exact package versions tested on the Dell."""

from __future__ import annotations

from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]


def _pins() -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in (ROOT / "constraints.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        name, _, version = line.partition("==")
        assert version, f"not an exact pin: {line}"
        pins[canonicalize_name(name)] = version
    return pins


def _requirements() -> list[Requirement]:
    found = []
    for path in ROOT.glob("requirements*.txt"):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith("-r"):
                found.append(Requirement(line))
    return found


def test_every_requirement_is_pinned_within_its_range() -> None:
    pins = _pins()
    for requirement in _requirements():
        name = canonicalize_name(requirement.name)
        assert name in pins, f"{requirement.name} has no exact version in constraints.txt"
        assert requirement.specifier.contains(pins[name], prereleases=True), (
            f"{requirement.name}=={pins[name]} is outside {requirement.specifier}"
        )


def test_installs_use_the_constraints() -> None:
    bat = (ROOT / "start_receipt_lens.bat").read_text(encoding="utf-8")
    assert "pip install -r requirements.txt -c constraints.txt" in bat
    assert "+ constraints.txt" in bat
    update = (ROOT / "Update-TalliUpper.ps1").read_text(encoding="utf-8")
    assert "'constraints.txt'" in update and "@('-c', $constraints)" in update
    build = (ROOT / "installer" / "build.ps1").read_text(encoding="utf-8")
    assert "Join-Path $RepoRoot 'constraints.txt'" in build
    for workflow in ("tests.yml", "playwright.yml"):
        text = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
        assert "-c constraints.txt" in text, workflow
