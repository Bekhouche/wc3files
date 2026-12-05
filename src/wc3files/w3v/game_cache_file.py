r"""
Game cache files (#247): what `SaveGameCache` writes.

The game does not write one `.w3v` file per cache. It keeps every cache of a
profile in one file, `Documents\Warcraft III\BattleNet\<account>\Campaigns\
<campaign>\Campaigns.w3v`, and adds or replaces a cache there when a map
saves it. Read on 2026-12-05 from caches written by two check maps that
stored every kind of entry, and from two empty files. A file this module
wrote with three values changed was then read by the game: both maps showed
the new values, and restored every unit as stored.

## Container

The layout of a replay (.w3g): a 68-byte header, `Warcraft III recorded
game\x1a\0`, the header size, the file size, header version 1, the size of
the data, the number of blocks, then `PX3W`, the game version, the build,
two bytes of flags, four bytes the game leaves unset (`duration` here, kept
as read) and the CRC32 of the header with that field zeroed. Each block is
the compressed size, the size of the block (always 2048, the last one padded
with zeros), a checksum, and the zlib data: level 1, ended by a sync flush,
not a finished stream. A file with finished streams crashed the game while
it loaded a map; with these settings, every file the game wrote is rebuilt
byte for byte from what is read. The checksum is the CRC32 of the
block's 8-byte head followed by 4 zero bytes, folded to 16 bits, then that
of the data in the high half (`_fold`). Both checksums were checked on every
file read.

## Data

    int count, int count            the caches (the count is written twice)
    per cache:
      name\0                        the name given to InitGameCache
      int count, int count          the missions
      per mission:
        name\0
        5 x int 0                   five lists never seen with entries
        integers  int n, n x (key\0, int)
        reals     int n, n x (key\0, float)
        booleans  int n, n x (key\0, int 0 or 1)
        units     int n, n x (key\0, unit record)
        strings   int n, n x (key\0, text\0 in UTF-8)

The game drops spaces from keys when it saves: `key two` is saved as
`keytwo`, and `GetStoredInteger(cache, "beta", "key two")` then reads 0, so
such an entry is lost. A key with a space is refused on write.

## Unit records

98 bytes for a unit and 698 for a hero, whatever its level, skills or items.
The second word says which: 0 for a unit, 45 for a hero. In a hero record:

    0    unit type                  548  xp
    4    45                         552  level - 1
    8    6 item slots of 12 bytes:  556  unspent skill points
         item type, charges, and a  560  a word not understood (0x10003 to
         word (13568 or 10048) not       0x10007); the restored hero gets
         understood                      a new random name
                                    564  strength, 568 its gain per level
                                    572  agility,  584 its gain per level
                                    588  intelligence, 592 its gain
                                    596  skill slots (5), then per slot at
                                         600: ability, the same ability
                                         again, level
    668  1800.0, 672 2; the same place holds 0.0 and 2 in a unit record

The attributes are the hero's base values: a hero stored at level 5 with
strength 32 has 22 and a gain of 2.7. Abilities added with UnitAddAbility,
the hero's name and the current life and mana are not kept: a restored
hero has full life and a new name. The bytes between
these fields were 0 in every record; the record is kept whole (`record`),
and the fields above are written over it.
"""

import base64
import struct
import zlib

from wc3files.files.binary_file import fspath

MAGIC = b'Warcraft III recorded game\x1a\x00'
HEADER_SIZE = 68
BLOCK_SIZE = 2048
UNIT_SIZE, HERO_SIZE = 98, 698
UNIT_FLAG, HERO_FLAG = 0, 45
UNKNOWN_LISTS = 5
SKILL_SLOTS = 5
DEFAULT_HEADER = {'version': 1, 'product': 'PX3W', 'game_version': 10200, 'build': 7003,
                  'flags': 0, 'duration': 0}
