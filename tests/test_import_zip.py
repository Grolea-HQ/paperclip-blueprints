"""The import zip written beside a bundle."""

import zipfile
from pathlib import Path

from paperclip_blueprints.renderers.bundle import write_bundle, write_import_zip


def _small_bundle(root: Path) -> Path:
    files = {"COMPANY.md": "# A\n", ".paperclip.yaml": "schema: paperclip/v1\n"}
    return write_bundle({**files, "agents/ceo/AGENTS.md": "# CEO\n"}, root / "acme")


def test_import_zip_holds_the_bundle_without_data_descriptors(tmp_path: Path) -> None:
    archive = write_import_zip(_small_bundle(tmp_path))
    assert archive is not None
    assert archive == tmp_path.resolve() / "acme.zip"
    with zipfile.ZipFile(archive) as zipped:
        infos = zipped.infolist()
    assert {i.filename for i in infos} == {
        "acme/COMPANY.md",
        "acme/.paperclip.yaml",
        "acme/agents/ceo/AGENTS.md",
    }
    # Bit 3 marks a data descriptor, the one thing Paperclip's zip reader refuses here.
    assert not any(i.flag_bits & 0x08 for i in infos)


def test_import_zip_leaves_an_existing_file_unless_forced(tmp_path: Path) -> None:
    bundle = _small_bundle(tmp_path)
    existing = tmp_path / "acme.zip"
    existing.write_bytes(b"mine")
    assert write_import_zip(bundle) is None
    assert existing.read_bytes() == b"mine"
    assert write_import_zip(bundle, force=True) == existing.resolve()
    assert zipfile.is_zipfile(existing)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["acme", "acme.zip"]
