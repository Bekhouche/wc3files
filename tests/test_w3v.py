"""wc3files.w3v (#247): game caches, on made-up caches built here. The layout
was read from caches the game wrote for two check maps, and the game read a
file this module wrote (see the docstring of game_cache_file)."""
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

import _helpers  # noqa: F401
from wc3files.w3v import GameCacheFile
from wc3files.w3v.game_cache_file import (HERO_SIZE, UNIT_SIZE, _block_checksum,
                                          build_caches, parse_caches)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def hero():
    return {'type': 'Obla', 'hero': True,
            'items': [{'id': 'ratc', 'charges': 0, 'flags': 13568}, None,
                      {'id': 'pghe', 'charges': 3, 'flags': 10048}, None, None, None],
            'xp': 5400, 'level': 10, 'skill_points': 1,
            'strength': 18, 'strength_gain': 2.0, 'agility': 22, 'agility_gain': 1.75,
            'intelligence': 16, 'intelligence_gain': 2.25, 'skill_slots': 5,
            'skills': [{'id': 'AOwk', 'second_id': 'AOwk', 'level': 3},
                       {'id': 'AOcr', 'second_id': 'AOcr', 'level': 3}, None, None, None]}


def caches():
    return [{'name': 'test.w3v', 'missions': [
        {'name': 'alpha', 'integers': {'int': 305419896, 'negative': -7},
         'reals': {'real': 3.25}, 'booleans': {'yes': True, 'no': False}, 'units': {},
         'strings': {'text': 'wc3files', 'empty': '', 'utf8': 'café ñ'}},
        {'name': 'heroes', 'integers': {}, 'reals': {}, 'booleans': {},
         'units': {'blademaster': hero(),
                   'footman': {'type': 'hfoo', 'hero': False}},
         'strings': {}}]},
        {'name': 'two.w3v', 'missions': [
            {'name': 'only', 'integers': {}, 'reals': {}, 'booleans': {'flag': True},
             'units': {}, 'strings': {}}]}]


def strip(found):
    """The caches without each unit's `record` bytes."""
    for cache in found:
        for mission in cache['missions']:
            for unit in mission['units'].values():
                unit.pop('record', None)
    return found


class LayoutTest(unittest.TestCase):

    def test_the_bytes_of_a_small_cache(self):
        data = build_caches([{'name': 'c', 'missions': [
            {'name': 'm', 'integers': {'k': 7}, 'booleans': {'b': True},
             'strings': {'s': 'x'}}]}])
        expected = (struct.pack('<ii', 1, 1) + b'c\0' + struct.pack('<ii', 1, 1) + b'm\0'
                    + b'\0' * 20                                 # five empty lists
                    + struct.pack('<i', 1) + b'k\0' + struct.pack('<i', 7)
                    + struct.pack('<i', 0)                       # reals
                    + struct.pack('<i', 1) + b'b\0' + struct.pack('<i', 1)
                    + struct.pack('<i', 0)                       # units
                    + struct.pack('<i', 1) + b's\0x\0')
        self.assertEqual(data, expected)

    def test_unit_records_have_the_game_sizes(self):
        data = build_caches(caches())
        found = parse_caches(data)
        units = found[0]['missions'][1]['units']
        self.assertEqual(len(__import__('base64').b64decode(units['blademaster']['record'])),
                         HERO_SIZE)
        self.assertEqual(len(__import__('base64').b64decode(units['footman']['record'])),
                         UNIT_SIZE)

    def test_round_trip(self):
        self.assertEqual(strip(parse_caches(build_caches(caches()))), caches())


