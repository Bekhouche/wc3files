"""The MCP edit tools (#272) as plain functions: what they write, what they
leave alone, and what they refuse. No mcp package needed."""
import hashlib
import json
import os
import shutil
import tempfile
import unittest

import _helpers  # noqa: F401
from _helpers import sample_path
from wc3files import ObjectFile
from wc3files.mcp import edits as E, tools as T
from wc3files.mpq.data import MpqProtectionLevel
from wc3files.w3x.modes import _read_files, _write_map
from wc3files.w3x.w3x_file import ProtectedMapError, W3xFile


def _digest(path):
    with open(path, 'rb') as handle:
        return hashlib.sha256(handle.read()).hexdigest()


class EditTestCase(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        shutil.copy(sample_path('sample.w3x'), self.root)
        self.map = os.path.join(self.root, 'sample.w3x')
        self.roots = T.Roots([self.root])
        self.before = _digest(self.map)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)


class TestTargetPath(EditTestCase):

    def test_default_is_an_edited_copy(self):
        source, out = E.target_path(self.roots, 'sample.w3x')
        self.assertEqual(out, os.path.join(os.path.dirname(source), 'sample.edited.w3x'))

    def test_out_must_be_a_map_under_the_roots(self):
        with self.assertRaises(PermissionError):
            E.target_path(self.roots, 'sample.w3x', os.path.join(os.path.dirname(self.root), 'x.w3x'))
        with self.assertRaises(ValueError):
            E.target_path(self.roots, 'sample.w3x', 'out.txt')
        with self.assertRaises(ValueError):
            E.target_path(self.roots, 'missing.w3x')


class TestEditObjects(EditTestCase):

    def test_create_and_change_units(self):
        result = E.edit_objects(self.roots, 'sample.w3x', 'w3u', [
            {'id': 'h001', 'base': 'hfoo', 'set': {'Name': 'Knight of Tests', 'goldcost': 175}},
            {'id': 'hfoo', 'set': {'ugol': 140}}])
        self.assertEqual((result['created'], result['changed']), (['h001'], ['hfoo']))
        self.assertFalse(result['overwrote_source'])
        self.assertEqual(_digest(self.map), self.before)
        objects = T.object_data(self.roots, result['path'], 'w3u')['objects']['w3u']
        self.assertEqual(objects['custom']['h001']['template_id'], 'hfoo')
        self.assertEqual(objects['custom']['h001']['Name'], 'Knight of Tests')
        self.assertEqual(objects['custom']['h001']['goldcost'], 175)
        self.assertEqual(objects['original']['hfoo']['goldcost'], 140)

    def test_other_members_are_unchanged(self):
        result = E.edit_objects(self.roots, 'sample.w3x', 'w3u',
                                [{'id': 'h001', 'base': 'hfoo', 'set': {'goldcost': 1}}])
        before, after = _read_files(self.map), _read_files(result['path'])
        changed = {name.lower() for name in result['changed_members']}
        self.assertEqual({n.lower() for n in before} | changed, {n.lower() for n in after})
        for name, data in before.items():
            if name.lower() not in changed:
                self.assertEqual(after[name], data, name)

    def test_ability_levels(self):
        result = E.edit_objects(self.roots, 'sample.w3x', 'w3a', [
            {'id': 'A00Z', 'base': 'AHbz', 'set': {'Name': 'Big Blizzard', 'levels': 2,
                                                   'DataA': {'1': 7, '2': 9}}}], out='abilities.w3x')
        files = _read_files(result['path'])
        handler = ObjectFile()
        handler.read(files['war3map.w3a'], object_type='w3a')
        entry = handler.export_data()['w3a']['custom']['A00Z']
        self.assertEqual(entry['ID'], 'AHbz')
        self.assertEqual(entry['Hbz1']['value'], {1: 7, 2: 9})
        self.assertEqual(entry['Hbz1']['ptr'], {1: 1, 2: 1})
        self.assertEqual(entry['anam']['value'], {0: 'Big Blizzard'})
        with self.assertRaises(ValueError):
            E.edit_objects(self.roots, 'sample.w3x', 'w3a',
                           [{'id': 'A00Y', 'base': 'AHbz', 'set': {'DataA': 7}}])

    def test_reset_and_delete(self):
        first = E.edit_objects(self.roots, 'sample.w3x', 'w3u', [
            {'id': 'h001', 'base': 'hfoo', 'set': {'goldcost': 1, 'HP': 5}},
            {'id': 'h002', 'base': 'hkni'}], out='a.w3x')
        second = E.edit_objects(self.roots, first['path'], 'w3u', [
            {'id': 'h001', 'reset': ['HP']}, {'id': 'h002', 'delete': True}], out='b.w3x')
        self.assertEqual(second['deleted'], ['h002'])
        custom = T.object_data(self.roots, second['path'], 'w3u')['objects']['w3u']['custom']
        self.assertNotIn('h002', custom)
        self.assertNotIn('HP', custom['h001'])
        self.assertEqual(custom['h001']['goldcost'], 1)

    def test_overwrite_only_when_out_is_the_source(self):
        result = E.edit_objects(self.roots, 'sample.w3x', 'w3u',
                                [{'id': 'h001', 'base': 'hfoo'}], out='sample.w3x')
        self.assertTrue(result['overwrote_source'])
        self.assertNotEqual(_digest(self.map), self.before)

    def test_refusals_write_nothing(self):
        for changes in ([{'id': 'hfoo', 'base': 'hfoo'}],            # standard id as new
                        [{'id': 'h001', 'base': 'zzzz'}],            # no such base
                        [{'id': 'h001'}],                            # neither there nor new
                        [{'id': 'h001', 'base': 'hfoo', 'set': {'nope': 1}}],
                        [{'id': 'h001', 'base': 'hfoo', 'set': {'goldcost': 'cheap'}}],
                        [{'id': 'h001', 'base': 'hfoo', 'set': {'goldcost': 1.5}}],
                        [{'id': 'toolong', 'base': 'hfoo'}],
                        [{'id': 'h009', 'delete': True}],
                        []):
            with self.subTest(changes=changes):
                with self.assertRaises(ValueError):
                    E.edit_objects(self.roots, 'sample.w3x', 'w3u', changes)
        self.assertEqual(sorted(os.listdir(self.root)), ['sample.w3x'])
        with self.assertRaises(ValueError):
            E.edit_objects(self.roots, 'sample.w3x', 'w3x', [{'id': 'h001', 'base': 'hfoo'}])

    def test_editor_limits_warn_but_write(self):
        # Real maps go past the editor's limits on purpose (sight 2500 against
        # a maximum of 1800); the game takes it, so it is a warning.
        result = E.edit_objects(self.roots, 'sample.w3x', 'w3u',
                                [{'id': 'h001', 'base': 'hfoo', 'set': {'sight': 5000}}])
        self.assertTrue(result['warnings'])
        self.assertIn('h001', result['warnings'][0])
        self.assertTrue(os.path.exists(result['path']))

    def test_item_names_come_from_the_unit_fields(self):
        result = E.edit_objects(self.roots, 'sample.w3x', 'w3t',
                                [{'id': 'I0ZZ', 'base': 'ratc', 'set': {'Name': 'Claws of Tests'}}])
        handler = ObjectFile()
        handler.read(_read_files(result['path'])['war3map.w3t'], object_type='w3t')
        self.assertEqual(handler.export_data()['w3t']['custom']['I0ZZ']['unam']['value'],
                         'Claws of Tests')

    def test_a_protected_map_is_refused(self):
        archive = W3xFile()
        archive.read(sample_path('sample.w3x'))
        protected = os.path.join(self.root, 'protected.w3x')
        archive.build_from_files(archive.files, protected, protection=MpqProtectionLevel.SAFE)
        with self.assertRaises(ProtectedMapError):
            E.edit_objects(self.roots, protected, 'w3u', [{'id': 'h001', 'base': 'hfoo'}])


