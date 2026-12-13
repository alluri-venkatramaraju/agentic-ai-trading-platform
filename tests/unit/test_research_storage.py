import configparser
import hashlib
import os
import shutil
import subprocess
import sys
from graphlib import TopologicalSorter
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml
from pydantic import ValidationError

from trading_platform.storage.manifest import (
    Artifact,
    Manifest,
    sha256,
    validate_remote,
)

ROOT = Path(__file__).resolve().parents[2]
BODY = b"synthetic fixture"
DIGEST = hashlib.sha256(BODY).hexdigest()
URI = "s3://example-bucket/bronze/part"


def manifest(*objects: Artifact, **overrides: object) -> Manifest:
    return Manifest.model_validate(
        {
            "dataset_id": "fixture",
            "schema_version": "v1",
            "start": "2025-01-01",
            "end": "2025-01-02",
            "symbols": ["AAA"],
            "source": "fixture",
            "feed": "iex",
            "created_at": "2025-01-02T00:00:00Z",
            "quality": [["schema", "pass"]],
            "objects": objects,
        }
        | overrides
    )


def test_snapshot(tmp_path: Path) -> None:
    local = tmp_path / "part"
    local.write_bytes(BODY)
    a = Artifact(uri="part", sha256=sha256(local))
    b = Artifact(uri="second", sha256=DIGEST)
    original = manifest(a, b)
    repeat = manifest(b, a, created_at="2025-01-03T00:00:00Z")
    assert original.snapshot_id == repeat.snapshot_id
    assert original.record()["manifest_id"] == repeat.snapshot_id
    assert manifest(a, b, feed="sip").snapshot_id != original.snapshot_id
    original.verify_release({"part": local, "second": local})
    with pytest.raises(ValueError, match="Unverified"):
        original.verify_release({"part": local})
    local.write_bytes(b"changed")
    with pytest.raises(ValueError, match="integrity"):
        a.verify(local)


def test_lineage() -> None:
    a = Artifact(uri="part", sha256=DIGEST)
    parent = manifest(a)
    with pytest.raises(ValidationError):
        manifest(a, feature_version="v1")
    derived = manifest(a, feature_version="v1", parents=[parent.snapshot_id])
    assert derived.snapshot_id != parent.snapshot_id
    assert derived.dataset_checksum == parent.dataset_checksum
    assert Manifest.model_validate_json(derived.model_dump_json()) == derived


@pytest.mark.parametrize("version", [None, "null", " ", "NULL"])
def test_unpinned(version: str | None) -> None:
    with pytest.raises(ValidationError):
        Artifact(uri=URI, sha256=DIGEST, version_id=version)


def test_storage_compatibility(tmp_path: Path) -> None:
    client = Mock()
    client.get_object.return_value = {"Body": BODY}
    a = Artifact(uri=URI, sha256=DIGEST, version_id="revision-1")
    path = tmp_path / "download"
    path.write_bytes(client.get_object(**a.s3_request())["Body"])
    client.get_object.assert_called_once_with(
        Bucket="example-bucket", Key="bronze/part", VersionId="revision-1"
    )
    manifest(a).verify_release({URI: path})
    immutable = Artifact(uri=f"{URI}/{DIGEST}/part", sha256=DIGEST)
    assert "VersionId" not in immutable.s3_request()
    assert manifest(immutable).dataset_checksum == manifest(a).dataset_checksum
    with pytest.raises(ValueError, match="Unverified"):
        manifest(a, quality=[["schema", "fail"]]).verify_release({URI: path})


@pytest.mark.parametrize(
    "url",
    [
        "s3://example-bucket/",
        "s3://example-bucket/agentic-ai-trading-platform/dvc/",
        "s3://other-bucket/dvc-remote",
        "s3://example-bucket/dvc-remote?token=synthetic-secret",
        "s3://example-bucket/other/dvc/",
        "s3://user:synthetic-secret@bucket/agentic-ai-trading-platform/dvc/",
        "s3://bucket/agentic-ai-trading-platform/dvc/?token=synthetic-secret",
    ],
)
def test_remote_redaction(url: str) -> None:
    with pytest.raises(ValueError) as error:
        validate_remote(url, bucket="example-bucket")
    assert "synthetic-secret" not in str(error.value)
    with pytest.raises(ValidationError) as invalid:
        Artifact(uri=url + "?synthetic-secret", sha256=DIGEST)
    assert "synthetic-secret" not in str(invalid.value)


