"""Validation helpers for PS4 RAF scene structures."""

from __future__ import annotations

from xml.etree.ElementTree import Element


def count_declared_actors(scene_root: Element) -> int:
    """Count scene-level actor declarations, not nested sequence references."""
    return len(scene_root.findall("./actor"))
