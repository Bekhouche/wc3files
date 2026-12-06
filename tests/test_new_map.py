"""A new map from a few settings (#491): every file reads back."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from wc3files.cli.main import main
from wc3files.w3x.new_map import new_map

MEMBERS = {'war3map.w3i', 'war3map.w3e', 'war3map.wpm', 'war3map.shd', 'war3map.doo',
           'war3mapUnits.doo', 'war3map.j', 'war3map.wts', 'war3map.mmp', 'war3map.w3c',
           'war3map.w3r', 'war3map.wtg', 'war3map.wct', 'war3mapMap.blp'}


class TestNewMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = new_map(width=96, height=64, tileset='A', ground='Agrs',
                            players=['human', {'race': 'orc', 'controller': 'computer',
                                               'start': (1024, 0), 'name': 'Thrall'}],
                            name='Test map', author='Tester', description='A test.')

    def test_every_member(self):
        self.assertEqual(set(self.files), MEMBERS)

    def test_info_and_strings(self):
        from wc3files.table.wts_file import WtsFile
        from wc3files.w3i import W3iFile
        info = W3iFile()
        info.read(self.files['war3map.w3i'])
        d = info.get_data()
        strings = WtsFile()
        strings.read(self.files['war3map.wts'])
        self.assertEqual(strings.get(d['map_name']), 'Test map')
        self.assertEqual(strings.get(d['author_name']), 'Tester')
        self.assertEqual((d['map_width'], d['map_height']), (96 - 12, 64 - 12))
        self.assertEqual(list(d['camera_complements']), [6, 6, 4, 8])
        # The playable area is -6144 + 6 * 128 to 6144 - 6 * 128 on x, and
        # -4096 + 4 * 128 to 4096 - 8 * 128 on y; the bounds are inside it.
        self.assertEqual(list(d['camera_bounds'][:4]), [-5376 + 512, -3584 + 256, 5376 - 512, 3072 - 256])
        self.assertEqual([(p['race'], p['type']) for p in d['players']], [(1, 1), (2, 2)])
        self.assertEqual(strings.get(d['players'][1]['name']), 'Thrall')
        self.assertEqual((d['players'][1]['start_x'], d['players'][1]['start_y']), (1024.0, 0.0))

    def test_terrain_and_pathing(self):
        from wc3files.w3e import TerrainFile
        from wc3files.wpm import PathingFile
        from wc3files.shd import ShadowMapFile
        terrain = TerrainFile()
        terrain.read(self.files['war3map.w3e'])
        t = terrain.get_data()
        self.assertEqual((t['width'], t['height'], t['offset_x'], t['offset_y']),
                         (97, 65, -6144.0, -4096.0))
        self.assertEqual(t['ground_tilesets'][t['tiles'][40 * 97 + 40]['ground_texture']], 'Agrs')
        row = [c['is_map_edge'] for c in t['tiles'][30 * 97:31 * 97]]
        self.assertEqual(row, [True] * 6 + [False] * 84 + [True] * 6 + [False])
        pathing = PathingFile()
        pathing.read(self.files['war3map.wpm'])
        cells = pathing.get_data()['cells']
        self.assertEqual(len(cells), 96 * 4 * 64 * 4)
        self.assertEqual(cells[30 * 4 * 384], 0xCE)
        self.assertEqual(cells[30 * 4 * 384 + 200], 0x40)
        shadow = ShadowMapFile()
        shadow.read(self.files['war3map.shd'], 384, 256)

    def test_placed_and_triggers(self):
        from wc3files.doo import MapDoodadsFile, MapUnitsFile
        from wc3files.mmp import PreviewIconsFile
        from wc3files.w3c import CameraFile
        from wc3files.w3r import RegionFile
        from wc3files.wtg import MapCustomTextTriggersFile, MapTriggersFile
        units = MapUnitsFile()
        units.read(self.files['war3mapUnits.doo'])
        starts = [(u['id'], u['owner'], u['position'][:2]) for u in units.get_data()['units']]
        self.assertEqual(starts[1], ('sloc', 1, (1024.0, 0.0)))
        doodads = MapDoodadsFile()
        doodads.read(self.files['war3map.doo'])
        self.assertEqual(doodads.get_data()['doodads'], [])
        icons = PreviewIconsFile()
        icons.read(self.files['war3map.mmp'])
        self.assertEqual([i.icon_type for i in icons.get_data().values()], [2, 2])
        self.assertEqual(icons.get_data()[0].color, (255, 3, 3, 255))
        CameraFile().read(self.files['war3map.w3c'])
        RegionFile().read(self.files['war3map.w3r'])
        triggers = MapTriggersFile()
        triggers.read(self.files['war3map.wtg'])
        trigger = triggers.get_data()['items'][2]
        self.assertEqual(trigger['name'], 'Melee Initialization')
        self.assertEqual([f['name'] for f in trigger['functions']][:2],
                         ['MapInitializationEvent', 'MeleeStartingVisibility'])
        MapCustomTextTriggersFile().read(self.files['war3map.wct'])

    def test_script(self):
        from wc3files.scripts import ScriptFile
        text = self.files['war3map.j'].decode('utf-8')
        self.assertIn('// Test map', text)
        self.assertIn('trigger                 gg_trg_Melee_Initialization = null', text)
        self.assertIn('call RunInitializationTriggers(  )', text)
        self.assertIn('call DefineStartLocation( 1, 1024.0, 0.0 )', text)
        self.assertIn('MAP_CONTROL_COMPUTER', text)
        self.assertEqual(ScriptFile().read(self.files['war3map.j']).validate(), [])

    def test_minimap(self):
        from wc3files.img import BlpFile
        blp = BlpFile()
        blp.read(self.files['war3mapMap.blp'])
        self.assertEqual((blp.width, blp.height), (256, 256))
        rgba = blp.get_rgba()
        o = (128 * 256 + 128) * 4
        self.assertNotEqual(tuple(rgba[o:o + 3]), (128, 128, 128))

    def test_bad_settings(self):
        with self.assertRaises(ValueError):
            new_map(width=50)
        with self.assertRaises(ValueError):
            new_map(tileset='?')
        with self.assertRaises(ValueError):
            new_map(ground='Xdrt')
        with self.assertRaises(ValueError):
            new_map(players=['gnome'])
        with self.assertRaises(ValueError):
            new_map(players=[{'start': (99999, 0)}])


class TestNewMapCli(unittest.TestCase):
    def test_writes_a_map(self):
        from wc3files.w3x.w3x_file import read_map
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'new.w3x')
            self.assertEqual(main(['new-map', out, '--tileset', 'W', '--player', 'human',
                                   '--player', 'orc:computer:512,512']), 0)
            files = read_map(out).files
            self.assertTrue(MEMBERS <= set(files))
            self.assertIn(b'call DefineStartLocation( 1, 512.0, 512.0 )', files['war3map.j'])
            self.assertEqual(main(['new-map', out, '--size', 'big']), 1)


if __name__ == '__main__':
    unittest.main()