KINDS = ('integers', 'reals', 'booleans', 'units', 'strings')
_ATTRIBUTES = (('strength', 564, '<i'), ('strength_gain', 568, '<f'),
               ('agility', 572, '<i'), ('agility_gain', 584, '<f'),
               ('intelligence', 588, '<i'), ('intelligence_gain', 592, '<f'))


def _fold(value):
     return (value ^ (value >> 16)) & 0xFFFF


def _block_checksum(head, data):
     return _fold(zlib.crc32(head + b'\0' * 4)) | (_fold(zlib.crc32(data)) << 16)


def _code(value):
     """A four-character id from its stored integer, or None for 0."""
     if value == 0:
          return None
     return struct.pack('<I', value & 0xFFFFFFFF)[::-1].decode('latin-1')


def _value(code):
     if not code:
          return 0
     raw = code.encode('latin-1')
     if len(raw) != 4:
          raise ValueError(f'{code!r} is not a four-character id')
     return struct.unpack('<I', raw[::-1])[0]


class _Reader(object):
     def __init__(self, data):
          self.data, self.pos = data, 0

     def take(self, size):
          if self.pos + size > len(self.data):
               raise ValueError('the game cache ends inside an entry')
          chunk = self.data[self.pos:self.pos + size]
          self.pos += size
          return chunk

     def int(self):
          return struct.unpack('<i', self.take(4))[0]

     def float(self):
          return struct.unpack('<f', self.take(4))[0]

     def text(self):
          end = self.data.find(b'\0', self.pos)
          if end < 0:
               raise ValueError('the game cache ends inside a name')
          raw = self.data[self.pos:end]
          self.pos = end + 1
          return raw.decode('utf-8')

     def count(self, what):
          first, second = self.int(), self.int()
          if first != second or first < 0:
               raise ValueError(f'{what}: the count is written twice and reads {first} '
                                f'and {second}; this layout is not known')
          return first


def _read_unit(reader):
     head = reader.data[reader.pos:reader.pos + 8]
     if len(head) < 8:
          raise ValueError('the game cache ends inside a unit')
     flag = struct.unpack('<i', head[4:8])[0]
     if flag not in (UNIT_FLAG, HERO_FLAG):
          raise ValueError(f'a unit record marked {flag}, not 0 (unit) or 45 (hero); '
                           f'its length is not known')
     record = reader.take(HERO_SIZE if flag == HERO_FLAG else UNIT_SIZE)
     return _unit_fields(record)


def _unit_fields(record):
     word = lambda at, fmt='<i': struct.unpack_from(fmt, record, at)[0]
     unit = {'type': _code(word(0)), 'hero': word(4) == HERO_FLAG}
     if unit['hero']:
          unit['items'] = []
          for slot in range(6):
               at = 8 + 12 * slot
               item = _code(word(at))
               unit['items'].append(None if item is None else
                                    {'id': item, 'charges': word(at + 4),
                                     'flags': word(at + 8)})
          unit.update({'xp': word(548), 'level': word(552) + 1, 'skill_points': word(556)})
          for name, at, fmt in _ATTRIBUTES:
               unit[name] = word(at, fmt)
          slots = word(596)
          if not 0 <= slots <= SKILL_SLOTS:
               raise ValueError(f'a hero record with {slots} skill slots; '
                                f'at most {SKILL_SLOTS} are known')
          unit['skill_slots'] = slots
          unit['skills'] = []
          for slot in range(slots):
               at = 600 + 12 * slot
               ability = _code(word(at))
               unit['skills'].append(None if ability is None else
                                     {'id': ability, 'second_id': _code(word(at + 4)),
                                      'level': word(at + 8)})
     unit['record'] = base64.b64encode(record).decode('ascii')
     return unit


