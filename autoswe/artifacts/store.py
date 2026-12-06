import hashlib
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Optional


class ArtifactClassification(str, Enum):
    SOURCE_SNAPSHOT = "source_snapshot"
    TASK_SPEC = "task_spec"
    TASK_TESTS = "task_tests"
    REFERENCE_SOLUTION = "reference_solution"
    VALIDATION_LOG = "validation_log"
    EVALUATION_SUBMISSION = "evaluation_submission"
    EXPORT_BUNDLE = "export_bundle"


@dataclass(frozen=True)
class StoredArtifact:
    sha256: str
    object_key: str
    byte_size: int
    media_type: str
    classification: ArtifactClassification


class ArtifactAccessDeniedError(PermissionError):
    """Raised when a role attempts to read a restricted artifact class."""


class ContentAddressedArtifactStore:
    """Immutable SHA-256 content-addressed artifact store with role ACL enforcement."""

    def __init__(self, root_dir: str | Path):
        self.root_dir = Path(root_dir).resolve()
        self.blobs_dir = self.root_dir / "sha256"
        self.blobs_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def compute_sha256(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    @staticmethod
    def can_access(role: str, classification: ArtifactClassification) -> bool:
        norm = role.lower().strip()
        if norm == "eval_worker":
            return classification != ArtifactClassification.REFERENCE_SOLUTION
        if norm in {"admin", "reviewer", "member"}:
            return True
        return False

    def put_bytes(
        self,
        data: bytes,
        classification: ArtifactClassification,
        media_type: str = "text/plain",
        org_id: str = "default",
        project_id: str = "global",
    ) -> StoredArtifact:
        digest = self.compute_sha256(data)
        shard_dir = self.blobs_dir / digest[:2]
        shard_dir.mkdir(parents=True, exist_ok=True)
        blob_path = shard_dir / digest
        if not blob_path.exists():
            tmp_path = shard_dir / f".tmp_{digest}"
            tmp_path.write_bytes(data)
            tmp_path.replace(blob_path)

        object_key = f"org/{org_id}/project/{project_id}/sha256/{digest}/{classification.value}"
        return StoredArtifact(
            sha256=digest,
            object_key=object_key,
            byte_size=len(data),
            media_type=media_type,
            classification=classification,
        )

    def put_text(
        self,
        text: str,
        classification: ArtifactClassification,
        media_type: str = "text/plain",
        org_id: str = "default",
        project_id: str = "global",
    ) -> StoredArtifact:
        return self.put_bytes(
            text.encode("utf-8"),
            classification=classification,
            media_type=media_type,
            org_id=org_id,
            project_id=project_id,
        )

    def get_bytes(
        self,
        sha256_hex: str,
        classification: ArtifactClassification,
        role: str = "member",
    ) -> bytes:
        if not self.can_access(role, classification):
            raise ArtifactAccessDeniedError(
                f"Role '{role}' is not authorized to read artifact class '{classification.value}'."
            )
        if not sha256_hex or len(sha256_hex) != 64 or any(c not in "0123456789abcdef" for c in sha256_hex):
            raise ValueError(f"Invalid SHA-256 digest: {sha256_hex}")

        blob_path = (self.blobs_dir / sha256_hex[:2] / sha256_hex).resolve()
        if not str(blob_path).startswith(str(self.blobs_dir)):
            raise ValueError("Path traversal detected in artifact lookup.")
        if not blob_path.exists():
            raise FileNotFoundError(f"Artifact blob not found: {sha256_hex}")

        data = blob_path.read_bytes()
        actual = self.compute_sha256(data)
        if actual != sha256_hex:
            raise IOError(f"Artifact integrity check failed for {sha256_hex}: got {actual}")
        return data

    def get_text(
        self,
        sha256_hex: str,
        classification: ArtifactClassification,
        role: str = "member",
    ) -> str:
        return self.get_bytes(sha256_hex, classification=classification, role=role).decode("utf-8", errors="replace")

    def delete_blob_if_unreferenced(self, sha256_hex: str) -> bool:
        if not sha256_hex or len(sha256_hex) != 64:
            return False
        blob_path = (self.blobs_dir / sha256_hex[:2] / sha256_hex).resolve()
        if blob_path.exists():
            blob_path.unlink()
            return True
        return False
