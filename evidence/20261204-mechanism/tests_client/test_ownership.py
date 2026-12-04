"""Adversarial ownership fixtures: recycled IDs never authorize group signals."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('ownership',Path(__file__).resolve().parents[1]/'harness/ownership.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class OwnershipTests(unittest.TestCase):
    def test_recycled_parent_does_not_adopt_children(self):
        records={21:{'ppid':1,'pgid':21,'starttime':200},22:{'ppid':21,'pgid':21,'starttime':201}}
        known={21:100}
        self.assertEqual(m.discover_owned(records,known),set())
        self.assertNotIn(22,known)
    def test_verified_parent_discovers_own_descendants(self):
        records={21:{'ppid':1,'pgid':21,'starttime':100},22:{'ppid':21,'pgid':21,'starttime':201},23:{'ppid':22,'pgid':23,'starttime':202}}
        known={21:100}
        self.assertEqual(m.discover_owned(records,known),{21,22,23})
        self.assertEqual(known[23],202)
    def test_stale_group_is_not_signalled(self):
        records={21:{'ppid':1,'pgid':21,'starttime':200}}
        with patch.object(m,'process_snapshot',return_value=records),patch.object(m.os,'getpgrp',return_value=999,create=True),patch.object(m.os,'killpg',create=True) as send:
            m.kill_groups({21},15,{21:100});send.assert_not_called()
    def test_only_live_birth_verified_group_is_signalled(self):
        records={21:{'ppid':1,'pgid':21,'starttime':100},40:{'ppid':1,'pgid':40,'starttime':500}}
        with patch.object(m,'process_snapshot',return_value=records),patch.object(m.os,'getpgrp',return_value=999,create=True),patch.object(m.os,'killpg',create=True) as send:
            m.kill_groups({21,40},15,{21:100});send.assert_called_once_with(21,15)
if __name__=='__main__':unittest.main()