def _unit_record(unit):
     hero = bool(unit.get('hero'))
     if unit.get('record'):
          record = bytearray(base64.b64decode(unit['record']))
          if len(record) != (HERO_SIZE if hero else UNIT_SIZE):
               raise ValueError(f"a {'hero' if hero else 'unit'} record of "
                                f'{len(record)} bytes; it has '
                                f'{HERO_SIZE if hero else UNIT_SIZE}')
     else:
          record = bytearray(HERO_SIZE if hero else UNIT_SIZE)
          struct.pack_into('<fi', record, len(record) - 30, 1800.0 if hero else 0.0, 2)
     struct.pack_into('<Ii', record, 0, _value(unit['type']),
                      HERO_FLAG if hero else UNIT_FLAG)
     if hero:
          items = list(unit.get('items') or [])
          if len(items) > 6:
               raise ValueError('a hero has 6 item slots')
          for slot in range(6):
               item = items[slot] if slot < len(items) else None
               values = (0, 0, 0) if not item else (
                    _value(item['id']), int(item.get('charges', 0)), int(item.get('flags', 0)))
               struct.pack_into('<Iii', record, 8 + 12 * slot, *values)
          struct.pack_into('<iii', record, 548, int(unit.get('xp', 0)),
                           int(unit.get('level', 1)) - 1, int(unit.get('skill_points', 0)))
          for name, at, fmt in _ATTRIBUTES:
               struct.pack_into(fmt, record, at, unit.get(name, 0))
          skills = list(unit.get('skills') or [])
          slots = int(unit.get('skill_slots', SKILL_SLOTS))
          if not len(skills) <= slots <= SKILL_SLOTS:
               raise ValueError(f'a hero has at most {SKILL_SLOTS} skill slots')
          struct.pack_into('<i', record, 596, slots)
          for slot in range(SKILL_SLOTS):
               skill = skills[slot] if slot < len(skills) else None
               values = (0, 0, 0) if not skill else (
                    _value(skill['id']), _value(skill.get('second_id') or skill['id']),
                    int(skill.get('level', 0)))
               struct.pack_into('<IIi', record, 600 + 12 * slot, *values)
     return bytes(record)


def parse_caches(data):
     """[{name, missions: [{name, integers, reals, booleans, units, strings}]}]
     from the decompressed data of a Campaigns.w3v."""
     reader = _Reader(data)
     caches = []
     for _ in range(reader.count('caches')):
          cache = {'name': reader.text(), 'missions': []}
          for _ in range(reader.count(f"{cache['name']}: missions")):
               mission = {'name': reader.text()}
               unknown = [reader.int() for _ in range(UNKNOWN_LISTS)]
               if any(unknown):
                    raise ValueError(f"{cache['name']}, {mission['name']}: a list of "
                                     f'entries not seen before ({unknown}); not read')
               readers = {'integers': reader.int, 'reals': reader.float,
                          'booleans': reader.int, 'units': lambda: _read_unit(reader),
                          'strings': reader.text}
               for kind in KINDS:
                    entries = {}
                    for _ in range(reader.int()):
                         key = reader.text()
                         value = readers[kind]()
                         if kind == 'booleans':
                              if value not in (0, 1):
                                   raise ValueError(f'{key}: a boolean stored as {value}')
                              value = bool(value)
                         entries[key] = value
                    mission[kind] = entries
               cache['missions'].append(mission)
          caches.append(cache)
     return caches


def _text(value):
     return value.encode('utf-8') + b'\0'


def _key(key, where):
     if ' ' in key:
          raise ValueError(f'{where}: the key {key!r} has a space; the game drops spaces '
                           f'from keys, so it would never find it')
     return _text(key)


def build_caches(caches):
     out = bytearray(struct.pack('<ii', len(caches), len(caches)))
     for cache in caches:
          missions = cache.get('missions', [])
          out += _text(cache['name']) + struct.pack('<ii', len(missions), len(missions))
          for mission in missions:
               out += _text(mission['name']) + b'\0' * (4 * UNKNOWN_LISTS)
               for kind in KINDS:
                    entries = mission.get(kind) or {}
                    out += struct.pack('<i', len(entries))
                    for key, value in entries.items():
                         out += _key(key, f"{cache['name']}, {mission['name']}")
                         if kind == 'integers':
                              out += struct.pack('<i', value)
                         elif kind == 'reals':
                              out += struct.pack('<f', value)
                         elif kind == 'booleans':
                              out += struct.pack('<i', 1 if value else 0)
                         elif kind == 'units':
                              out += _unit_record(value)
                         else:
                              out += _text(value)
     return bytes(out)


