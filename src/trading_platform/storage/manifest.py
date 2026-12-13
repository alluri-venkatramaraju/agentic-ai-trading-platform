"""Offline release metadata. No credentials, cloud clients or DVC subprocesses."""

import hashlib
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Label = Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,128}$")]


def canonical_hash(value: object) -> str:
    """Hash JSON-compatible metadata deterministically.

    Parameters
    ----------
    value : object
        Input to serialize or hash.

    Returns
    -------
    str
        SHA-256 of the compact JSON with sorted mapping keys.
    """
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def sha256(path: Path) -> str:
    """Hash a local file without reading it all into memory.

    Parameters
    ----------
    path : Path
        Local file to read.

    Returns
    -------
    str
        Hexadecimal digest computed from a binary stream.
    """
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_remote(url: str, *, bucket: str) -> None:
    """Accept only a bare project cache URI. Do not echo rejected values.

    Parameters
    ----------
    url : str
        Candidate DVC remote URI without embedded credentials.
    bucket : str
        Approved bucket name without a scheme or prefix.

    Raises
    ------
    ValueError
        The candidate differs from the approved bucket and DVC prefix.
    """
    if (
        not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket)
        or url != f"s3://{bucket}/dvc-remote"
    ):
        raise ValueError("Invalid or unscoped DVC remote")


