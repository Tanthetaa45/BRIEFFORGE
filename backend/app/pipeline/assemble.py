"""Build six-column BriefRows (requested + implied + from answers), ordered by theme then panel,
and the grouped Do-Not-Change list (exclusion + protected neighbours + barcode quiet zone).

Owner: Shivang. Contract: docs/CONTRACTS.md. Spec: section 6.1, 10 (M7).
"""
from __future__ import annotations

from ..models import ArtworkElement, BriefRow, Conflict, DoNotChange, EmailChange, ImpliedChange, Locator


def assemble(changes: list[EmailChange], locators: list[Locator], implied: list[ImpliedChange],
             conflicts: list[Conflict], answers: dict[str, str], elements: list[ArtworkElement]
             ) -> tuple[list[BriefRow], list[DoNotChange]]:
    raise NotImplementedError
