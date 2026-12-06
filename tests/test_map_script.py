import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from wc3files.cli.main import main
from wc3files.doo import MapUnitsFile
from wc3files.scripts import ScriptFile
from wc3files.scripts.lua_checker import check_chunk
from wc3files.scripts.lua_parser import parse as parse_lua
from wc3files.w3s import SoundsFile
from wc3files.w3x.map_script import map_functions, map_script

SAMPLES = os.path.join(os.path.dirname(__file__), 'samples')


def _sample(path):
    with open(os.path.join(SAMPLES, path), 'rb') as handle:
        return handle.read()


def _files(**extra):
    """A made-up map from the bundled samples: map info, regions, cameras,
    sounds and two placed units."""
    files = {'war3map.w3i': _sample('w3i/sample.w3i'), 'war3map.w3r': _sample('w3r/sample.w3r'),
             'war3map.w3c': _sample('w3c/sample.w3c'), 'war3map.w3s': _sample('w3s/sample.w3s'),
             'war3mapUnits.doo': _sample('doo/sample.doo')}
    files.update(extra)
    return files


def _units(*records):
    doo = MapUnitsFile()
    doo.read(os.path.join(SAMPLES, 'doo', 'sample.doo'))
    data = doo.get_data()
    base = data['units'][0]
    data['units'] = [{**base, 'inventory': [], 'abilities': [], 'skin': record['id'],
                      'creation_number': i, **record} for i, record in enumerate(records)]
    return doo.import_data(data).to_bytes()


def _sounds(*records):
    sounds = SoundsFile()
    sounds.read(os.path.join(SAMPLES, 'w3s', 'sample.w3s'))
    data = sounds.get_data()
    base = data['sounds'][0]
    data['sounds'] = [dict(base, name_repeated=r['name'], **r) for r in records]
    return sounds.import_data(data).to_bytes()


def _lines(text):
    return [line.strip() for line in text.splitlines()]