class TestEditPlaced(EditTestCase):

    def setUp(self):
        super().setUp()
        # The sample map's war3map.doo holds unit records; give it real
        # placed units and doodads from the format samples.
        archive = W3xFile()
        archive.read(sample_path('sample.w3x'))
        files = dict(archive.files)
        for member, sample in (('war3mapUnits.doo', 'sample.doo'),
                               ('war3map.doo', 'sample_doodads_v8_11.doo')):
            with open(sample_path(sample), 'rb') as handle:
                files[member] = handle.read()
        files['(listfile)'] = '\r\n'.join(n for n in files if n != '(listfile)').encode()
        self.placed = os.path.join(self.root, 'placed.w3x')
        archive.build_from_files(files, self.placed)

    def test_add_change_delete_units(self):
        before = T.placed_objects(self.roots, 'placed.w3x', 'units')['objects']
        result = E.edit_placed(self.roots, 'placed.w3x', 'units',
                               add=[{'id': 'hkni', 'x': 64, 'y': 64, 'owner': 1, 'facing': 90}],
                               change=[{'select': {'index': 0}, 'set': {'x': 32.0, 'owner': 3}}],
                               delete=[{'index': 1}])
        self.assertEqual((result['changed'], result['deleted'], result['total']), ([0], [1], 2))
        after = T.placed_objects(self.roots, result['path'], 'units')['objects']
        self.assertEqual((after[0]['x'], after[0]['owner'], after[0]['y']),
                         (32.0, 3, before[0]['y']))
        new = after[1]
        self.assertEqual((new['id'], new['owner'], new['facing'], new['x']), ('hkni', 1, 90.0, 64.0))
        self.assertEqual(new['creation_number'],
                         max(u['creation_number'] for u in before) + 1)

    def test_untouched_records_and_members_are_unchanged(self):
        from wc3files.doo.map_doodads_file import MapDoodadsFile
        result = E.edit_placed(self.roots, 'placed.w3x', 'doodads',
                               change=[{'select': {'index': 3}, 'set': {'life': 50}}])
        before, after = _read_files(self.placed), _read_files(result['path'])
        for name, data in before.items():
            if name != 'war3map.doo':
                self.assertEqual(after[name], data, name)
        old, new = MapDoodadsFile(), MapDoodadsFile()
        old.read(before['war3map.doo'])
        new.read(after['war3map.doo'])
        old_records, new_records = old.get_data()['doodads'], new.get_data()['doodads']
        self.assertEqual(len(old_records), len(new_records))
        for index, (a, b) in enumerate(zip(old_records, new_records)):
            if index == 3:
                self.assertEqual(b['life'], 50)
                self.assertEqual({k: v for k, v in a.items() if k != 'life'},
                                 {k: v for k, v in b.items() if k != 'life'})
            else:
                self.assertEqual(a, b)

    def test_select_by_id_changes_every_match(self):
        first = T.placed_objects(self.roots, 'placed.w3x', 'doodads', limit=1)['objects'][0]['id']
        total = T.placed_objects(self.roots, 'placed.w3x', 'doodads', id=first)['total']
        result = E.edit_placed(self.roots, 'placed.w3x', 'doodads',
                               change=[{'select': {'id': first}, 'set': {'scale': 2}}])
        self.assertEqual(len(result['changed']), total)
        scales = {tuple(o['scale']) for o in
                  T.placed_objects(self.roots, result['path'], 'doodads', id=first)['objects']}
        self.assertEqual(scales, {(2.0, 2.0, 2.0)})

    def test_refusals_write_nothing(self):
        for kind, call in (
                ('units', dict(add=[{'id': 'zzzz', 'x': 0, 'y': 0}])),      # unknown type
                ('units', dict(add=[{'id': 'hfoo', 'x': 0}])),             # no y
                ('units', dict(change=[{'select': {'index': 99}, 'set': {'x': 0}}])),
                ('units', dict(change=[{'select': {'index': 0}, 'set': {'life': 5}}])),
                ('units', dict(change=[{'select': {'index': 0, 'id': 'hfoo'}, 'set': {'x': 0}}])),
                ('units', dict(delete=[{'creation_number': 999}])),
                ('units', dict(change=[{'select': {'index': 0}, 'set': {'owner': 99}}])),
                ('doodads', dict(change=[{'select': {'index': 0}, 'set': {'owner': 1}}])),
                ('units', {}),
                ('trees', dict(delete=[{'index': 0}]))):
            with self.subTest(kind=kind, call=call):
                with self.assertRaises(ValueError):
                    E.edit_placed(self.roots, 'placed.w3x', kind, **call)
        self.assertEqual(sorted(os.listdir(self.root)), ['placed.w3x', 'sample.w3x'])