class ContainerTest(unittest.TestCase):

    def setUp(self):
        self.raw = GameCacheFile().import_data({'caches': caches()}).to_bytes()

    def test_header_and_blocks_are_as_the_game_writes_them(self):
        raw = self.raw
        self.assertEqual(raw[:28], b'Warcraft III recorded game\x1a\0')
        offset, size, version, length, blocks = struct.unpack_from('<5I', raw, 28)
        self.assertEqual((offset, size, version), (68, len(raw), 1))
        self.assertEqual(length, len(build_caches(caches())))
        header = bytearray(raw[:68])
        crc = struct.unpack_from('<I', header, 64)[0]
        header[64:68] = b'\0' * 4
        self.assertEqual(zlib.crc32(bytes(header)), crc)
        at = 68
        for _ in range(blocks):
            packed, unpacked, checksum = struct.unpack_from('<3I', raw, at)
            chunk = raw[at + 12:at + 12 + packed]
            self.assertEqual(unpacked, 2048)
            self.assertEqual(_block_checksum(raw[at:at + 8], chunk), checksum)
            self.assertEqual(chunk[:2], b'\x78\x01')        # level 1
            self.assertEqual(chunk[-4:], b'\0\0\xff\xff')   # a sync flush, not a finished stream
            at += 12 + packed
        self.assertEqual(at, len(raw))

    def test_read_back(self):
        found = GameCacheFile().read(self.raw)
        self.assertEqual(strip(found.get_data()['caches']), caches())
        self.assertEqual(found.to_bytes(), self.raw)

    def test_an_edit_reaches_the_record(self):
        cache = GameCacheFile().read(self.raw)
        unit = cache.caches[0]['missions'][1]['units']['blademaster']
        unit['items'][3] = {'id': 'rde1', 'charges': 0, 'flags': 13568}
        unit['xp'] = 6000
        again = GameCacheFile().read(cache.to_bytes())
        unit = again.caches[0]['missions'][1]['units']['blademaster']
        self.assertEqual((unit['items'][3]['id'], unit['xp']), ('rde1', 6000))

    def test_an_empty_file(self):
        empty = GameCacheFile().to_bytes()
        self.assertEqual(GameCacheFile().read(empty).caches, [])


class RefusalTest(unittest.TestCase):

    def test_a_key_with_a_space(self):
        with self.assertRaises(ValueError):
            build_caches([{'name': 'c', 'missions': [
                {'name': 'm', 'integers': {'key two': 1}}]}])

    def test_a_bad_checksum(self):
        raw = bytearray(GameCacheFile().import_data({'caches': caches()}).to_bytes())
        raw[-10] ^= 0xFF
        with self.assertRaises(ValueError):
            GameCacheFile().read(bytes(raw))

    def test_an_unknown_unit_mark(self):
        data = bytearray(build_caches(caches()))
        at = data.index(b'blademaster\0') + len(b'blademaster\0') + 4
        data[at:at + 4] = struct.pack('<i', 7)
        with self.assertRaises(ValueError):
            parse_caches(bytes(data))

    def test_counts_that_disagree(self):
        data = bytearray(build_caches(caches()))
        data[4:8] = struct.pack('<i', 3)
        with self.assertRaises(ValueError):
            parse_caches(bytes(data))

    def test_an_unknown_list(self):
        data = bytearray(build_caches(caches()))
        at = data.index(b'alpha\0') + len(b'alpha\0')
        data[at:at + 4] = struct.pack('<i', 1)
        with self.assertRaises(ValueError):
            parse_caches(bytes(data))


class CliTest(unittest.TestCase):

    def test_dump_and_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = os.path.join(tmp, 'Campaigns.w3v')
            with open(source, 'wb') as handle:
                handle.write(GameCacheFile().import_data({'caches': caches()}).to_bytes())
            env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, 'src'))
            dumped = subprocess.run([sys.executable, '-m', 'wc3files.cli', 'dump', source],
                                    capture_output=True, check=True, env=env).stdout
            data = json.loads(dumped)
            self.assertEqual(data['caches'][0]['missions'][0]['integers']['int'], 305419896)
            data['caches'][0]['missions'][0]['integers']['int'] = 42
            edited, target = os.path.join(tmp, 'edited.json'), os.path.join(tmp, 'out.w3v')
            with open(edited, 'w', encoding='utf-8') as handle:
                json.dump(data, handle)
            subprocess.run([sys.executable, '-m', 'wc3files.cli', 'build', 'w3v', edited,
                            target], capture_output=True, check=True, env=env)
            back = GameCacheFile().read(target)
            self.assertEqual(back.caches[0]['missions'][0]['integers']['int'], 42)


if __name__ == '__main__':
    unittest.main()