class GameCacheFile(object):
     """A Campaigns.w3v: every game cache of a profile."""

     def __init__(self):
          self.header = dict(DEFAULT_HEADER)
          self.caches = []
          self._original = None

     def read(self, source):
          """Read a file path or the bytes of a file."""
          if isinstance(source, (bytes, bytearray)):
               raw = bytes(source)
          else:
               with open(fspath(source), 'rb') as handle:
                    raw = handle.read()
          if raw[:28] != MAGIC:
               raise ValueError('not a game cache: the file does not start with '
                                "'Warcraft III recorded game'")
          offset, size, version, length, blocks = struct.unpack_from('<5I', raw, 28)
          if offset != HEADER_SIZE or version != 1:
               raise ValueError(f'a header of {offset} bytes, version {version}; only '
                                f'{HEADER_SIZE} bytes, version 1 is known')
          product, game_version, build, flags, duration, crc = struct.unpack_from(
               '<4sIHHII', raw, 48)
          header = bytearray(raw[:HEADER_SIZE])
          header[64:68] = b'\0' * 4
          if zlib.crc32(bytes(header)) != crc:
               raise ValueError('the header checksum does not match')
          data = bytearray()
          at = HEADER_SIZE
          for index in range(blocks):
               compressed, decompressed, checksum = struct.unpack_from('<3I', raw, at)
               chunk = raw[at + 12:at + 12 + compressed]
               if _block_checksum(raw[at:at + 8], chunk) != checksum:
                    raise ValueError(f'block {index}: the checksum does not match')
               # the game ends a block with a sync flush, not a finished stream
               data += zlib.decompressobj().decompress(chunk)
               at += 12 + compressed
          self.header = {'version': version, 'product': product.decode('latin-1'),
                         'game_version': game_version, 'build': build, 'flags': flags,
                         'duration': duration}
          self.caches = parse_caches(bytes(data[:length]))
          self._original = raw
          return self

     def to_bytes(self):
          data = build_caches(self.caches)
          if self._original is not None and self._unchanged(data):
               return self._original
          body = bytearray()
          count = 0
          for start in range(0, max(len(data), 1), BLOCK_SIZE):
               chunk = data[start:start + BLOCK_SIZE].ljust(BLOCK_SIZE, b'\0')
               # As the game writes it: level 1, ended by a sync flush. A finished
               # stream (zlib.compress) crashed the game while it loaded a map.
               packer = zlib.compressobj(1)
               packed = packer.compress(chunk) + packer.flush(zlib.Z_SYNC_FLUSH)
               head = struct.pack('<II', len(packed), BLOCK_SIZE)
               body += head + struct.pack('<I', _block_checksum(head, packed)) + packed
               count += 1
          h = self.header
          header = bytearray(MAGIC + struct.pack(
               '<5I', HEADER_SIZE, HEADER_SIZE + len(body), h['version'], len(data), count)
               + struct.pack('<4sIHHII', h['product'].encode('latin-1'), h['game_version'],
                             h['build'], h['flags'], h['duration'], 0))
          struct.pack_into('<I', header, 64, zlib.crc32(bytes(header)))
          return bytes(header) + bytes(body)

     def _unchanged(self, data):
          probe = GameCacheFile()
          probe.read(self._original)
          return probe.header == self.header and build_caches(probe.caches) == data

     def write(self, path):
          with open(fspath(path), 'wb') as handle:
               handle.write(self.to_bytes())

     def get_data(self):
          return {'header': dict(self.header), 'caches': self.caches}

     def import_data(self, data):
          self.header = dict(DEFAULT_HEADER, **(data.get('header') or {}))
          self.caches = data.get('caches') or []
          build_caches(self.caches)  # refuse what cannot be written now, not later
          return self
