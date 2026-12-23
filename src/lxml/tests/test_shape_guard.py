"""Tests for local one-way shape subscriptions on completed lxml trees."""
import unittest
from lxml import etree


class TestShapeGuard(unittest.TestCase):
    rules = (None, (b'marker',))

    def test_metadata_filter_and_alias(self):
        root = etree.XML('<root><row><text/><marker n="2"/></row></root>')
        guard = root._watch_structure(self.rules)
        self.assertIs(guard, root._watch_structure(self.rules))
        row = root.xpath('row')[0]
        row[0].text = 'new content'
        row[0].set('n', '42')
        etree.SubElement(row, 'text')
        self.assertTrue(guard.valid)
        row[1].attrib.update({'n': '7'})
        self.assertFalse(guard.valid)
        replacement = root._watch_structure(self.rules)
        self.assertTrue(replacement.valid)
        self.assertFalse(guard.valid)
        row[0].tag = 'marker'
        self.assertFalse(replacement.valid)

    def test_both_ends_of_moves(self):
        a = etree.XML('<root><row><marker/></row></root>')
        b = etree.XML('<root><row/></root>')
        left = a._watch_structure(self.rules)
        right = b._watch_structure(self.rules)
        b[0].append(a[0][0])
        self.assertFalse(left.valid)
        self.assertFalse(right.valid)

    def test_partial_extend_and_slice(self):
        root = etree.XML('<root><row/></root>')
        first = root._watch_structure(self.rules)
        with self.assertRaises(TypeError):
            root.extend([etree.Element('another'), None])
        self.assertFalse(first.valid)
        second = root._watch_structure(self.rules)
        root[:] = list(reversed(root[:]))
        self.assertFalse(second.valid)

    def test_promoted_children(self):
        root = etree.XML('<root><row><wrap><marker/></wrap></row></root>')
        guard = root._watch_structure(self.rules)
        etree.strip_tags(root, 'wrap')
        self.assertFalse(guard.valid)

    def test_rule_validation(self):
        root = etree.XML('<root/>')
        with self.assertRaises(ValueError):
            root._watch_structure((None,) * 5)
        with self.assertRaises(TypeError):
            root._watch_structure((('tag',),))


def test_suite():
    return unittest.defaultTestLoader.loadTestsFromTestCase(TestShapeGuard)
