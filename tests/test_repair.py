import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from loguru import logger

from wc3files.cli.main import main
from wc3files.table.slk_file import SlkFile
from wc3files.w3o.cfg_file import CfgFile
from wc3files.w3x import W3xFile
from wc3files.w3o.object_file import ObjectFile
from wc3files.w3x.repair import ability_levels, unit_skins

logger.remove()


def slk(rows, id_column):
    """A made-up SLK table of `rows` ({id: {column: value}})."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'table.slk')
        table = SlkFile()
        table.import_data(rows, id_column=id_column)
        table.write(path, id_column=id_column)
        with open(path, 'rb') as handle:
            return handle.read()


def old_tables():
    """An old-layout UnitUI.slk and UnitWeapons.slk: a custom unit, a
    footman with the game's own art, and a footman made smaller."""
    ui = slk({'h000': {'unitUIID': 'h000', 'file': 'war3mapImported\\Knight.mdl',
                       'unitSound': 'Knight', 'scale': 1.5, 'name': 'Knight', 'red': '-'},
              'hfoo': {'unitUIID': 'hfoo', 'file': 'units\\human\\Footman\\Footman.mdl',
                       'unitSound': 'Footman', 'scale': None, 'name': 'footman', 'red': 255}},
             'unitUIID')
    weapons = slk({'h000': {'unitWeapID': 'h000', 'weap1': 'MetalHeavySlice', 'launchZ': 60.0},
                   'hfoo': {'unitWeapID': 'hfoo', 'weap1': 'MetalMediumSlice', 'launchZ': 75}},
                  'unitWeapID')
    return {'Units\\UnitUI.slk': ui, 'Units\\UnitWeapons.slk': weapons}


def sections(data):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'skin.txt')
        with open(path, 'wb') as handle:
            handle.write(data)
        return CfgFile().read(path).export_data()


class TestUnitSkins(unittest.TestCase):
    def test_writes_what_the_game_no_longer_reads(self):
        files, report = unit_skins(old_tables())
        skin = sections(files['Units\\UnitSkin.txt'])
        # the custom unit gets its model and sound; the footman's are the game's own
        self.assertEqual(skin['h000'], {'file': 'war3mapImported\\Knight.mdl',
                                        'unitSound': 'Knight', 'scale': '1.5'})
        self.assertNotIn('hfoo', skin)
        weapons = sections(files['Units\\UnitWeaponsSkin.txt'])
        self.assertEqual(weapons['h000'], {'weapType1': 'MetalHeavySlice', 'launchZ': '60'})
        self.assertEqual(weapons['hfoo'], {'launchZ': '75'})
        self.assertEqual(sorted(report['tables']['Units\\UnitUI.slk']['columns']),
                         ['file', 'red', 'scale', 'unitSound'])
        info = report['skins']['Units\\UnitSkin.txt']
        self.assertEqual((info['written'], info['same'], info['kept'], info['existing']),
                         (3, 3, 0, False))

    def test_keeps_an_existing_skin_file(self):
        tables = old_tables()
        existing = (b'// patched by hand\r\n\r\n[h000]\r\nfile=war3mapImported\\Other.mdl\r\n'
                    b'\r\n[h001]\r\nfile=x.mdl\r\n')
        tables['units\\unitskin.txt'] = existing
        files, report = unit_skins(tables)
        text = files['units\\unitskin.txt']
        self.assertTrue(text.startswith(b'// patched by hand\r\n\r\n[h000]\r\n'
                                        b'file=war3mapImported\\Other.mdl\r\nunitSound=Knight'))
        self.assertTrue(text.endswith(b'[h001]\r\nfile=x.mdl\r\n'))
        self.assertNotIn('Units\\UnitSkin.txt', files)
        info = report['skins']['units\\unitskin.txt']
        self.assertEqual((info['written'], info['kept'], info['existing']), (2, 1, True))

    def test_new_layout_and_no_tables_change_nothing(self):
        current = slk({'h000': {'unitUIID': 'h000', 'name': 'Knight'}}, 'unitUIID')
        for files in ({}, {'Units\\UnitUI.slk': current}):
            out, report = unit_skins(files)
            self.assertEqual((out, report), (files, {'tables': {}, 'skins': {}}))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = os.path.join(tmp, 'old.w3x'), os.path.join(tmp, 'new.w3x')
            files = dict(old_tables(), **{'war3map.j': b'function main takes nothing returns nothing\r\nendfunction\r\n'})
            files['(listfile)'] = '\r\n'.join(files).encode() + b'\r\n'
            W3xFile().build_from_files(files, source)
            out, report = io.StringIO(), os.path.join(tmp, 'report.json')
            with redirect_stdout(out):
                self.assertEqual(main(['map-repair', source, target, '--unit-skins',
                                       '--report', report]), 0)
            self.assertIn('Units\\UnitSkin.txt: 3 keys written in 1 sections', out.getvalue())
            repaired = W3xFile()
            repaired.read(target)
            self.assertIn(b'[h000]', repaired.files['Units\\UnitSkin.txt'])
            with open(report, encoding='utf-8') as handle:
                self.assertEqual(json.load(handle)['unit_skins']['skins']
                                 ['Units\\UnitWeaponsSkin.txt']['written'], 3)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(main(['map-repair', source, target]), 1)


