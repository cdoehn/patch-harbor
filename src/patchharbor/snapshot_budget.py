"""Bound reconstructed allocations independently of compressed archive sizes."""
from __future__ import annotations


from dataclasses import dataclass
from patchharbor.bundle_limits import exceeds_bundle_limit
from patchharbor.resource_policy import DEFAULT_RESOURCE_POLICY, ResourcePolicy
from patchharbor.snapshot_types import ReferenceSnapshotError, SnapshotErrorCode


@dataclass(slots=True)
class SnapshotBudget:
    policy: ResourcePolicy = DEFAULT_RESOURCE_POLICY
    allocated: int = 0

    def require_file_size(self, size: int) -> None:
        if size < 0 or exceeds_bundle_limit(size, self.policy.max_content_bytes):
            raise ReferenceSnapshotError(SnapshotErrorCode.RESOURCE_LIMIT,
                                      f'reconstructed content size {size} exceeds {self.policy.max_content_bytes}')

    def require_allocation(self, size: int) -> None:
        self.require_file_size(size)
        if exceeds_bundle_limit(self.allocated + size, self.policy.max_zip_total_bytes):
            raise ReferenceSnapshotError(SnapshotErrorCode.RESOURCE_LIMIT,
                                      f'reconstruction allocation exceeds {self.policy.max_zip_total_bytes}')

    def reserve_bytes(self, size: int) -> None:
        self.require_allocation(size)
        self.allocated += size
