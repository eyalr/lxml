"""Tests for local one-way shape subscriptions on completed lxml trees."""
import gc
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

    def test_root_proxy_release_revokes_only_its_guard(self):
        root = etree.XML('<root><row/></root>')
        row = root[0]
        root_guard = root._watch_structure((None,))
        row_guard = row._watch_structure((None,))
        del root
        self.assertFalse(root_guard.valid)
        self.assertTrue(row_guard.valid)
        root = row.getparent()
        self.assertTrue(root._watch_structure((None,)).valid)

    def test_watched_element_keeps_public_tag_cache_semantics(self):
        for cached in [False, True]:
            node = etree.XML('<unwatched/>')
            if cached:
                self.assertEqual(node.tag, 'unwatched')
            guard = node._watch_structure((None,))
            self.assertEqual(node.tag, 'unwatched')
            node.tag = etree.QName('http://example.com', 'watched')
            self.assertEqual(node.tag, '{http://example.com}watched')
            self.assertTrue(guard.valid)
            previous = node._watch_structure((None, None))
            self.assertFalse(guard.valid)
            self.assertEqual(node.tag, '{http://example.com}watched')
            self.assertTrue(previous.valid)

    def test_externally_held_guard_cannot_keep_cached_tag_or_proxy_alive(self):
        class LinkedTag(str):
            pass

        root = etree.Element('root')
        guard = root._watch_structure((None,))
        tag = LinkedTag('root')
        tag.owner = root
        root.tag = tag
        self.assertIs(root.tag, tag)
        del root, tag
        gc.collect()
        self.assertFalse(guard.valid)

    def test_strip_siblings_revokes_parent_guard(self):
        for strip in [etree.strip_elements, etree.strip_tags]:
            for xml in ['<r><!--comment--><c/></r>', '<r><c/><!--comment--></r>']:
                root = etree.XML(xml)
                guard = root._watch_structure((None,))
                child_tree = etree.ElementTree(root.find('c'))
                strip(child_tree, etree.Comment)
                self.assertEqual(len(root), 1)
                self.assertFalse(guard.valid)

    def test_feed_parser_only_excludes_unfinished_document(self):
        stable = etree.XML('<root><row/></root>')
        stable_guard = stable._watch_structure(self.rules)
        parser = etree.XMLPullParser(events=('start',))
        for _ in range(2):
            parser.feed('<root><row>body')
            root = next(parser.read_events())[1]
            unfinished_guard = root._watch_structure(self.rules)
            self.assertFalse(unfinished_guard.valid)
            self.assertTrue(stable_guard.valid)
            parser.feed('</row></root>')
            self.assertIs(root, parser.close())
            self.assertFalse(unfinished_guard.valid)
            self.assertTrue(root._watch_structure(self.rules).valid)
            self.assertTrue(stable_guard.valid)
            list(parser.read_events())

    def test_moving_watched_root_into_unfinished_document(self):
        parser = etree.XMLPullParser(events=('end',))
        subtree = etree.XML('<subtree><row/></subtree>', parser)
        guard = subtree._watch_structure(self.rules)
        parser.feed('<root><container/>')
        container = next(parser.read_events())[1]
        container.append(subtree)
        self.assertFalse(guard.valid)
        parser.feed('</root>')
        root = parser.close()
        self.assertIs(root[0][0], subtree)
        self.assertTrue(subtree._watch_structure(self.rules).valid)

    def test_moving_watched_root_between_parser_configurations(self):
        parser = etree.XMLParser()
        subtree = etree.XML('<subtree><row/></subtree>', parser)
        guard = subtree._watch_structure(self.rules)
        same_parser = etree.XML('<same/>', parser)
        same_parser.append(subtree)
        self.assertTrue(guard.valid)

        other_parser = etree.XMLParser()
        other = etree.XML('<other/>', other_parser)
        other.append(same_parser)
        self.assertIs(subtree.getroottree().parser, other_parser)
        self.assertFalse(guard.valid)
        self.assertTrue(subtree._watch_structure(self.rules).valid)

    def test_xinclude_scope_after_move_and_during_resolver(self):
        during = []

        class Resolver(etree.Resolver):
            def resolve(self, url, public_id, context):
                during.append(moved._watch_structure((None,)))
                return self.resolve_string('<included/>', context)

        parser = etree.XMLParser()
        parser.resolvers.add(Resolver())
        source = etree.XML(
            '<source xmlns:xi="http://www.w3.org/2001/XInclude">'
            '<moved><xi:include href="include.xml"/></moved></source>',
            parser,
        )
        moved = source[0]
        guard = moved._watch_structure((None,))
        destination = etree.XML('<destination/>', parser)
        destination.append(moved)
        self.assertTrue(guard.valid)
        etree.XInclude()(source)
        self.assertTrue(guard.valid)
        source_guard = source._watch_structure((None,))
        etree.XInclude()(destination)
        self.assertFalse(guard.valid)
        self.assertTrue(source_guard.valid)
        self.assertEqual([node.tag for node in moved], ['included'])
        self.assertEqual(len(during), 1)
        self.assertFalse(during[0].valid)
        self.assertTrue(moved._watch_structure((None,)).valid)

    def test_xinclude_does_not_revoke_a_disjoint_same_document_subtree(self):
        class Resolver(etree.Resolver):
            def resolve(self, url, public_id, context):
                return self.resolve_string('<included/>', context)

        parser = etree.XMLParser()
        parser.resolvers.add(Resolver())
        root = etree.XML(
            '<root xmlns:xi="http://www.w3.org/2001/XInclude">'
            '<watched><xi:include href="include.xml"/></watched><unrelated/>'
            '</root>',
            parser,
        )
        watched, unrelated = root
        ancestor_guard = root._watch_structure((None, None))
        watched_guard = watched._watch_structure((None,))
        unrelated_guard = unrelated._watch_structure((None,))
        etree.XInclude()(watched)
        self.assertFalse(ancestor_guard.valid)
        self.assertFalse(watched_guard.valid)
        self.assertTrue(unrelated_guard.valid)
        self.assertEqual([node.tag for node in watched], ['included'])

    def test_schema_default_scope(self):
        schema_doc = etree.XML(
            '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
            '<xs:element name="root"><xs:complexType><xs:sequence>'
            '<xs:element name="marker"><xs:complexType>'
            '<xs:attribute name="n" type="xs:string" default="default"/>'
            '</xs:complexType></xs:element>'
            '</xs:sequence></xs:complexType></xs:element></xs:schema>'
        )
        root = etree.XML('<root><marker/></root>')
        unrelated = etree.XML('<root><marker/></root>')
        guard = root._watch_structure((None,))
        unrelated_guard = unrelated._watch_structure((None,))
        self.assertTrue(etree.XMLSchema(schema_doc)(root))
        self.assertTrue(guard.valid)
        self.assertTrue(etree.XMLSchema(schema_doc, attribute_defaults=True)(root))
        self.assertEqual(root[0].get('n'), 'default')
        self.assertFalse(guard.valid)
        self.assertTrue(unrelated_guard.valid)

    def test_existing_proxy_type_check(self):
        root = etree.XML('<r><row><cell/></row></r>')
        row = root[0]
        cell = row[0]
        self.assertTrue(root._proxy_classes_match(((b'row', type(row)), (b'cell', type(cell)))))
        path = ((b'row', type(row)), (b'cell', str))
        self.assertFalse(root._proxy_classes_match(path))
        del cell
        self.assertTrue(root._proxy_classes_match(path))
        for invalid in [(), ((b'x', str),) * 5]:
            with self.assertRaises(ValueError):
                root._proxy_classes_match(invalid)
        for invalid in [(('x', str),), ((b'x', 'str'),), (None,)]:
            with self.assertRaises(TypeError):
                root._proxy_classes_match(invalid)

    def test_dtd_defaults_and_moves_are_not_cacheable(self):
        root = etree.XML('<!DOCTYPE r [<!ATTLIST m a CDATA "default">]><r><m/></r>')
        self.assertEqual(root[0].get('a'), 'default')
        self.assertFalse(root._watch_structure((None,)).valid)
        moved = etree.XML('<sub><m/></sub>')
        token = moved._watch_structure((None,))
        root.append(moved)
        self.assertFalse(token.valid)
        root.getroottree().docinfo.clear()
        self.assertIsNone(root[0].get('a'))
        self.assertTrue(root._watch_structure((None,)).valid)

    def test_rule_validation(self):
        root = etree.XML('<root/>')
        with self.assertRaises(ValueError):
            root._watch_structure((None,) * 5)
        with self.assertRaises(TypeError):
            root._watch_structure((('tag',),))

    def test_find_unmarked_descendant(self):
        ns = b'urn:example'
        step = (b'entry', etree._Element)
        prop = (b'props', etree._Element)
        args = (ns, ((b'row', etree._Element), step), prop, (b'marker',))
        root = etree.XML(
            '<root xmlns="urn:example" xmlns:f="urn:foreign">'
            '<row><entry id="a"><props/><props><marker/></props></entry></row>'
            '<f:row><entry/></f:row><row><!-- gap --><entry id="b">'
            '<f:props><marker/></f:props><props><f:marker/></props></entry></row>'
            '</root>')
        self.assertEqual(root.find_unmarked_descendant(0, *args).get('id'), 'a')
        self.assertEqual(root.find_unmarked_descendant(-1, *args).get('id'), 'b')
        for idx in (-3, 2):
            with self.assertRaises(IndexError):
                root.find_unmarked_descendant(idx, *args)
        # A marker or retained alias after the requested position still matters.
        props = root[2][1][1]
        etree.SubElement(props, '{urn:example}marker')
        self.assertIs(root.find_unmarked_descendant(0, *args), NotImplemented)

        class Foreign(etree.ElementBase):
            pass

        other = Foreign()
        other.tag = '{urn:example}entry'
        root[2].append(other)
        self.assertIsNone(root.find_unmarked_descendant(0, *args))
        root[2].remove(other)
        props.clear()
        self.assertEqual(root.find_unmarked_descendant(0, *args).get('id'), 'a')

    def test_unmarked_path_validation(self):
        root = etree.XML('<root><child/></root>')
        step = (b'child', etree._Element)
        for path in ((), (step,) * 5, ((b'bad\0name', etree._Element),)):
            with self.assertRaises(ValueError):
                root.find_unmarked_descendant(0, b'', path, step, (b'm',))
        with self.assertRaises(TypeError):
            root.find_unmarked_descendant(0, b'', (step,), step, ('tag',))
        with self.assertRaises(ValueError):
            root.find_unmarked_descendant(0, b'', (step,), step, (b'm\0x',))


def test_suite():
    return unittest.defaultTestLoader.loadTestsFromTestCase(TestShapeGuard)