def abilities(custom, original=None):
    """A made-up war3map.w3a of `custom` and `original` abilities."""
    handler = ObjectFile()
    handler.import_data({'w3a': {'original': original or {}, 'custom': custom}})
    return handler.to_bytes('w3a')


def levels(count):
    return {'value': {0: count}, 'type': 0, 'ptr': {0: 0}}


def read_abilities(data):
    handler = ObjectFile()
    handler.read(data, object_type='w3a')
    return handler.export_data()['w3a']


class AbilityLevelsTest(unittest.TestCase):
    """ability_levels (#222): AHnt's table row stops at level 3, so the game
    reads 0 above it; AHtb's row is filled to level 4, which the game reads
    above it."""

    def setUp(self):
        self.files = {'war3map.w3a': abilities(
            {'A000': {'ID': 'AHnt', 'alev': levels(6)},
             'A001': {'ID': 'AHnt', 'alev': levels(6),
                      'acdn': {'value': {5: 7.0}, 'type': 2, 'ptr': {5: 0}}},
             'A002': {'ID': 'AHtb', 'alev': levels(8)},
             'A003': {'ID': 'AHnt', 'alev': levels(3)}},
            {'AHnt': {'alev': levels(5)}})}

    def test_levels_the_game_reads_as_zero_get_the_last_table_level(self):
        out, report = ability_levels(self.files)
        data = read_abilities(out['war3map.w3a'])
        self.assertEqual(data['custom']['A000']['acdn']['value'], {4: 15.0, 5: 15.0, 6: 15.0})
        self.assertEqual(data['custom']['A000']['amcs']['value'], {4: 75, 5: 75, 6: 75})
        self.assertEqual(data['custom']['A000']['aare']['value'], {4: 450.0, 5: 450.0, 6: 450.0})
        self.assertEqual(report['abilities']['A000']['Cool'], [4, 5, 6])
        # what the map sets is kept
        self.assertEqual(data['custom']['A001']['acdn']['value'], {4: 15.0, 5: 7.0, 6: 15.0})
        self.assertEqual(report['abilities']['A001']['Cool'], [4, 6])
        # a standard ability the map gives more levels
        self.assertEqual(data['original']['AHnt']['acdn']['value'], {4: 15.0, 5: 15.0})
        # AHtb reads level 4 above its table, and A003 has no level above it
        self.assertNotIn('A002', report['abilities'])
        self.assertNotIn('A003', report['abilities'])
        self.assertNotIn('acdn', data['custom']['A002'])
        self.assertEqual(ability_levels(out)[1], {'abilities': {}, 'values': 0})

    def test_a_number_column_holding_text_is_left_alone(self):
        from wc3files.w3x.repair import _table_value
        self.assertIsNone(_table_value({'type': 'int'}, 'MBUR'))
        self.assertEqual(_table_value({'type': 'unreal'}, '2.5'), 2.5)

    def test_a_map_without_abilities(self):
        files = {'war3map.j': b''}
        self.assertEqual(ability_levels(files), (files, {'abilities': {}, 'values': 0}))

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = os.path.join(tmp, 'old.w3x'), os.path.join(tmp, 'new.w3x')
            files = dict(self.files, **{'(listfile)': b'war3map.w3a\r\n'})
            W3xFile().build_from_files(files, source)
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(main(['map-repair', source, target, '--ability-levels']), 0)
            self.assertIn('ability levels: ', out.getvalue())
            repaired = W3xFile()
            repaired.read(target)
            data = read_abilities(bytes(repaired.files['war3map.w3a']))
            self.assertEqual(data['custom']['A000']['acdn']['value'][6], 15.0)


if __name__ == '__main__':
    unittest.main()