class TestEditRecords(EditTestCase):

    def setUp(self):
        super().setUp()
        archive = W3xFile()
        archive.read(sample_path('sample.w3x'))
        files = dict(archive.files)
        for member, sample in (('war3map.w3r', 'sample.w3r'), ('war3map.w3c', 'sample.w3c')):
            with open(sample_path(sample), 'rb') as handle:
                files[member] = handle.read()
        regions = T.map_records
        files['(listfile)'] = '\r\n'.join(n for n in files if n != '(listfile)').encode()
        self.records = os.path.join(self.root, 'records.w3x')
        archive.build_from_files(files, self.records)
        self.region = regions(self.roots, 'records.w3x', 'regions')['records'][0]['name']
        # The same map with a script that uses that region.
        key = next(k for k in files if k.lower() == 'war3map.j')
        files[key] = files[key] + ('\r\nglobals\r\n    rect gg_rct_%s = null\r\nendglobals\r\n'
                                   % self.region.replace(' ', '_')).encode()
        self.used = os.path.join(self.root, 'used.w3x')
        archive.build_from_files(files, self.used)

    def test_regions(self):
        before = T.map_records(self.roots, 'records.w3x', 'regions')['records']
        result = E.edit_records(self.roots, 'records.w3x', 'regions', add=[
            {'name': 'Test Zone', 'left': -64, 'right': 64, 'bottom': -64, 'top': 64,
             'color': [0, 128, 255], 'weather': 'RAhr'}])
        after = T.map_records(self.roots, result['path'], 'regions')['records']
        self.assertEqual(after[:len(before)], before)
        new = after[-1]
        self.assertEqual((new['name'], new['left'], new['top'], new['color'], new['weather_effect']),
                         ('Test Zone', -64.0, 64.0, [0, 128, 255], 'RAhr'))
        self.assertEqual(new['index'], max(r['index'] for r in before) + 1)
        moved = E.edit_records(self.roots, 'records.w3x', 'regions', out='moved.w3x', change=[
            {'select': {'index': 0}, 'set': {'right': before[0]['right'] + 32}}])
        self.assertEqual(T.map_records(self.roots, moved['path'], 'regions')['records'][0]['right'],
                         before[0]['right'] + 32)

    def test_a_region_the_script_uses_is_kept(self):
        for call in (dict(delete=[{'name': self.region}]),
                     dict(change=[{'select': {'name': self.region}, 'set': {'name': 'Other'}}])):
            with self.subTest(call=call):
                with self.assertRaises(ValueError) as caught:
                    E.edit_records(self.roots, 'used.w3x', 'regions', **call)
                self.assertIn('gg_rct_', str(caught.exception))
        result = E.edit_records(self.roots, 'records.w3x', 'regions',
                                delete=[{'name': self.region}])
        self.assertEqual(result['deleted'], [0])

    def test_cameras_start_as_the_game_default(self):
        result = E.edit_records(self.roots, 'records.w3x', 'cameras',
                                add=[{'name': 'Intro', 'target_x': 100, 'target_y': 200}])
        camera = T.map_records(self.roots, result['path'], 'cameras')['records'][-1]
        self.assertEqual((camera['cinematic_name'], camera['target_x'], camera['distance'],
                          camera['angle_of_attack'], camera['field_of_view'],
                          camera['far_clipping_plane'], camera['rotation']),
                         ('Intro', 100.0, 1650.0, 304.0, 70.0, 5000.0, 90.0))

    def test_strings(self):
        first = E.edit_records(self.roots, 'sample.w3x', 'strings', out='s1.w3x',
                               add=[{'text': 'Hello'}, {'text': 'Two\r\nlines'}])
        ids = [a['id'] for a in first['added']]
        self.assertEqual(first['added'][0]['reference'], f'TRIGSTR_{ids[0]:03d}')
        second = E.edit_records(self.roots, first['path'], 'strings', out='s2.w3x',
                                change=[{'id': ids[0], 'text': 'Hello again'}])
        texts = {r['id']: r['text'] for r in
                 T.map_records(self.roots, second['path'], 'strings')['records']}
        self.assertEqual((texts[ids[0]], texts[ids[1]]), ('Hello again', 'Two\r\nlines'))
        for call in (dict(delete=[{'index': 0}]),
                     dict(change=[{'id': 99999, 'text': 'x'}]),
                     dict(add=[{'text': 'bad\r\n}\r\nend'}])):
            with self.subTest(call=call):
                with self.assertRaises(ValueError):
                    E.edit_records(self.roots, first['path'], 'strings', **call)

    def test_refusals_write_nothing(self):
        for kind, call in (
                ('regions', dict(add=[{'name': 'Far', 'left': 0, 'right': 1, 'bottom': 1, 'top': 0}])),
                ('regions', dict(add=[{'left': 0, 'right': 1, 'bottom': 0, 'top': 1}])),
                ('regions', dict(add=[{'name': 'C', 'left': 0, 'right': 1, 'bottom': 0, 'top': 1,
                                       'color': [300, 0, 0]}])),
                ('regions', dict(change=[{'select': {'index': 0}, 'set': {'target_x': 1}}])),
                ('regions', dict(change=[{'select': {'name': 'nothing'}, 'set': {'left': 1}}])),
                ('cameras', dict(add=[{'name': 'N', 'near_clipping_plane': 9000}])),
                ('cameras', dict(add=[{'name': 'N', 'left': 1}])),
                ('units', dict(delete=[{'index': 0}])),
                ('regions', {})):
            with self.subTest(kind=kind, call=call):
                with self.assertRaises(ValueError):
                    E.edit_records(self.roots, 'records.w3x', kind, **call)
        self.assertEqual(sorted(os.listdir(self.root)), ['records.w3x', 'sample.w3x', 'used.w3x'])


JASS = '''globals
    integer udg_score = 0
endglobals

function InitThings takes nothing returns nothing
    set udg_score = 1
endfunction

function main takes nothing returns nothing
    local integer i = 0
    local real r = 1.0
    call InitThings()
endfunction

function config takes nothing returns nothing
    call SetPlayers(1)
endfunction
'''.replace('\n', '\r\n')

LUA = '''udg_score = 0

function InitThings()
    udg_score = 1
end

function main()
    InitThings()
end

function config()
    SetPlayers(1)
end
'''