class Contract(BaseModel):
    """Validate frozen research metadata.

    Provide immutable Pydantic metadata with strict field names and validation
    errors that omit raw inputs.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Artifact(Contract):
    """Reference a single local or cloud dataset object.

    Pair a relative file key or unsigned S3 URI with a SHA-256 digest. Pin S3
    objects by a version ID or a full digest path component.
    """

    uri: str
    sha256: Digest
    version_id: str | None = None

    @model_validator(mode="after")
    def pinned(self) -> Self:
        """Check that an artifact can be identified without a mutable cloud alias.

        Returns
        -------
        Self
            The checked reference with no credential-bearing URI.
        """
        if not re.fullmatch(r"(?:s3://[a-z0-9.-]+/)?[A-Za-z0-9_./=-]+", self.uri):
            raise ValueError("Expected a relative path or unsigned S3 URI")
        cloud = self.uri.startswith("s3://")
        key = self.uri.split("/", 3)[-1] if cloud else self.uri
        if any(part in {"", ".", ".."} for part in key.split("/")):
            raise ValueError("Invalid object path")
        if self.version_id is not None:
            if (
                not cloud
                or not self.version_id.strip()
                or self.version_id.strip().lower() == "null"
            ):
                raise ValueError("Invalid object version")
        elif cloud and self.sha256 not in key.split("/"):
            raise ValueError("Expected a version ID or content-addressed key")
        return self

    def check_version_source(
        self,
        *,
        bucket_status: str | None,
        observed_version: str | None,
        retention_confirmed: bool,
    ) -> None:
        """Gate version-aware imports on independently supplied S3 evidence.

        Parameters
        ----------
        bucket_status : str | None
            Versioning status from a separately authorized bucket inspection.
        observed_version : str | None
            Version ID reported for the intended source object.
        retention_confirmed : bool
            Whether lifecycle and retention have been independently checked.

        Raises
        ------
        ValueError
            Versioning, identity or retention evidence is insufficient.
        """
        if (
            bucket_status != "Enabled"
            or not self.version_id
            or observed_version != self.version_id
            or not retention_confirmed
        ):
            raise ValueError("Unverified version-aware source")

    def s3_request(self) -> dict[str, str]:
        """Build metadata for a future authorized reader without resolving credentials.

        Returns
        -------
        dict[str, str]
            Bucket and Key plus VersionId when the reference pins a version.
        """
        if not self.uri.startswith("s3://"):
            raise ValueError("Expected an S3 object")
        bucket, key = self.uri[5:].split("/", 1)
        request = {"Bucket": bucket, "Key": key}
        if self.version_id is not None:
            request["VersionId"] = self.version_id
        return request

    def verify(self, path: Path) -> None:
        """Compare recovered bytes with the pinned digest.

        Parameters
        ----------
        path : Path
            Local file to read.

        Raises
        ------
        ValueError
            The recovered file has a different SHA-256 digest.
        """
        if sha256(path) != self.sha256:
            raise ValueError("Dataset integrity mismatch")


class Manifest(Contract):
    """Describe a reproducible market dataset release.

    Bind a research dataset to its inclusive session range, source, feed,
    symbols, quality checks and file identities. Derived features must carry
    parent snapshot IDs.
    """

    dataset_id: Label
    schema_version: Label
    start: date
    end: date
    symbols: tuple[Label, ...] = Field(min_length=1)
    source: Label
    feed: Label
    created_at: datetime
    quality: tuple[tuple[Label, Literal["pass", "fail"]], ...] = Field(min_length=1)
    objects: tuple[Artifact, ...] = Field(min_length=1)
    parents: tuple[Digest, ...] = ()
    feature_version: Label | None = None

    @model_validator(mode="after")
    def coherent(self) -> Self:
        """Check time bounds, field uniqueness and feature lineage.

        Returns
        -------
        Self
            Validated release with a UTC creation time and unique entries.
        """
        if self.start > self.end or self.created_at.utcoffset() != UTC.utcoffset(None):
            raise ValueError("Invalid range or non-UTC timestamp")
        if self.feature_version and not self.parents:
            raise ValueError("Features require parent manifests")
        for keys in (
            self.symbols,
            self.parents,
            tuple(a.uri for a in self.objects),
            tuple(k for k, _ in self.quality),
        ):
            if len(set(keys)) != len(keys):
                raise ValueError("Duplicate manifest entry")
        return self

    @property
    def dataset_checksum(self) -> str:
        """Compare file content independently of location.

        Sorting the file digests preserves duplicate content counts while
        ignoring storage location. Use snapshot_id when provenance matters.

        Returns
        -------
        str
            Location-independent digest of the file digest list.
        """
        return canonical_hash(sorted(a.sha256 for a in self.objects))

    @property
    def snapshot_id(self) -> str:
        """Identify a logical release across repeated builds.

        Sort unordered fields and object references before hashing. Exclude
        creation time so regenerating an otherwise identical receipt preserves
        identity.

        Returns
        -------
        str
            Identifier binding release metadata, lineage and object locations.
        """
        payload = self.model_dump(mode="json", exclude={"created_at", "objects"})
        for field in ("symbols", "parents", "quality"):
            payload[field] = sorted(payload[field])
        payload["objects"] = [
            a.model_dump() for a in sorted(self.objects, key=lambda x: x.uri)
        ]
        return canonical_hash(payload)

    def record(self) -> dict[str, object]:
        """Serialize the release with recomputable digests.

        Returns
        -------
        dict[str, object]
            JSON-compatible fields plus dataset_checksum and manifest_id.
        """
        return {
            **self.model_dump(mode="json"),
            "dataset_checksum": self.dataset_checksum,
            "manifest_id": self.snapshot_id,
        }

    @classmethod
    def from_record(cls, record: dict[str, object], expected_id: str) -> Self:
        """Restore and authenticate the identity of a release receipt.

        Remove both stored digests, validate the remaining fields and
        recompute identities before accepting the release.

        Parameters
        ----------
        record : dict[str, object]
            Deserialized release receipt including both stored digests.
        expected_id : str
            Trusted identifier obtained independently of the receipt body.

        Returns
        -------
        Self
            The reconstructed release bound to the expected identity.

        Raises
        ------
        ValueError
            The supplied or recomputed identity or checksum differs.
        """
        payload = record.copy()
        identity = payload.pop("manifest_id", None)
        checksum = payload.pop("dataset_checksum", None)
        result = cls.model_validate(payload)
        if (
            identity != expected_id
            or result.snapshot_id != expected_id
            or result.dataset_checksum != checksum
        ):
            raise ValueError("Manifest integrity mismatch")
        return result

    def verify_release(self, paths: dict[str, Path]) -> None:
        """Check quality, coverage and file integrity before use.

        Require passing quality checks and exact correspondence between
        recovered files and manifest URIs before comparing bytes.

        Parameters
        ----------
        paths : dict[str, Path]
            Mapping from every manifest URI to its recovered local file.
        """
        if any(status != "pass" for _, status in self.quality) or set(paths) != {
            a.uri for a in self.objects
        }:
            raise ValueError("Unverified release")
        for a in self.objects:
            a.verify(paths[a.uri])
