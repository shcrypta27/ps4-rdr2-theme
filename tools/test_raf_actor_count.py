#!/usr/bin/env python3
"""Regression test for RAF actor declaration counting."""

import unittest
import xml.etree.ElementTree as ET

from raf_validation import count_declared_actors


class RafActorCountTests(unittest.TestCase):
    def test_sequence_actor_references_are_not_declarations(self):
        scene = ET.Element("scene")
        for index in range(48):
            ET.SubElement(scene, "actor", id=f"declared-{index}")
        sequence = ET.SubElement(scene, "sequence")
        for index in range(94):
            ET.SubElement(sequence, "actor", id=f"reference-{index}")

        self.assertEqual(len(scene.findall(".//actor")), 142)
        self.assertEqual(count_declared_actors(scene), 48)

    def test_over_limit_declarations_are_counted(self):
        scene = ET.Element("scene")
        for index in range(49):
            ET.SubElement(scene, "actor", id=f"declared-{index}")
        self.assertEqual(count_declared_actors(scene), 49)


if __name__ == "__main__":
    unittest.main(verbosity=2)