class TestEditScript(EditTestCase):

    def setUp(self):
        super().setUp()
        archive = W3xFile()
        archive.read(sample_path('sample.w3x'))
        files = dict(archive.files)
        key = next(k for k in files if k.lower() == 'war3map.j')
        files[key] = JASS.encode()
        files['(listfile)'] = '\r\n'.join(n for n in files if n != '(listfile)').encode()
        archive.build_from_files(files, os.path.join(self.root, 'jass.w3x'))
        del files[key]
        files['war3map.lua'] = LUA.encode()
        files['(listfile)'] = '\r\n'.join(n for n in files if n != '(listfile)').encode()
        archive.build_from_files(files, os.path.join(self.root, 'lua.w3x'))

    def _script(self, path, name):
        return _read_files(path)[name].decode('utf-8')

    def test_jass_code_and_init(self):
        code = ('globals\n    integer udg_added = 7\nendglobals\n'
                'function AddedInit takes nothing returns nothing\n'
                '    set udg_added = udg_added + 1\nendfunction')
        result = E.edit_script(self.roots, 'jass.w3x', code, init_function='AddedInit')
        self.assertEqual((result['language'], result['issues_after']), ('jass', 0))
        script = self._script(result['path'], 'war3map.j')
        self.assertEqual(script.count('endglobals'), 1)
        self.assertLess(script.index('udg_added = 7'), script.index('endglobals'))
        self.assertLess(script.index('function AddedInit'), script.index('function main'))
        main = script[script.index('function main'):]
        # Exact text: the call comes after main's locals, which JASS needs
        # first, and no line of main loses a character. The first version
        # cut one from main's first line in CRLF scripts.
        self.assertEqual(main.split('\r\n')[:5], [
            'function main takes nothing returns nothing', '    local integer i = 0',
            '    local real r = 1.0', '    call AddedInit()', '    call InitThings()'])
        # Every line of the original is still there, in order.
        remaining = iter(script.split('\r\n'))
        self.assertTrue(all(any(line == other for other in remaining)
                            for line in JASS.split('\r\n')))

    def test_lua_code_and_init(self):
        result = E.edit_script(self.roots, 'lua.w3x', 'function AddedInit()\n    udg_score = 2\nend',
                               init_function='AddedInit')
        script = self._script(result['path'], 'war3map.lua')
        self.assertEqual(result['language'], 'lua')
        self.assertLess(script.index('function AddedInit'), script.index('function main'))
        self.assertIn('function main()\n    AddedInit()\n    InitThings()', script)
        crlf = E.edit_script(self.roots, 'lua.w3x', 'function AddedInit()\r\nend',
                             init_function='AddedInit', out='lua-crlf.w3x')
        self.assertNotIn('\r\r', self._script(crlf['path'], 'war3map.lua'))

    def test_replace(self):
        result = E.edit_script(self.roots, 'jass.w3x', JASS.replace('udg_score = 1', 'udg_score = 5'),
                               replace=True, out='replaced.w3x')
        self.assertIn('udg_score = 5', self._script(result['path'], 'war3map.j'))
        with self.assertRaises(ValueError):
            E.edit_script(self.roots, 'jass.w3x', 'function main takes nothing returns nothing\n'
                                                  'endfunction', replace=True)

    def test_refused_when_it_breaks_the_script(self):
        for call in (dict(code='function Bad takes nothing returns nothing\n'
                                '    call NoSuchNative()\nendfunction'),
                     dict(code='function Unfinished takes'),
                     dict(code='function F takes nothing returns nothing\nendfunction',
                          init_function='not a name'),
                     dict(code='   '),
                     dict(code='x', init_function='F', replace=True)):
            with self.subTest(call=call):
                with self.assertRaises(ValueError):
                    E.edit_script(self.roots, 'jass.w3x', **call)
        self.assertEqual(sorted(os.listdir(self.root)), ['jass.w3x', 'lua.w3x', 'sample.w3x'])


class TestImportFile(EditTestCase):

    def test_import_and_list(self):
        shutil.copy(sample_path('sample.mdx'), os.path.join(self.root, 'Hero.mdx'))
        result = E.import_file(self.roots, 'sample.w3x', 'war3mapImported/Hero.mdx', 'Hero.mdx')
        self.assertEqual((result['member'], result['replaced'], result['listed']),
                         ('war3mapImported\\Hero.mdx', False, True))
        files = _read_files(result['path'])
        with open(sample_path('sample.mdx'), 'rb') as handle:
            self.assertEqual(files['war3mapImported\\Hero.mdx'], handle.read())
        imports = T.map_records(self.roots, result['path'], 'imports')['records']
        self.assertEqual(imports[-1]['path'], 'war3mapImported\\Hero.mdx')
        self.assertEqual(T.model_info(self.roots, result['path'],
                                      'war3mapImported\\Hero.mdx')['name'], 'SampleModel')
        again = E.import_file(self.roots, result['path'], 'war3mapImported\\Hero.mdx', 'Hero.mdx',
                              out='again.w3x')
        self.assertEqual((again['replaced'], again['listed']), (True, False))

    def test_map_data_and_script_are_refused(self):
        shutil.copy(sample_path('sample.mdx'), os.path.join(self.root, 'Hero.mdx'))
        for member in ('war3map.w3u', 'war3map.j', 'Scripts\\war3map.lua', '(listfile)',
                       'war3map.imp', 'war3map.w3e', ''):
            with self.subTest(member=member):
                with self.assertRaises(ValueError):
                    E.import_file(self.roots, 'sample.w3x', member, 'Hero.mdx')
        with self.assertRaises(ValueError):
            E.import_file(self.roots, 'sample.w3x', 'x.mdx', 'missing.mdx')


if __name__ == '__main__':
    unittest.main()


class TestApplyTranslation(EditTestCase):
    """map_translation and apply_translation (#341), on the map versions of
    test_translation.py."""

    def setUp(self):
        super().setUp()
        from test_translation import NEW
        from wc3files.w3x.modes import _write_map
        _write_map(NEW, os.path.join(self.root, 'strings.w3x'))

    def test_round_trip(self):
        listed = T.map_translation(self.roots, 'strings.w3x')
        self.assertEqual(listed['strings']['w3u/h001/Name'], 'Knight')
        self.assertEqual(set(T.map_translation(self.roots, 'strings.w3x',
                                               keys=['script/'])['strings']),
                         {'script/Trig_Intro_Actions/1', 'script/Trig_Intro_Actions/2',
                          'script/Trig_Intro_Actions/3'})
        result = E.apply_translation(self.roots, 'strings.w3x', {
            'w3u/h001/Name': 'Chevalier', 'w3i/map_name': 'Carte',
            'script/Trig_Intro_Actions/3': 'Bonne chance.'}, out='fr.w3x')
        self.assertEqual((result['applied'], result['empty']), (3, 0))
        self.assertEqual(result['changed_members'], ['war3map.w3i', 'war3map.wts'])
        after = T.map_translation(self.roots, 'fr.w3x')['strings']
        self.assertEqual((after['w3u/h001/Name'], after['w3i/map_name'],
                          after['script/Trig_Intro_Actions/3'], after['w3u/h000/Name']),
                         ('Chevalier', 'Carte', 'Bonne chance.', 'Footman'))

    def test_locale_tables(self):
        # Two locales (#470): the French table translates a unit name kept
        # inline and a script string; German leaves one key empty.
        dry = E.add_locale_tables(self.roots, 'strings.w3x', {
            'frFR': {'w3u/h001/Name': 'Chevalier'}}, dry_run=True)
        self.assertEqual((dry['path'], dry['locales']['frFR']['applied']), (None, 1))
        self.assertFalse(os.path.exists(os.path.join(self.root, 'strings.edited.w3x')))
        result = E.add_locale_tables(self.roots, 'strings.w3x', {
            'frFR': {'w3u/h001/Name': 'Chevalier', 'script/Trig_Intro_Actions/3': 'Bonne chance.'},
            'deDE': {'w3u/h001/Name': 'Ritter', 'w3i/map_name': ''}}, out='locales.w3x')
        self.assertEqual((result['locales']['frFR']['applied'], result['locales']['deDE']['applied'],
                          result['locales']['deDE']['empty']), (2, 1, 1))
        self.assertGreater(result['externalized'], 0)
        self.assertIn('_Locales\\frFR.w3mod\\war3map.wts', result['changed_members'])
        from wc3files.w3x.translation import locale_translations
        files = E._read_files(os.path.join(self.root, 'locales.w3x'))
        tables = locale_translations(files)
        self.assertEqual(sorted(tables), ['deDE', 'frFR'])
        self.assertEqual(tables['frFR']['strings']['w3u/h001/Name']['translation'], 'Chevalier')
        self.assertEqual(tables['deDE']['strings']['w3u/h001/Name']['translation'], 'Ritter')
        # the map's own text stays
        self.assertEqual(T.map_translation(self.roots, 'locales.w3x')['strings']['w3u/h001/Name'],
                         'Knight')
        for bad in ({}, {'fr': {'w3u/h001/Name': 'x'}}, {'frFR': {'w3u/hxxx/Name': 'x'}}):
            with self.assertRaises(ValueError):
                E.add_locale_tables(self.roots, 'strings.w3x', bad)

    def test_refusals(self):
        with self.assertRaises(ValueError) as caught:
            E.apply_translation(self.roots, 'strings.w3x', {'w3u/hxxx/Name': 'x'})
        self.assertIn('not in the map', str(caught.exception))
        with self.assertRaises(ValueError):
            E.apply_translation(self.roots, 'strings.w3x', {})
        self.assertFalse(os.path.exists(os.path.join(self.root, 'strings.edited.w3x')))