class TestMapScript(unittest.TestCase):
    def test_editor_functions(self):
        functions = map_functions(_files(), spaced=False)
        lines = _lines('\n'.join(functions.values()))
        for expected in (
                "set u = BlzCreateUnitWithSkin(p, 'hfoo', 0.0, 0.0, 0.000, 'hfoo')",
                "call SelectHeroSkill(u, 'AHtb')",
                "call UnitAddItemToSlotById(u, 'stel', 0)",
                'set gg_rct_Sample_Region = Rect(-512.0, -512.0, 512.0, 512.0)',
                "set we = AddWeatherEffect(gg_rct_Sample_Region, 'RAhr')",
                'set gg_cam_Sample_Camera = CreateCameraSetup()',
                'call CreatePlayerUnits()',
                'call CreateAllUnits()',
                'call InitBlizzard()'):
            self.assertIn(expected, lines)
        main = _lines(functions['main'])
        # The parts run in the editor's order.
        order = [main.index(f'call {name}()') for name in
                 ('InitSounds', 'CreateRegions', 'CreateCameras', 'CreateAllUnits', 'InitBlizzard',
                  'InitGlobals', 'InitCustomTriggers')]
        self.assertEqual(order, sorted(order))
        self.assertIn('config', functions)

    def test_spacing_follows_the_editor_version(self):
        # The sample map info was saved by an editor before 7000.
        lines = _lines(map_functions(_files())['CreatePlayerUnits'])
        self.assertIn('call CreateUnitsForPlayer0(  )', lines)

    def test_checked_as_jass_and_lua(self):
        text = map_script(_files())
        self.assertTrue(text.startswith('//====='))
        self.assertIn('    sound                   gg_snd_SampleSound         = null', text)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'war3map.j')
            with open(path, 'w', encoding='utf-8', newline='') as handle:
                handle.write(text)
            self.assertEqual(ScriptFile().read(path).validate(), [])
        lua = map_script(_files(), lua=True)
        self.assertIn('function main()', lua)
        self.assertEqual(check_chunk(parse_lua(lua)), [])

    def test_trigger_code(self):
        triggers = ('function InitCustomTriggers takes nothing returns nothing\n'
                    '    call DoNothing()\nendfunction\n')
        text = map_script(_files(), triggers=triggers)
        self.assertEqual(text.count('function InitCustomTriggers takes'), 1)
        self.assertIn('call DoNothing()', text)
        self.assertNotIn('call RunInitializationTriggers', text)

    def test_initialization_triggers(self):
        from wc3files.w3x.new_map import MELEE_TRIGGER
        text = map_script(_files(), triggers=MELEE_TRIGGER)
        self.assertIn('    trigger                 gg_trg_Melee_Initialization = null', text)
        main = text[text.index('function main takes'):]
        self.assertIn('call RunInitializationTriggers(  )', main[:main.index('endfunction')])
        self.assertEqual(ScriptFile().read(text.encode('utf-8')).validate(), [])

    def test_header_names_from_the_strings(self):
        from wc3files.w3x.new_map import new_map
        files = new_map(name='Named', author='Someone')
        text = map_script(files)
        self.assertIn('// Named\r\n', text)
        self.assertIn('//   Map Author: Someone\r\n', text)

    def test_autocast_orders(self):
        doo = _units({'id': 'nfsh', 'owner': 24,
                      'abilities': [{'ability_id': 'ACdm', 'autocast': False, 'level': 0}]},
                     {'id': 'nfrp', 'owner': 0,
                      'abilities': [{'ability_id': 'ACmf', 'autocast': True, 'level': 0}]},
                     {'id': 'hmpr', 'owner': 0,
                      'abilities': [{'ability_id': 'Ahea', 'autocast': False, 'level': 0}]})
        functions = map_functions(_files(**{'war3mapUnits.doo': doo}), spaced=False)
        lines = _lines('\n'.join(functions.values()))
        # A creep casts by default, so autocast off is an order.
        self.assertIn('call IssueImmediateOrder(u, "autodispeloff")', lines)
        # ACmf runs ANms, whose Orderon the editor uses.
        self.assertIn('call IssueImmediateOrder(u, "manashieldon")', lines)
        self.assertNotIn('call IssueImmediateOrder(u, "healoff")', lines)

    def test_sound_label_values_are_not_written(self):
        # InterfaceClick is channel 8, pitch 1 in the game's UISounds.slk.
        w3s = _sounds({'name': 'gg_snd_Same', 'slk_label': 'InterfaceClick', 'flags': 0,
                       'channel': 8},
                      {'name': 'gg_snd_Unset', 'slk_label': 'InterfaceClick', 'flags': 0,
                       'channel': -1, 'pitch': 4294967296.0},
                      {'name': 'gg_snd_Music', 'slk_label': 'Credits', 'flags': 8,
                       'file_path': 'Sound\\Music\\mp3Music\\Credits.mp3'})
        lines = _lines(map_functions(_files(**{'war3map.w3s': w3s}), spaced=False)['InitSounds'])
        self.assertIn('call SetSoundParamsFromLabel(gg_snd_Same, "InterfaceClick")', lines)
        self.assertNotIn('call SetSoundChannel(gg_snd_Same, 8)', lines)
        # An unset channel counts as 0, which is not the label's 8.
        self.assertIn('call SetSoundChannel(gg_snd_Unset, 0)', lines)
        self.assertFalse(any(line.startswith('call SetSoundPitch(gg_snd_Unset') for line in lines))
        self.assertIn('set gg_snd_Music = "Credits"', lines)

    def test_cli(self):
        from wc3files.w3x.modes import _write_map
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, 'in.w3x')
            _write_map(_files(), source)
            out = os.path.join(tmp, 'war3map.j')
            self.assertEqual(main(['map-script', source, out]), 0)
            with open(out, encoding='utf-8') as handle:
                self.assertIn('function config takes nothing returns nothing', handle.read())
            out = os.path.join(tmp, 'war3map.lua')
            self.assertEqual(main(['map-script', source, out, '--lua']), 0)
            with open(out, encoding='utf-8') as handle:
                self.assertIn('function config()', handle.read())


if __name__ == '__main__':
    unittest.main()