def test_isolated_dvc_config(tmp_path: Path) -> None:
    config = configparser.RawConfigParser()
    config.read(ROOT / "config/dvc.config.example")
    section = config["'remote \"trading-storage\"'"]
    assert set(section) == {"url", "region"}
    assert config["core"]["remote"] == "trading-storage"
    assert section["region"] == "us-east-1"
    validate_remote(section["url"], bucket="trading-ai-agent-us-east-1")
    uv = shutil.which("uv")
    assert uv is not None
    env = {
        "HOME": str(tmp_path),
        "XDG_CONFIG_HOME": str(tmp_path),
        "DVC_NO_ANALYTICS": "1",
        "AWS_EC2_METADATA_DISABLED": "true",
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.defpath,
        "UV_OFFLINE": "1",
        "UV_NO_PROJECT": "1",
    }

    def dvc(*args: str) -> str:
        return subprocess.run(
            [uv, "run", "dvc", *args],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout

    dvc("init", "--no-scm")
    (tmp_path / ".dvc/config").write_text(
        (ROOT / "config/dvc.config.example").read_text()
    )
    assert dvc("config", "core.remote").strip() == "trading-storage"
    assert dvc("config", "remote.trading-storage.region").strip() == "us-east-1"
    assert dvc("config", "remote.trading-storage.url").strip() == section["url"]


def test_pipeline_design() -> None:
    plan = yaml.safe_load((ROOT / "config/research_pipeline.example.yaml").read_text())
    assert set(plan) == {
        "snapshot",
        "validate",
        "normalize",
        "indicators",
        "features",
        "split",
        "train",
        "evaluate",
        "backtest",
        "report",
    }
    graph = {name: stage["needs"] for name, stage in plan.items()}
    assert set(TopologicalSorter(graph).static_order()) == set(plan)
    for name, deps in graph.items():
        assert 1 <= plan[name]["phase"] <= 10
        assert all(plan[d]["phase"] <= plan[name]["phase"] for d in deps)
    assert (graph["train"], graph["split"], graph["features"]) == (
        ["split"],
        ["features"],
        ["indicators"],
    )
    assert graph["report"] == ["backtest"]
    assert not (ROOT / "dvc.lock").exists() or (ROOT / "dvc.yaml").is_file()


def test_release_recovery() -> None:
    snapshot = manifest(Artifact(uri=URI, sha256=DIGEST, version_id="first"))
    assert Manifest.from_record(snapshot.record(), snapshot.snapshot_id) == snapshot
    for field in ("dataset_checksum", "manifest_id", "feed"):
        with pytest.raises(ValueError, match="integrity"):
            Manifest.from_record(
                snapshot.record() | {field: "changed"}, snapshot.snapshot_id
            )
    corrected = manifest(Artifact(uri=URI, sha256=DIGEST, version_id="second"))
    assert corrected.snapshot_id != snapshot.snapshot_id
    with pytest.raises(ValueError, match="integrity"):
        Manifest.from_record(corrected.record(), snapshot.snapshot_id)


@pytest.mark.parametrize(
    ("status", "version", "retained"),
    [
        (None, "v1", True),
        ("Suspended", "v1", True),
        ("Enabled", None, True),
        ("Enabled", "v2", True),
        ("Enabled", "v1", False),
    ],
)
def test_version_gate(status: str | None, version: str | None, retained: bool) -> None:
    artifact = Artifact(uri=URI, version_id="v1", sha256=DIGEST)
    with pytest.raises(ValueError, match="Unverified"):
        artifact.check_version_source(
            bucket_status=status, observed_version=version, retention_confirmed=retained
        )
    artifact.check_version_source(
        bucket_status="Enabled", observed_version="v1", retention_confirmed=True
    )