class TestUpdateMinimap(EditTestCase):
    """update_minimap (#472), on the sample map with the sample terrain and
    preview icons, without the installed game."""

    def setUp(self):
        super().setUp()
        from wc3files import W3xFile
        archive = W3xFile()
        archive.read(self.map)
        self.files = dict(archive.files)
        for name, sample in (('war3map.w3e', 'sample.w3e'), ('war3map.mmp', 'sample.mmp')):
            with open(sample_path(sample), 'rb') as handle:
                self.files[name] = handle.read()
        archive.build_from_files(self.files, os.path.join(self.root, 'terrain.w3x'))

    def test_both_parts(self):
        from wc3files.img import BlpFile, TgaFile
        result = E.update_minimap(self.roots, 'terrain.w3x', out='drawn.w3x')
        self.assertEqual(result['parts'], ['minimap', 'preview'])
        self.assertEqual(result['changed_members'], ['war3mapMap.blp', 'war3mapPreview.tga'])
        self.assertFalse(result['game_colours'])
        self.assertIn('bundled tileset colours', result['notes'][0])
        self.assertTrue(result['notes'][1].endswith('as plain squares (no --game)'))
        written = E._read_files(os.path.join(self.root, 'drawn.w3x'))
        minimap, preview = BlpFile(), TgaFile()
        minimap.read(written['war3mapMap.blp'])
        preview.read(written['war3mapPreview.tga'])
        self.assertEqual((minimap.width, minimap.height, preview.width, preview.height),
                         (256, 256, 256, 256))

    def test_preview_from_the_maps_own_minimap(self):
        from wc3files import W3xFile
        from wc3files.img import BlpFile
        self.files['war3mapMap.blp'] = BlpFile.from_rgba(
            64, 64, bytes([10, 200, 30, 255]) * 4096, mipmaps=False).to_bytes()
        W3xFile().build_from_files(self.files, os.path.join(self.root, 'own.w3x'))
        result = E.update_minimap(self.roots, 'own.w3x', parts=['preview'], icons=False)
        self.assertEqual(result['changed_members'], ['war3mapPreview.tga'])
        self.assertEqual(result['notes'], ["preview from the map's war3mapMap.blp"])

    def test_refusals(self):
        for parts in ([], ['shadows']):
            with self.assertRaises(ValueError):
                E.update_minimap(self.roots, 'terrain.w3x', parts=parts)
        with self.assertRaises(ValueError):          # no terrain to draw from
            E.update_minimap(self.roots, 'sample.w3x')
        self.assertFalse(os.path.exists(os.path.join(self.root, 'terrain.edited.w3x')))


class TestAddUi(EditTestCase):
    """add_ui (#471), with the sample layout of test_ui."""

    def setUp(self):
        super().setUp()
        from test_ui import _reforged_with_root
        from wc3files import MapTriggersFile, W3xFile
        archive = W3xFile()
        archive.read(self.map)
        wtg = MapTriggersFile()
        wtg.read(archive.files['war3map.wtg'])
        archive.files['war3map.wtg'] = wtg.import_data(
            _reforged_with_root(wtg.get_data())).to_bytes()
        archive.build_from_files(archive.files, os.path.join(self.root, 'ui.w3x'))
        with open(sample_path('sample_ui.json'), encoding='utf-8') as handle:
            self.layout = handle.read()

    def test_json_and_fdf(self):
        from wc3files import MapCustomTextTriggersFile
        result = E.add_ui(self.roots, 'ui.w3x', self.layout, out='with-ui.w3x')
        self.assertEqual((result['trigger'], result['language'], result['frames']),
                         ('UI', 'jass', 4))
        self.assertEqual(result['warnings'], [])
        self.assertEqual(result['changed_members'], ['war3map.wct', 'war3map.wtg'])
        texts = MapCustomTextTriggersFile()
        texts.read(E._read_files(os.path.join(self.root, 'with-ui.w3x'))['war3map.wct'])
        self.assertIn('function CreateUI takes nothing', texts.get_data()['triggers'][-1])
        # the same trigger again is replaced, not added twice
        again = E.add_ui(self.roots, 'with-ui.w3x', self.layout, out='again.w3x')
        texts.read(E._read_files(os.path.join(self.root, 'again.w3x'))['war3map.wct'])
        self.assertEqual(sum('InitTrig_UI' in t for t in texts.get_data()['triggers']), 1)
        self.assertEqual(again['frames'], 4)
        with open(sample_path('ResourceBar.fdf'), encoding='utf-8-sig') as handle:
            fdf = E.add_ui(self.roots, 'ui.w3x', handle.read(), trigger_name='Bar',
                           function='CreateBar', out='bar.w3x')
        self.assertEqual(fdf['trigger'], 'Bar')
        self.assertGreater(fdf['frames'], 0)

    def test_a_problem_writes_nothing(self):
        broken = json.dumps({'frames': [{'name': 'Panel'}]})          # no type, no template
        with self.assertRaises(ValueError) as caught:
            E.add_ui(self.roots, 'ui.w3x', broken)
        self.assertIn('needs a type', str(caught.exception))
        for layout, options in (('', {}), (self.layout, {'function': 'Create UI'}),
                                (self.layout, {'trigger_name': ' '})):
            with self.assertRaises(ValueError):
                E.add_ui(self.roots, 'ui.w3x', layout, **options)
        # a one-line text is read as .fdf text, never as a path to a file
        with self.assertRaises(ValueError):
            E.add_ui(self.roots, 'ui.w3x', sample_path('ResourceBar.fdf'))
        self.assertFalse(os.path.exists(os.path.join(self.root, 'ui.edited.w3x')))


class TestConvertMap(EditTestCase):
    """convert_map (#474), with the object data of test_map_modes in the
    sample map."""

    def setUp(self):
        super().setUp()
        from test_map_modes import TestModes
        modes = TestModes()
        modes.setUp()
        self.addCleanup(modes.tearDown)
        files = _read_files(self.map)
        files.update(modes.files)
        from wc3files.w3x.modes import _write_map
        _write_map(files, os.path.join(self.root, 'objects.w3x'))

    def test_slk_then_obj(self):
        from wc3files import ObjectFile
        dry = E.convert_map(self.roots, 'objects.w3x', 'slk', dry_run=True)
        self.assertIsNone(dry['path'])
        self.assertFalse(os.path.exists(os.path.join(self.root, 'objects.edited.w3x')))
        slk = E.convert_map(self.roots, 'objects.w3x', 'slk', out='slk.w3x')
        self.assertEqual(slk['added'], dry['added'])
        self.assertIn('Units\\UnitData.slk', slk['added'])
        self.assertIn('Units\\AbilityData.slk', slk['added'])
        self.assertTrue(all(v.startswith('converted') for v in slk['files'].values()),
                        slk['files'])
        back = E.convert_map(self.roots, 'slk.w3x', 'obj', out='obj.w3x')
        self.assertIn('Units\\UnitData.slk', back['removed'])
        self.assertTrue(all(v.startswith('rebuilt from') for v in back['files'].values()),
                        back['files'])
        units = ObjectFile()
        units.read(_read_files(back['path'])['war3map.w3u'], object_type='w3u')
        custom = units.export_data()['w3u']['custom']
        self.assertEqual(custom['h000']['uhpm']['value'], 900)
        self.assertIn('h001', custom)

    def test_a_map_without_tables_and_a_bad_mode(self):
        nothing = E.convert_map(self.roots, 'sample.w3x', 'obj', dry_run=True)
        self.assertEqual((nothing['files'], nothing['added'], nothing['removed']), ({}, [], []))
        with self.assertRaises(ValueError):
            E.convert_map(self.roots, 'objects.w3x', 'lni')


class TestSplitCampaign(EditTestCase):
    """split_campaign (#475), with the made-up campaign of test_campaign_split."""

    def setUp(self):
        super().setUp()
        from test_campaign_split import _campaign
        _write_map(_campaign(), os.path.join(self.root, 'Test.w3n'))

    def test_maps_written_with_their_mission_and_button(self):
        from test_campaign_split import _unit_names
        result = E.split_campaign(self.roots, 'Test.w3n')
        folder = os.path.realpath(os.path.join(self.root, 'Test'))
        self.assertEqual(os.path.normcase(result['out_dir']), os.path.normcase(folder))
        self.assertEqual(sorted(os.listdir(folder)),
                         ['01 Chapter One - The Gate.w3x', '02 The Last Stand.w3m'])
        first, second = result['maps']
        self.assertEqual((first['mission'], first['title'], first['member']),
                         (1, 'Chapter One - The Gate', 'Maps\\First.w3x'))
        self.assertEqual((second['mission'], second['title']),
                         (2, 'The |cffff0000Last|r Stand?'))
        self.assertTrue(first['renamed'])
        self.assertFalse(first['replaced'])
        self.assertIn('war3campaignImported\\Banner.blp', first['copied'])
        self.assertEqual(first['objects']['war3map.w3u'], ['h000'])
        self.assertEqual((second['strings'], second['renumbered']), (1, 1))
        files = _read_files(first['path'])
        self.assertEqual(_unit_names(files['war3map.w3u'])['h000'], 'Mission Guard')
        again = E.split_campaign(self.roots, 'Test.w3n', keep_names=True)
        self.assertTrue(all(m['replaced'] for m in again['maps']))
        self.assertFalse(any(m['renamed'] for m in again['maps']))

    def test_parts_and_refusals(self):
        result = E.split_campaign(self.roots, 'Test.w3n', out_dir='only-objects',
                                  parts=['objects'])
        self.assertEqual(result['parts'], ['objects'])
        self.assertFalse(any('Banner' in name for name in result['maps'][0]['copied']))
        with self.assertRaises(ValueError):
            E.split_campaign(self.roots, 'Test.w3n', parts=['triggers'])
        with self.assertRaises(ValueError):
            E.split_campaign(self.roots, 'sample.w3x')
        with self.assertRaises(PermissionError):
            E.split_campaign(self.roots, 'Test.w3n', out_dir=os.path.dirname(self.root))


class TestOptimizeMap(EditTestCase):
    """optimize_map (#342)."""

    def test_dry_run_and_write(self):
        dry = E.optimize_map(self.roots, 'sample.w3x', ['remove_we_only'], dry_run=True)
        self.assertTrue(dry['dry_run'])
        self.assertIsNone(dry['path'])
        self.assertIn('war3map.wtg', dry['removed'])
        self.assertLess(dry['members_after'], dry['members_before'])
        self.assertFalse(os.path.exists(os.path.join(self.root, 'sample.edited.w3x')))
        result = E.optimize_map(self.roots, 'sample.w3x', ['remove_we_only'], out='small.w3x')
        self.assertEqual(result['removed'], dry['removed'])
        written = _read_files(os.path.join(self.root, 'small.w3x'))
        self.assertFalse(any(name.lower() == 'war3map.wtg' for name in written))
        self.assertEqual(_digest(self.map), self.before)          # the source is untouched

    def test_refusals(self):
        for passes in ([], ['remove_everything']):
            with self.subTest(passes=passes), self.assertRaises(ValueError):
                E.optimize_map(self.roots, 'sample.w3x', passes)


class TestRepairMap(EditTestCase):
    """repair_map (#456)."""

    def setUp(self):
        super().setUp()
        from test_repair import old_tables
        files = _read_files(self.map)
        files.update(old_tables())
        _write_map(files, os.path.join(self.root, 'old.w3x'))

    def test_dry_run_and_write(self):
        dry = E.repair_map(self.roots, 'old.w3x', ['unit_skins'], dry_run=True)
        self.assertTrue(dry['dry_run'])
        self.assertIsNone(dry['path'])
        self.assertEqual(dry['changed'], ['Units\\UnitSkin.txt', 'Units\\UnitWeaponsSkin.txt'])
        report = dry['passes'][0]
        self.assertEqual(report['pass'], 'unit_skins')
        self.assertEqual(sorted(report['details']['tables']),
                         ['Units\\UnitUI.slk', 'Units\\UnitWeapons.slk'])
        self.assertIn('key(s) written into', report['summary'])
        self.assertFalse(os.path.exists(os.path.join(self.root, 'old.edited.w3x')))
        result = E.repair_map(self.roots, 'old.w3x', ['unit_skins'], out='repaired.w3x')
        self.assertEqual(result['changed_members'], dry['changed'])
        written = _read_files(os.path.join(self.root, 'repaired.w3x'))
        self.assertIn(b'war3mapImported\\Knight.mdl', written['Units\\UnitSkin.txt'])

    def test_a_map_with_nothing_to_repair_is_not_written(self):
        result = E.repair_map(self.roots, 'sample.w3x', ['unit_skins'])
        self.assertIsNone(result['path'])
        self.assertEqual(result['changed'], [])
        self.assertIn('no old unit tables', result['passes'][0]['summary'])
        self.assertFalse(os.path.exists(os.path.join(self.root, 'sample.edited.w3x')))

    def test_ability_levels(self):
        from test_repair import AbilityLevelsTest
        files = _read_files(self.map)
        case = AbilityLevelsTest()
        case.setUp()
        files['war3map.w3a'] = case.files['war3map.w3a']
        _write_map(files, os.path.join(self.root, 'levels.w3x'))
        dry = E.repair_map(self.roots, 'levels.w3x', ['ability_levels'], dry_run=True)
        self.assertEqual(dry['changed'], ['war3map.w3a'])
        report = dry['passes'][0]
        self.assertEqual(report['details']['abilities']['A000']['Cool'], [4, 5, 6])
        self.assertIn('value(s) written in', report['summary'])

    def test_refusals(self):
        for passes in ([], ['repair_everything']):
            with self.subTest(passes=passes), self.assertRaises(ValueError):
                E.repair_map(self.roots, 'old.w3x', passes)


class TestTransferObjects(EditTestCase):
    """transfer_objects (#458)."""

    def setUp(self):
        super().setUp()
        from test_transfer import _units, _wts
        files = _read_files(self.map)
        source = dict(files, **{
            'war3map.wts': _wts({2: 'Swordsman'}),
            'war3map.w3u': _units({
                'h000': {'ID': 'hfoo', 'unam': {'value': 'TRIGSTR_002', 'type': 3}},
                'h002': {'ID': 'hfoo', 'unam': {'value': 'Archer', 'type': 3}}})})
        target = dict(files, **{
            'war3map.wts': _wts({2: 'Target Description'}),
            'war3map.w3u': _units({
                'h000': {'ID': 'hpea', 'unam': {'value': 'Target Unit', 'type': 3}}})})
        _write_map(source, os.path.join(self.root, 'source.w3x'))
        _write_map(target, os.path.join(self.root, 'target.w3x'))
        self.target = _digest(os.path.join(self.root, 'target.w3x'))

    def _names(self, path):
        from test_transfer import _unit_names
        return _unit_names(_read_files(os.path.join(self.root, path))['war3map.w3u'])

    def test_dry_run_writes_nothing(self):
        result = E.transfer_objects(self.roots, 'source.w3x', 'target.w3x', dry_run=True)
        self.assertIsNone(result['path'])
        self.assertEqual(result['objects'], [{
            'type': 'w3u', 'member': 'war3map.w3u', 'added': 1, 'replaced': ['h000'],
            'kept': [], 'remapped': {}}])
        self.assertEqual(result['changed'], ['war3map.w3u', 'war3map.wts'])
        self.assertFalse(os.path.exists(os.path.join(self.root, 'target.edited.w3x')))
        self.assertEqual(_digest(os.path.join(self.root, 'target.w3x')), self.target)

    def test_the_source_wins_and_its_strings_follow(self):
        result = E.transfer_objects(self.roots, 'source.w3x', 'target.w3x')
        self.assertEqual(os.path.realpath(result['path']),
                         os.path.realpath(os.path.join(self.root, 'target.edited.w3x')))
        # String 2 is taken in the target, so the copied name moves to 3.
        self.assertEqual(result['strings'], {'2': 3})
        self.assertEqual(self._names('target.edited.w3x'),
                         {'h000': 'TRIGSTR_003', 'h002': 'Archer'})

    def test_the_target_keeps_its_own(self):
        result = E.transfer_objects(self.roots, 'source.w3x', 'target.w3x',
                                    on_conflict='target', out='kept.w3x')
        self.assertEqual(result['objects'][0]['kept'], ['h000'])
        self.assertEqual(self._names('kept.w3x'), {'h000': 'Target Unit', 'h002': 'Archer'})

    def test_remap_keeps_both(self):
        result = E.transfer_objects(self.roots, 'source.w3x', 'target.w3x',
                                    on_conflict='remap', out='both.w3x')
        new = result['objects'][0]['remapped']['h000']
        self.assertNotIn(new, ('h000', 'h002'))
        self.assertEqual(self._names('both.w3x'), {'h000': 'Target Unit', 'h002': 'Archer',
                                                   new: 'TRIGSTR_003'})

    def test_types_choose_what_is_copied(self):
        with self.assertRaises(ValueError):
            # The source has units only.
            E.transfer_objects(self.roots, 'source.w3x', 'target.w3x', types=['w3a'])

    def test_refusals(self):
        for kwargs in ({'on_conflict': 'merge'}, {'types': ['w3x']}):
            with self.subTest(**kwargs), self.assertRaises(ValueError):
                E.transfer_objects(self.roots, 'source.w3x', 'target.w3x', **kwargs)
        with self.assertRaises(ValueError):
            E.transfer_objects(self.roots, 'missing.w3x', 'target.w3x')
        with self.assertRaises(PermissionError):
            E.transfer_objects(self.roots, '../outside.w3x', 'target.w3x')


class TestEditModel(EditTestCase):
    """edit_model (#457)."""

    MEMBER = 'war3mapImported\\Hero.mdx'

    def setUp(self):
        super().setUp()
        with open(sample_path('sample.mdx'), 'rb') as handle:
            self.mdx = handle.read()
        files = _read_files(self.map)
        files[self.MEMBER] = self.mdx
        _write_map(files, os.path.join(self.root, 'models.w3x'))
        shutil.copy(sample_path('sample.mdx'), self.root)

    def test_replace_in_a_map(self):
        result = E.edit_model(self.roots, 'models.w3x', self.MEMBER, replace=[
            {'old': 'Interval { 0, 1000 }', 'new': 'Interval { 0, 2500 }'}])
        self.assertEqual(result['changed_members'], [self.MEMBER])
        self.assertEqual(result['before']['sequences'][0]['end'], 1000)
        self.assertEqual(result['after']['sequences'][0]['end'], 2500)
        self.assertEqual(result['after']['format'], 'mdx')
        written = T.model_info(self.roots, 'models.edited.w3x', self.MEMBER)
        self.assertEqual(written['sequences'], [{'name': 'Stand', 'start': 0, 'end': 2500}])

    def test_the_whole_text_unchanged_gives_the_same_bytes(self):
        text = T.model_text(self.roots, 'sample.mdx')['text']
        result = E.edit_model(self.roots, 'sample.mdx', text=text, out='copy.mdx')
        with open(os.path.join(self.root, 'copy.mdx'), 'rb') as handle:
            self.assertEqual(handle.read(), self.mdx)
        self.assertIsNone(result['member'])
        self.assertEqual(result['before'], result['after'])

    def test_a_model_file_written_as_mdl(self):
        E.edit_model(self.roots, 'sample.mdx', text=T.model_text(self.roots, 'sample.mdx')['text'],
                     out='sample.mdl')
        self.assertEqual(T.model_info(self.roots, 'sample.mdl')['format'], 'mdl')

    def test_refusals(self):
        for args in ({}, {'text': 'x', 'replace': [{'old': 'a', 'new': 'b'}]},
                     {'replace': [{'old': 'not in the model', 'new': ''}]},
                     {'replace': [{'old': '\t', 'new': ''}]},
                     {'text': 'Model "Broken" {\n\tNumGeosets 1,\n'},
                     {'text': 'hello world'},
                     {'text': 'x', 'out': 'model.txt'}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                E.edit_model(self.roots, 'sample.mdx', **args)
        with self.assertRaises(ValueError):
            E.edit_model(self.roots, 'models.w3x', 'war3mapImported\\Missing.mdx', text='x')
        self.assertFalse(os.path.exists(os.path.join(self.root, 'sample.edited.mdx')))


class TestSetLoadingScreen(EditTestCase):
    """set_loading_screen (#473), with a made-up picture."""

    def setUp(self):
        super().setUp()
        from wc3files.img import write_png
        with open(os.path.join(self.root, 'screen.png'), 'wb') as handle:
            handle.write(write_png(320, 240, bytes([200, 120, 40, 255]) * (320 * 240)))

    def test_classic_then_reforged(self):
        from wc3files.imp.imp_file import ImpFile
        from wc3files.w3i import W3iFile
        bs = chr(92)
        result = E.set_loading_screen(self.roots, 'sample.w3x', 'screen.png', out='screen.w3x')
        model = bs.join(('war3mapImported', 'LoadingScreen.mdx'))
        self.assertEqual((result['model'], result['layout'], result['replaced']),
                         (model, 'classic', []))
        self.assertIn(model, result['added'])
        self.assertGreater(len(result['added']), 1)               # the model and its tiles
        self.assertEqual(result['map_info'], {'loading_screen.path': model,
                                              'loading_screen.id': -1})
        written = _read_files(result['path'])
        info = W3iFile()
        info.read(written['war3map.w3i'])
        self.assertEqual(info.get_data()['loading_screen']['path'], model)
        imports = ImpFile()
        imports.read(written['war3map.imp'])
        listed = [e['path'] for e in imports.get_data()['files']]
        for name in result['added']:
            self.assertIn(name, listed)
        # again, in the Reforged layout and another folder: one texture
        again = E.set_loading_screen(self.roots, 'screen.w3x', 'screen.png', layout='reforged',
                                     prefix='Loading/Screen', out='again.w3x')
        self.assertEqual(again['model'], bs.join(('Loading', 'Screen.mdx')))
        self.assertEqual(len(again['added']), 2)

    def test_refusals(self):
        for options in ({'layout': 'wide'}, {'quality': 0}, {'prefix': '..\\x'},
                        {'prefix': ''}, {'image': 'missing.png'}):
            arguments = dict({'image': 'screen.png'}, **options)
            with self.assertRaises(ValueError):
                E.set_loading_screen(self.roots, 'sample.w3x', **arguments)
        self.assertFalse(os.path.exists(os.path.join(self.root, 'sample.edited.w3x')))


class TestSetIcon(EditTestCase):
    """set_icon (#343)."""

    def setUp(self):
        super().setUp()
        from wc3files.img import write_png
        with open(os.path.join(self.root, 'hero.png'), 'wb') as handle:
            handle.write(write_png(100, 80, bytes([30, 90, 200, 255]) * 8000))

    def test_unit_icon(self):
        from wc3files.img import BlpFile
        from wc3files.imp.imp_file import ImpFile
        result = E.set_icon(self.roots, 'sample.w3x', 'w3u', 'hfoo', 'hero.png')
        bs = chr(92)
        self.assertEqual((result['icon'], result['disabled'], result['kind'], result['field']),
                         (bs.join(('ReplaceableTextures', 'CommandButtons', 'BTNhero.blp')),
                          bs.join(('ReplaceableTextures', 'CommandButtonsDisabled',
                                   'DISBTNhero.blp')), 'active', 'uico'))
        written = _read_files(result['path'])
        icon = BlpFile()
        icon.read(written[result['icon']])
        self.assertEqual((icon.width, icon.height), (64, 64))
        imports = ImpFile()
        imports.read(written['war3map.imp'])
        listed = [e['path'] for e in imports.get_data()['files']]
        self.assertIn(result['icon'], listed)
        self.assertIn(result['disabled'], listed)
        units = ObjectFile()
        units.read(written['war3map.w3u'], object_type='w3u')
        self.assertEqual(units.export_data()['w3u']['original']['hfoo']['uico']['value'],
                         result['icon'])
        self.assertEqual(_digest(self.map), self.before)

    def test_kinds_and_refusals(self):
        passive = E.set_icon(self.roots, 'sample.w3x', 'w3a', 'AHab', 'hero.png', name='Aura',
                             kind='passive', out='aura.w3x')
        self.assertTrue(passive['icon'].endswith(chr(92).join(('PassiveButtons', 'PASAura.blp'))))
        self.assertTrue(passive['disabled'].endswith('DISPASAura.blp'))
        buff = E.set_icon(self.roots, 'sample.w3x', 'w3h', 'BHab', 'hero.png', out='buff.w3x')
        self.assertEqual((buff['kind'], buff['disabled']), ('none', None))
        for bad in ({'object_type': 'w3q'}, {'object_id': 'zzzz'}, {'name': 'bad name'},
                    {'kind': 'huge'}, {'image': 'missing.png'}):
            args = dict(object_type='w3u', object_id='hfoo', image='hero.png')
            args.update(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                E.set_icon(self.roots, 'sample.w3x', **args)
