"""Real tests for wc3files.mdl: MDL (text) and MDX (binary) both round-trip
through the same shared model IR, cross-checked against each other."""
import os
import struct
import tempfile
import unittest

import _helpers
from wc3files import ModelFile
from wc3files.mdl.mdx_io import empty_model, save_mdx, load_mdx
from wc3files.mdl.mdl_io import save_mdl, load_mdl
from wc3files.mdl.stream import FixedString
from wc3files.mdl.tracks import TRACK_VALUE_SIZE


class TestModelRoundTrip(unittest.TestCase):
    def _load(self, name):
        model = ModelFile()
        model.read(_helpers.sample_path(name))
        return model

    def test_mdl_known_fields(self):
        model = self._load('sample.mdl')
        self.assertEqual(model.name, 'SampleModel')
        self.assertEqual(len(model.sequences), 1)
        self.assertEqual(model.sequences[0]['name'], 'Stand')

    def test_mdx_known_fields(self):
        model = self._load('sample.mdx')
        self.assertEqual(model.name, 'SampleModel')
        self.assertEqual(len(model.sequences), 1)
        self.assertEqual(model.sequences[0]['name'], 'Stand')

    def test_mdl_and_mdx_agree(self):
        mdl_data = self._load('sample.mdl').export_data()
        mdx_data = self._load('sample.mdx').export_data()
        self.assertEqual(mdl_data['name'], mdx_data['name'])
        self.assertEqual(mdl_data['sequences'], mdx_data['sequences'])

    def test_mdl_round_trip(self):
        model = self._load('sample.mdl')
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'roundtrip.mdl')
            model.write(out)
            reread = ModelFile()
            reread.read(out)
            self.assertEqual(reread.export_data()['name'], model.export_data()['name'])
            self.assertEqual(reread.export_data()['sequences'], model.export_data()['sequences'])

    def test_mdx_round_trip_is_byte_identical(self):
        original = _helpers.read_bytes(_helpers.sample_path('sample.mdx'))
        model = self._load('sample.mdx')
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'roundtrip.mdx')
            model.write(out)
            self.assertEqual(_helpers.read_bytes(out), original)


class TestBonesAndMultiGroupGeosets(unittest.TestCase):
    """Regression coverage for two real bugs found during a capability audit
    (see TODO.md): mdl_io.py's text writer dropped BillboardedLockX/Y/Z and
    CameraAnchored node flags (only Billboarded survived), and collapsed a
    geoset's multiple face groups into one on write (and, worse, on read too
    - a real multi-Triangles-block .mdl file lost every group but the last)."""

    def _build_model(self):
        model = empty_model()
        model['name'] = 'FlagTest'
        model['bones'] = [{
            'node': {'name': 'Bone1', 'objectId': 0, 'parentId': 0xFFFFFFFF,
                     'flags': 0x1f8, 'tracks': {}},
            'geosetId': 0xFFFFFFFF, 'geosetAnimationId': 0xFFFFFFFF,
        }]
        model['geosets'] = [{
            'vertices': [0, 0, 0, 1, 0, 0, 0, 1, 0, 1, 1, 0, 0, 0, 1, 1, 0, 1],
            'normals': [0, 0, 1] * 6,
            'uvSets': [[0, 0, 1, 0, 0, 1, 1, 1, 0, 0, 1, 0]],
            'vertexGroups': [0, 0, 0, 0, 0, 0],
            'faces': [0, 1, 2, 3, 4, 5],
            'faceGroups': [3, 3],
            'faceTypeGroups': [4, 4],
            'matrixGroups': [1], 'matrixIndices': [0],
            'materialId': 0,
            'extent': {'boundsRadius': 1.0, 'minimum': [0, 0, 0], 'maximum': [1, 1, 1]},
        }]
        return model

    def test_mdl_preserves_all_bone_flag_bits(self):
        model = self._build_model()
        reread = load_mdl(save_mdl(model))
        self.assertEqual(reread['bones'][0]['node']['flags'], 0x1f8)

    def test_mdx_preserves_all_bone_flag_bits(self):
        model = self._build_model()
        reread = load_mdx(save_mdx(model))
        self.assertEqual(reread['bones'][0]['node']['flags'], 0x1f8)

    def test_mdl_preserves_multiple_face_groups(self):
        model = self._build_model()
        reread = load_mdl(save_mdl(model))
        self.assertEqual(reread['geosets'][0]['faceGroups'], [3, 3])
        self.assertEqual(reread['geosets'][0]['faces'], [0, 1, 2, 3, 4, 5])

    def test_mdx_preserves_multiple_face_groups(self):
        model = self._build_model()
        reread = load_mdx(save_mdx(model))
        self.assertEqual(reread['geosets'][0]['faceGroups'], [3, 3])
        self.assertEqual(reread['geosets'][0]['faces'], [0, 1, 2, 3, 4, 5])


def _chunks(data):
    import struct
    out, pos = [], 4
    while pos + 8 <= len(data):
        size = struct.unpack('<I', data[pos + 4:pos + 8])[0]
        out.append((data[pos:pos + 4], data[pos + 8:pos + 8 + size]))
        pos += 8 + size
    return out


def _join(chunks):
    import struct
    return b'MDLX' + b''.join(tag + struct.pack('<I', len(body)) + body for tag, body in chunks)


def _node(name, object_id):
    return {'name': name, 'objectId': object_id, 'parentId': 0xFFFFFFFF, 'flags': 0,
            'tracks': {}}


def _track(*values):
    return {'interpolationType': 1, 'globalSequenceId': 0xFFFFFFFF,
            'keys': [{'frame': i * 100, 'value': v} for i, v in enumerate(values)]}


class TestByteExactRewrites(unittest.TestCase):
    """An unedited model writes back to its own bytes. Each case here broke
    that for real files: the game's 15,090 models and 4,780 from local maps
    (19,870 in all) read and rewrite exactly; before these fixes 1,657 of
    3,756 distinct map models did not, some of them losing data."""

    def assertExact(self, data):
        self.assertEqual(save_mdx(load_mdx(data)), data)

    def test_chunk_order_and_empty_chunks_are_kept(self):
        model = empty_model()
        model['globalSequences'] = [1000]
        model['pivotPoints'] = [[0.0, 0.0, 0.0]]
        model['cameras'] = [{'name': 'Cam', 'position': [0.0] * 3, 'fieldOfView': 0.9,
                             'farClippingPlane': 1000.0, 'nearClippingPlane': 8.0,
                             'targetPosition': [1.0, 0.0, 0.0], 'tracks': {}}]
        model['eventObjects'] = [{'node': _node('SNDxHERO', 0), 'globalSequenceId': 0xFFFFFFFF,
                                  'tracks': [10]}]
        data = save_mdx(model)
        chunks = _chunks(data)
        self.assertGreater(len(chunks), 4)
        # another tool's order, plus an empty PREM chunk (seen in real files)
        reordered = chunks[:2] + chunks[2:][::-1] + [(b'PREM', b'')]
        self.assertExact(_join(reordered))
        # a model built in code still gets the default order
        model = load_mdx(data)
        del model['chunkOrder']
        self.assertEqual([t for t, _ in _chunks(save_mdx(model))], [t for t, _ in chunks])

    def test_light_shadow_intensity(self):
        for version, shadow in ((1000, None), (1000, 0.4), (1200, 0.4)):
            with self.subTest(version=version, shadow=shadow):
                light = {'node': _node('Omni01', 0), 'type': 0, 'attenuationStart': 80.0,
                         'attenuationEnd': 200.0, 'color': [1.0, 1.0, 1.0], 'intensity': 8.0,
                         'ambientColor': [1.0, 1.0, 1.0], 'ambientIntensity': 0.0,
                         'tracks': {'KLAV': _track(1.0, 0.0)}}
                if shadow is not None:
                    light['shadowIntensity'] = shadow
                model = empty_model()
                model['version'] = version
                model['lights'] = [light]
                data = save_mdx(model)
                read = load_mdx(data)['lights'][0]
                # the visibility track used to be lost behind the float
                self.assertIn('KLAV', read['tracks'])
                self.assertEqual('shadowIntensity' in read, shadow is not None)
                self.assertExact(data)

    def test_camera_size_high_byte_and_cinematic_tracks(self):
        import struct
        model = empty_model()
        model['version'] = 1800
        model['cameras'] = [
            {'name': f'CAM_{i}', 'position': [0.0, 0.0, 0.0], 'fieldOfView': 0.9,
             'farClippingPlane': 10000.0, 'nearClippingPlane': 8.0,
             'targetPosition': [1.0, 0.0, 0.0],
             'tracks': {'KCRL': _track(0.0, 1.0), 'IDUF': _track(509.9),
                        'ELAF': _track(35.0), 'PTSF': _track(2.8)}}
            for i in range(2)]
        data = save_mdx(model)
        chunks = _chunks(data)
        index = [t for t, _ in chunks].index(b'CAMS')
        body = bytearray(chunks[index][1])
        # the game's cinematic cameras have 0x03 in each size's high byte
        first = struct.unpack('<I', body[:4])[0]
        body[3] = 0x03
        body[first + 3] = 0x03
        chunks[index] = (b'CAMS', bytes(body))
        patched = _join(chunks)
        cameras = load_mdx(patched)['cameras']
        self.assertEqual([c['name'] for c in cameras], ['CAM_0', 'CAM_1'])
        self.assertEqual(sorted(cameras[1]['tracks']), ['ELAF', 'IDUF', 'KCRL', 'PTSF'])
        self.assertExact(patched)

    def test_skin_count_unit_is_kept(self):
        vertex_count = 3
        skin = [0] * (vertex_count * 16)
        for version, unit in ((1000, 1), (1000, 2), (1800, 2)):
            with self.subTest(version=version, unit=unit):
                model = empty_model()
                model['version'] = version
                model['geosets'] = [{
                    'vertices': [0.0] * (vertex_count * 3), 'normals': [0.0] * (vertex_count * 3),
                    'faceTypeGroups': [4], 'faceGroups': [3], 'faces': [0, 1, 2],
                    'vertexGroups': [0] * vertex_count, 'matrixGroups': [1],
                    'matrixIndices': [0], 'materialId': 0, 'selectionGroup': 0,
                    'selectionFlags': 0, 'levelOfDetail': 0, 'name': 'geo',
                    'extent': {'bounds': 0.0, 'minimum': [0.0] * 3, 'maximum': [0.0] * 3},
                    'sequenceExtents': [], 'skin': skin, 'skinCountUnit': unit,
                    'uvSets': [[0.0] * (vertex_count * 2)]}]
                data = save_mdx(model)
                geoset = load_mdx(data)['geosets'][0]
                self.assertEqual(geoset['skinCountUnit'], unit)
                self.assertEqual(len(geoset['skin']), len(skin))
                self.assertExact(data)

    def test_short_collision_shape_is_kept(self):
        import struct
        # one exporter writes a type-3 shape (needs 28 bytes) with 8
        node = bytearray(96)
        node[0:4] = struct.pack('<I', 96)
        node[4:13] = b'Plane_Col'
        node[84:96] = struct.pack('<IiI', 1, 0, 0x2000)
        clid = bytes(node) + struct.pack('<I', 3) + struct.pack('<2f', 100.0, 100.0)
        model = empty_model()
        chunks = _chunks(save_mdx(model)) + [(b'CLID', clid)]
        data = _join(chunks)
        shape = load_mdx(data)['collisionShapes'][0]
        self.assertEqual(shape['type'], 3)
        self.assertIn('unparsedTail', shape)
        self.assertExact(data)


if __name__ == '__main__':
    unittest.main()


class TestReforgedMdxFields(unittest.TestCase):
    """Fields that only appear in Reforged-era (version > 800) models.

    All three bugs covered here were found by pointing the new CASC reader at
    the retail game's own 14,984 models - nothing had ever fed a v1800 file to
    this parser before, so they sat unnoticed. Each is pinned here with a
    synthetic model so the suite catches a regression without needing a game
    install; the real-install figures are in TODO.md.
    """

    def _round_trip(self, model):
        data = save_mdx(model)
        return load_mdx(data)

    def test_material_shader_is_written_for_versions_900_and_1000(self):
        # The 80-byte shader string exists in v900 (the Reforged beta format)
        # and is gone again by v1200. Measured on real models: in a
        # version-1000 model LAYS sits 92 bytes into the material - 12 bytes
        # of size, priorityPlane and flags, plus the 80-byte shader - while
        # in version 1200 and in retail's version-1800 models it sits at 12.
        # Reading it whenever version > 800 eats 80 bytes of layer data;
        # reading it for 900 alone cost 48 of the models sampled from the
        # benchmark corpus.
        for version, expect_shader in ((900, True), (1000, True), (1200, False), (1800, False)):
            with self.subTest(version=version):
                model = empty_model()
                model['version'] = version
                model['materials'] = [{
                    'priorityPlane': 0, 'flags': 0, 'shader': 'Shader_HD',
                    'layers': [{
                        'filterMode': 0, 'shadingFlags': 0, 'textureId': 0,
                        'textureAnimationId': 0xFFFFFFFF, 'coordId': 0,
                        'alpha': 1.0, 'tracks': {},
                    }],
                }]
                result = self._round_trip(model)
                material = result['materials'][0]
                self.assertEqual(len(material['layers']), 1)
                if expect_shader:
                    self.assertEqual(material['shader'], 'Shader_HD')
                else:
                    self.assertNotIn('shader', material)

    def test_geoset_skin_count_is_influences_not_bytes(self):
        # SKIN's count is a number of bone influences, each contributing two
        # bytes (index + weight): 8 indices then 8 weights per vertex. Reading
        # `count` bytes consumed exactly half the chunk and left the stream
        # mid-data, which is why every cinematic model died on "Expected UVAS".
        vertex_count = 3
        skin = []
        for i in range(vertex_count):
            skin += [i, 0, 0, 0, 0, 0, 0, 0]      # 8 bone indices
            skin += [255, 0, 0, 0, 0, 0, 0, 0]    # 8 weights
        self.assertEqual(len(skin), vertex_count * 16)

        model = empty_model()
        model['version'] = 1800
        model['geosets'] = [{
            'vertices': [0.0] * (vertex_count * 3),
            'normals': [0.0] * (vertex_count * 3),
            'faceTypeGroups': [4], 'faceGroups': [3], 'faces': [0, 1, 2],
            'vertexGroups': [0] * vertex_count,
            'matrixGroups': [1], 'matrixIndices': [0],
            'materialId': 0, 'selectionGroup': 0, 'selectionFlags': 0,
            'levelOfDetail': 0, 'name': 'geo',
            'extent': {'bounds': 0.0, 'minimum': [0.0] * 3, 'maximum': [0.0] * 3},
            'sequenceExtents': [],
            'skin': skin,
            'uvSets': [[0.0] * (vertex_count * 2)],
        }]

        result = self._round_trip(model)
        geoset = result['geosets'][0]
        # The whole payload must survive, and the UV set after it must still
        # be found - that is the part the old reader could not reach.
        self.assertEqual(list(geoset['skin']), skin)
        self.assertEqual(len(geoset['uvSets']), 1)
        self.assertEqual(len(geoset['uvSets'][0]), vertex_count * 2)

    def test_face_effects_entries_are_340_bytes_each(self):
        # An entry is an 80-byte target plus a 260-byte path. The reader
        # divided the chunk size by 380, so entries were silently dropped -
        # a real 5440-byte chunk (16 entries) read back as 14, and rewriting
        # those 14 produced a chunk that read back as 12.
        model = empty_model()
        model['version'] = 1800
        model['faceEffects'] = [
            {'target': 'Node', 'path': f'Units/Human/Unit{i}/Unit{i}.facefx'}
            for i in range(5)
        ]
        result = self._round_trip(model)
        self.assertEqual(len(result['faceEffects']), 5)
        self.assertEqual(result['faceEffects'][3]['target'], 'Node')
        self.assertEqual(result['faceEffects'][3]['path'],
                         'Units/Human/Unit3/Unit3.facefx')

        # And the count must survive a second trip - the old divisor made each
        # rewrite lose more entries than the last.
        again = self._round_trip(result)
        self.assertEqual(len(again['faceEffects']), 5)


class TestCommentMarkersInStrings(unittest.TestCase):
    """The tokenizer cut each line at `//` before looking at quotes, so a
    string holding a URL lost its closing quote and the parser read on into
    the next block ("Unexpected end of MDL"). A real map's model has the
    attachment path "THIS MODEL WAS RIPPED BY INICO. PM? (http://...)"."""

    PATH = 'RIPPED BY SOMEONE (http://example.org/u1)'

    def test_tokens(self):
        from wc3files.mdl.mdl_io import MdlTokenizer
        tokens = MdlTokenizer('Path "see http://x.y/z",\nAttachmentID 8, // a comment\n')._tokens
        self.assertEqual(tokens, ['Path', '"see http://x.y/z"', ',', 'AttachmentID', '8', ','])

    def test_an_attachment_path_with_a_url(self):
        with open(_helpers.sample_path('sample.mdl'), encoding='utf-8') as handle:
            text = handle.read()
        text += ('Attachment "README" {\n\tObjectId 9,\n\tAttachmentID 0,\n'
                 '\tPath "' + self.PATH + '",\n}\n')
        model = load_mdl(text)
        self.assertEqual(model['attachments'][0]['path'], self.PATH)
        again = load_mdl(save_mdl(model))
        self.assertEqual(again['attachments'][0]['path'], self.PATH)
        self.assertEqual(save_mdl(again), save_mdl(model))


class TestNanAndInfinityInMdl(unittest.TestCase):
    """Some real models carry a NaN or infinite float (16 in 10 corpus maps).
    save_mdl writes them as nan and inf, and load_mdl then failed on its own
    output: "invalid literal for int() with base 10: 'nan'"."""

    def test_they_read_back(self):
        import math
        with open(_helpers.sample_path('sample.mdx'), 'rb') as handle:
            model = load_mdx(handle.read())
        model['extent']['minimum'] = [float('-inf'), 0.0, 1.5]
        model['extent']['maximum'] = [float('inf'), float('nan'), 2.0]
        text = save_mdl(model)
        again = load_mdl(text)
        self.assertEqual(again['extent']['minimum'], [float('-inf'), 0.0, 1.5])
        self.assertEqual(again['extent']['maximum'][0], float('inf'))
        self.assertTrue(math.isnan(again['extent']['maximum'][1]))
        self.assertEqual(save_mdl(again), text)
        # An infinity is kept exactly in the binary model too.
        self.assertEqual(load_mdx(save_mdx(again))['extent']['maximum'][0], float('inf'))


class TestMdlFloatPrecision(unittest.TestCase):
    """MDL wrote floats with 7 significant digits. A float32 needs up to 9,
    so MDX -> MDL -> MDX changed almost every real model (263.29132 came
    back as 263.29129)."""

    def test_mdx_through_mdl_is_exact(self):
        import struct
        f32 = lambda x: struct.unpack('<f', struct.pack('<f', x))[0]
        with open(_helpers.sample_path('sample.mdx'), 'rb') as handle:
            model = load_mdx(handle.read())
        model['extent']['minimum'] = [f32(-261.061279296875), f32(-277.02838134765625),
                                      f32(-0.003250477835536003)]
        model['extent']['maximum'] = [f32(263.29132080078125), f32(18.17574691772461),
                                      f32(382.4608459472656)]
        model['extent']['boundsRadius'] = f32(0.1)
        original = save_mdx(model)
        self.assertEqual(save_mdx(load_mdl(save_mdl(model))), original)

    def test_short_values_print_as_before(self):
        from wc3files.mdl.mdl_io import _fmt_num
        self.assertEqual(_fmt_num(0.5), '0.5')
        self.assertEqual(_fmt_num(0.341176), '0.341176')
        self.assertEqual(_fmt_num(3.0), '3')


class TestMdlLights(unittest.TestCase):
    """Lights as Reforged's own MDL files write them. The reader read
    `static AttenuationStart 80` as 0 and an animated `Intensity 6 { ... }`
    as a static 6, and the writer wrote only static values, so a light's
    animation was lost both ways."""

    LIGHT = (
        'Light "Key_Light" {\n'
        '\tDirectional,\n'
        '\tstatic AttenuationStart 80,\n'
        '\tstatic AttenuationEnd 200,\n'
        '\tIntensity 3 {\n\t\tLinear,\n\t\t0: 0.7,\n\t\t500: 0.75,\n\t\t1000: 0.9,\n\t}\n'
        '\tColor 2 {\n\t\tLinear,\n\t\t0: { 0.1, 0.2, 0.3 },\n\t\t1000: { 0.4, 0.5, 0.6 },\n\t}\n'
        '\tstatic AmbIntensity 0.5,\n'
        '\tstatic AmbColor { 1, 1, 1 },\n'
        '}\n')

    def model(self):
        with open(_helpers.sample_path('sample.mdl'), encoding='utf-8') as handle:
            return load_mdl(handle.read() + self.LIGHT)

    def test_a_reforged_light_reads(self):
        light = self.model()['lights'][0]
        self.assertEqual(light['type'], 1)
        self.assertEqual((light['attenuationStart'], light['attenuationEnd']), (80.0, 200.0))
        self.assertEqual(light['ambientIntensity'], 0.5)
        self.assertEqual([key['value'] for key in light['tracks']['KLAI']['keys']], [0.7, 0.75, 0.9])
        self.assertEqual(len(light['tracks']['KLAC']['keys']), 2)

    def test_it_survives_mdl_and_mdx(self):
        model = self.model()
        text = save_mdl(model)
        again = load_mdl(text)
        self.assertEqual(again['lights'][0]['type'], 1)
        self.assertEqual(set(again['lights'][0]['tracks']), {'KLAI', 'KLAC'})
        self.assertEqual(save_mdl(again), text)
        binary = save_mdx(again)
        self.assertEqual(save_mdx(load_mdl(save_mdl(load_mdx(binary)))), binary)


class TestMdlKeepsMdxData(unittest.TestCase):
    """Data an MDX model has that MDL text lost on the way through it
    (#110). Each test adds one object to the sample model and checks that
    MDX -> MDL -> MDX gives the same bytes."""

    def model(self, text):
        with open(_helpers.sample_path('sample.mdl'), encoding='utf-8') as handle:
            return load_mdl(handle.read() + text)

    def assertSurvives(self, model):
        binary = save_mdx(model)
        self.assertEqual(save_mdx(load_mdl(save_mdl(load_mdx(binary)))), binary)

    def test_attachment_visibility(self):
        model = self.model(
            'Attachment "Origin Ref" {\n'
            '\tObjectId 5,\n'
            '\tAttachmentID 0,\n'
            '\tVisibility 2 {\n\t\tDontInterp,\n\t\t0: 1,\n\t\t500: 0,\n\t}\n'
            '}\n')
        keys = model['attachments'][0]['tracks']['KATV']['keys']
        self.assertEqual([(key['frame'], key['value']) for key in keys], [(0, 1.0), (500, 0.0)])
        self.assertSurvives(model)

    def test_particle_emitter2_flags(self):
        model = self.model(
            'ParticleEmitter2 "Glow" {\n'
            '\tObjectId 5,\n'
            '\tUnshaded,\n\tSortPrimsFarZ,\n\tLineEmitter,\n'
            '\tUnfogged,\n\tModelSpace,\n\tXYQuad,\n'
            '\tstatic Speed 10,\n'
            '}\n')
        flags = model['particleEmitters2'][0]['node']['flags']
        self.assertEqual(flags, 0x1000 | 0x8000 | 0x10000 | 0x20000 | 0x40000 | 0x80000 | 0x100000)
        self.assertSurvives(model)
        model['particleEmitters2'][0]['node']['flags'] = 0x1000 | 0x40000
        self.assertEqual(load_mdl(save_mdl(model))['particleEmitters2'][0]['node']['flags'],
                         0x1000 | 0x40000)

    def test_particle_emitter_flags(self):
        model = self.model(
            'ParticleEmitter "Smoke" {\n'
            '\tObjectId 5,\n'
            '\tEmitterUsesMDL,\n'
            '\tPath "Abilities\\\\Weapons\\\\Smoke.mdl",\n'
            '}\n')
        self.assertEqual(model['particleEmitters'][0]['node']['flags'], 0x1000 | 0x8000)
        self.assertSurvives(model)
        model['particleEmitters'][0]['node']['flags'] = 0x1000 | 0x10000
        self.assertEqual(load_mdl(save_mdl(model))['particleEmitters'][0]['node']['flags'],
                         0x1000 | 0x10000)

    def test_geoset_animation_flags_and_colour(self):
        model = self.model(
            'GeosetAnim {\n'
            '\tDropShadow,\n'
            '\tstatic Alpha 0.5,\n'
            '\tstatic Color { 1, 0.5, 0 },\n'
            '\tGeosetId 0,\n'
            '}\n')
        anim = model['geosetAnimations'][-1]
        self.assertEqual((anim['flags'], anim['color']), (3, [1.0, 0.5, 0.0]))
        self.assertSurvives(model)
        # The colour flag alone, as on most real models: the colour was
        # written only when bit 1 (DropShadow) was set.
        anim['flags'] = 2
        again = load_mdl(save_mdl(model))['geosetAnimations'][-1]
        self.assertEqual((again['flags'], again['color']), (2, [1.0, 0.5, 0.0]))
        self.assertSurvives(model)

    def test_geoset_animation_colour_without_its_flag(self):
        """A colour other than white without bit 2 was left out and came back
        white, and a Color track came back with the bit set (#441)."""
        model = self.model(
            'GeosetAnim {\n\tstatic Color { 1, 0.5, 0 },\n\tGeosetId 0,\n}\n'
            'GeosetAnim {\n\tColor 1 {\n\t\tLinear,\n\t\t0: { 1, 0, 0 },\n\t}\n\tGeosetId 0,\n}\n')
        static, track = model['geosetAnimations'][-2:]
        static['flags'] = track['flags'] = 0
        text = save_mdl(model)
        self.assertEqual(text.count('\t// wc3files: Flags 0,\n'), 2)
        again = load_mdl(text)['geosetAnimations'][-2:]
        self.assertEqual([(anim['flags'], anim['color']) for anim in again],
                         [(0, [1.0, 0.5, 0.0]), (0, [1.0, 1.0, 1.0])])
        self.assertSurvives(model)
        # white without the bit is not written, and needs no flags
        static['color'] = [1.0, 1.0, 1.0]
        del track['tracks']['KGAC']
        self.assertNotIn('Flags 0', save_mdl(model))
        self.assertSurvives(model)

    def test_geoset_animation_unnamed_flags(self):
        model = self.model('GeosetAnim {\n\tstatic Color { 1, 1, 0 },\n\tGeosetId 0,\n}\n')
        model['geosetAnimations'][-1]['flags'] = 26
        text = save_mdl(model)
        self.assertIn('\t// wc3files: UnnamedFlags 24,\n', text)
        self.assertEqual(load_mdl(text)['geosetAnimations'][-1]['flags'], 26)
        self.assertSurvives(model)

    GEOSET = (
        'Geoset {\n'
        '\tVertices 3 {\n\t\t{ 0, 0, 0 },\n\t\t{ 1, 0, 0 },\n\t\t{ 0, 1, 0 },\n\t}\n'
        '\tNormals 3 {\n\t\t{ 0, 0, 1 },\n\t\t{ 0, 0, 1 },\n\t\t{ 0, 0, 1 },\n\t}\n'
        '\tTVertices 3 {\n\t\t{ 0, 0 },\n\t\t{ 1, 0 },\n\t\t{ 0, 1 },\n\t}\n'
        '\tVertexGroup {\n\t\t0,\n\t\t0,\n\t\t0,\n\t}\n'
        '\tFaces 1 3 {\n\t\tTriangles {\n\t\t\t{ 0, 1, 2 },\n\t\t}\n\t}\n'
        '\tGroups 1 1 {\n\t\tMatrices { 0 },\n\t}\n'
        '\tMaterialID 0,\n'
        '\tSelectionGroup 0,\n'
        '}\n')

    def test_geoset_selection_flags(self):
        model = self.model(self.GEOSET)
        model['geosets'][0]['selectionFlags'] = 4
        self.assertIn('\tUnselectable,\n', save_mdl(model))
        self.assertSurvives(model)
        model['geosets'][0]['selectionFlags'] = 4 | 0x20
        self.assertEqual(load_mdl(save_mdl(model))['geosets'][0]['selectionFlags'], 0x24)

    def test_geoset_level_of_detail_and_name(self):
        model = self.model(self.GEOSET)
        model['version'] = 1000
        model['geosets'][0].update(levelOfDetail=2, name='Body LOD2')
        again = load_mdl(save_mdl(model))['geosets'][0]
        self.assertEqual((again['levelOfDetail'], again['name']), (2, 'Body LOD2'))
        binary = save_mdx(model)
        self.assertEqual(load_mdx(binary)['geosets'][0]['name'], 'Body LOD2')

    def test_texture_animations(self):
        model = self.model(
            'TextureAnims 2 {\n'
            '\tTVertexAnim {\n'
            '\t\tTranslation 2 {\n\t\t\tLinear,\n\t\t\t0: { 0, 0, 0 },\n\t\t\t1000: { 1, 0, 0 },\n\t\t}\n'
            '\t}\n'
            '\tTVertexAnim {\n'
            '\t\tScaling 1 {\n\t\t\tDontInterp,\n\t\t\t0: { 2, 2, 1 },\n\t\t}\n'
            '\t\tRotation 1 {\n\t\t\tLinear,\n\t\t\t0: { 0, 0, 0, 1 },\n\t\t}\n'
            '\t}\n'
            '}\n')
        anims = model['textureAnimations']
        self.assertEqual([list(anim['tracks']) for anim in anims], [['KTAT'], ['KTAS', 'KTAR']])
        self.assertSurvives(model)

    def test_camera_tracks(self):
        model = self.model(
            'Camera "Portrait" {\n'
            '\tPosition { 100, 0, 50 },\n'
            '\tTranslation 2 {\n\t\tLinear,\n\t\t0: { 0, 0, 0 },\n\t\t1000: { 10, 0, 0 },\n\t}\n'
            '\tRotation 2 {\n\t\tLinear,\n\t\t0: 0,\n\t\t1000: 0.5,\n\t}\n'
            '\tFieldOfView 0.7,\n'
            '\tFarClip 1000,\n'
            '\tNearClip 8,\n'
            '\tTarget {\n'
            '\t\tPosition { 0, 0, 50 },\n'
            '\t\tTranslation 1 {\n\t\t\tLinear,\n\t\t\t0: { 0, 0, 5 },\n\t\t}\n'
            '\t}\n'
            '}\n')
        camera = model['cameras'][0]
        self.assertEqual(set(camera['tracks']), {'KCTR', 'KCRL', 'KTTR'})
        self.assertEqual(camera['targetPosition'], [0.0, 0.0, 50.0])
        self.assertSurvives(model)

    def test_material_fields_of_version_900_and_later(self):
        model = self.model(
            'Textures 1 {\n\tBitmap {\n\t\tImage "Textures\\\\Hero.blp",\n\t}\n}\n'
            'Materials 1 {\n'
            '\tMaterial {\n'
            '\t\tTwoSided,\n\t\tSortPrimsNearZ,\n'
            '\t\tShader "Shader_SD_FixedFunction",\n'
            '\t\tLayer {\n'
            '\t\t\tFilterMode Blend,\n'
            '\t\t\tUnlit,\n'
            '\t\t\tstatic TextureID 0,\n'
            '\t\t\tstatic EmissiveGain 0.5,\n'
            '\t\t\tstatic FresnelColor { 1, 0, 0 },\n'
            '\t\t\tFresnelOpacity 2 {\n\t\t\t\tLinear,\n\t\t\t\t0: 0,\n\t\t\t\t100: 1,\n\t\t\t}\n'
            '\t\t\tstatic FresnelTeamColor 0.25,\n'
            '\t\t}\n'
            '\t}\n'
            '}\n')
        model['version'] = 1000
        material = model['materials'][0]
        layer = material['layers'][0]
        self.assertEqual((material['flags'], material['shader']), (0x2 | 0x8, 'Shader_SD_FixedFunction'))
        self.assertEqual(layer['shadingFlags'], 0x100)
        self.assertEqual((layer['emissiveGain'], layer['fresnelColor'], layer['fresnelTeamColor']),
                         (0.5, [1.0, 0.0, 0.0], 0.25))
        self.assertEqual(set(layer['tracks']), {'KFCA'})
        self.assertSurvives(model)

    def test_chunk_order(self):
        model = self.model(
            'EventObject "SNDxFOOT" {\n\tObjectId 5,\n\tEventTrack 1 {\n\t\t100,\n\t}\n}\n'
            'Camera "Portrait" {\n\tPosition { 1, 2, 3 },\n\tFieldOfView 0.7,\n'
            '\tFarClip 1000,\n\tNearClip 8,\n\tTarget {\n\t\tPosition { 0, 0, 0 },\n\t}\n}\n')
        order = load_mdx(save_mdx(model))['chunkOrder']
        # The camera before the event object, and an empty PREM, as some
        # tools write them.
        order.remove('CAMS')
        order.insert(order.index('EVTS'), 'CAMS')
        order.insert(order.index('CAMS'), 'PREM')
        model['chunkOrder'] = order
        self.assertEqual(load_mdx(save_mdx(model))['chunkOrder'], order)
        self.assertIn(f'\t// wc3files: ChunkOrder {" ".join(order)},\n', save_mdl(model))
        self.assertSurvives(model)

    HD_LAYER = (
        'Materials 1 {\n'
        '\tMaterial {\n'
        '\t\tLayer {\n'
        '\t\t\tFilterMode None,\n'
        '\t\t\tShaderTypeId 1,\n'
        '\t\t\tstatic TextureID 3,\n'
        '\t\t\tstatic NormalTextureID 4,\n'
        '\t\t\tstatic ORMTextureID 5,\n'
        '\t\t\tstatic EmissiveTextureID 6,\n'
        '\t\t\tstatic TeamColorTextureID 7,\n'
        '\t\t\tstatic ReflectionsTextureID 8,\n'
        '\t\t}\n'
        '\t}\n'
        '}\n')

    def hd_model(self, text):
        with open(_helpers.sample_path('sample.mdl'), encoding='utf-8') as handle:
            sample = handle.read().replace('FormatVersion 800', 'FormatVersion 1100')
        return load_mdl(sample + text)

    def test_hd_layer_texture_list(self):
        # As Retera's Model Studio writes an HD layer of version 1100.
        model = self.hd_model(self.HD_LAYER)
        layer = model['materials'][0]['layers'][0]
        self.assertEqual(layer['hd'], 1)
        self.assertEqual([(entry['textureId'], entry['slot']) for entry in layer['textures']],
                         [(3, 0), (4, 1), (5, 2), (6, 3), (7, 4), (8, 5)])
        self.assertEqual(layer['textureId'], 3)
        self.assertSurvives(model)
        # The game's HD layers have 0 in their own texture field.
        layer['textureId'] = 0
        self.assertIn('// wc3files: LayerTextureID 0,', save_mdl(model))
        self.assertSurvives(model)

    def test_hd_layer_animated_texture(self):
        model = self.hd_model(self.HD_LAYER)
        layer = model['materials'][0]['layers'][0]
        # An animated normal map stores slot 0, as in the game's own models;
        # its position in the list gives its type.
        layer['textures'][1]['slot'] = 0
        layer['textures'][1]['tracks'] = {'KMTF': {
            'interpolationType': 0, 'globalSequenceId': 0xFFFFFFFF,
            'keys': [{'frame': 0, 'value': 4}, {'frame': 100, 'value': 9}]}}
        text = save_mdl(model)
        self.assertIn('\t\t\tNormalTextureID 2 {', text)
        self.assertIn('// wc3files: NormalTextureSlot 0,', text)
        again = load_mdl(text)['materials'][0]['layers'][0]['textures'][1]
        self.assertEqual((again['slot'], len(again['tracks']['KMTF']['keys'])), (0, 2))
        self.assertSurvives(model)

    def test_hd_geoset_tangents_and_skin(self):
        model = self.hd_model(self.GEOSET)
        geoset = model['geosets'][0]
        self.assertNotIn('tangents', geoset)
        geoset['tangents'] = [1.0, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0, -1.0, 0.0, 0.0, 1.0, 1.0]
        geoset['skin'] = [0, 1, 0, 0, 200, 55, 0, 0] * 3
        text = save_mdl(model)
        self.assertIn('\tTangents 3 {\n', text)
        self.assertIn('\tSkinWeights 3 {\n\t\t0, 1, 0, 0, 200, 55, 0, 0,\n', text)
        again = load_mdl(text)['geosets'][0]
        self.assertEqual((again['tangents'], again['skin']), (geoset['tangents'], geoset['skin']))
        self.assertSurvives(model)

    def test_skin_count_unit(self):
        # Version 1200 models of the corpus count the skin in bytes, the
        # game's version 1800 models in pairs of bytes; a unit that is not
        # the version's default is kept in a comment.
        model = self.hd_model(self.GEOSET)
        geoset = model['geosets'][0]
        geoset.update(tangents=[0.0, 0.0, 1.0, 1.0] * 3, skin=[0, 0, 0, 0, 255, 0, 0, 0] * 3)
        for version, unit, comment in ((1200, 1, False), (1800, 2, False), (1800, 1, True)):
            model['version'] = version
            geoset['skinCountUnit'] = unit
            self.assertEqual('// wc3files: SkinCountUnit' in save_mdl(model), comment)
            self.assertSurvives(model)

    def test_bind_pose(self):
        model = self.hd_model(
            'BindPose {\n'
            '\tMatrices 2 {\n'
            '\t\t{ 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0 },\n'
            '\t\t{ 1, 0, 0, 0, 1, 0, 0, 0, 1, 10.5, -2, 30 },\n'
            '\t}\n'
            '}\n')
        self.assertEqual(model['bindPose'][1][9:], [10.5, -2.0, 30.0])
        self.assertEqual(len(load_mdx(save_mdx(model))['bindPose']), 2)
        self.assertSurvives(model)

    def test_quotes_in_strings(self):
        # As in a corpus model named `Edit From "...", Edit by Deckai`.
        model = self.model(
            'Textures 1 {\n\tBitmap {\n\t\tImage "Textures\\\\Sign.blp",\n\t}\n}\n')
        model['name'] = 'Edit From "Sign", Edit by Deckai'
        model['textures'][0]['path'] = 'Textures\\"Sign".blp'
        again = load_mdl(save_mdl(model))
        self.assertEqual((again['name'], again['textures'][0]['path']),
                         ('Edit From "Sign", Edit by Deckai', 'Textures\\"Sign".blp'))
        self.assertSurvives(model)

    def test_a_lone_backslash_in_a_path(self):
        # Real MDL files write paths with one backslash.
        model = self.model('Textures 1 {\n\tBitmap {\n\t\tImage "Textures\\Sign.blp",\n\t}\n}\n')
        self.assertEqual(model['textures'][0]['path'], 'Textures\\Sign.blp')

    def test_popcorn_emitter(self):
        model = self.hd_model(
            'ParticleEmitterPopcorn "Fire" {\n'
            '\tObjectId 5,\n'
            '\tUnshaded,\n\tUnfogged,\n'
            '\tstatic LifeSpan 1.5,\n'
            '\tEmissionRate 2 {\n\t\tLinear,\n\t\t0: 10,\n\t\t500: 0,\n\t}\n'
            '\tstatic Speed 3,\n'
            '\tstatic Color { 1, 0.5, 0 },\n'
            '\tstatic Alpha 0.75,\n'
            '\tVisibility 1 {\n\t\tDontInterp,\n\t\t0: 1,\n\t}\n'
            '\tReplaceableId 1,\n'
            '\tPath "Effects\\\\Fire.pkfx",\n'
            '\tAnimVisibilityGuide "stand=on, death=off",\n'
            '}\n')
        emitter = model['particleEmittersPopcorn'][0]
        self.assertEqual(emitter['node']['flags'], 0x8000 | 0x40000)
        self.assertEqual((emitter['lifeSpan'], emitter['color']), (1.5, [1.0, 0.5, 0.0, 0.75]))
        self.assertEqual(set(emitter['tracks']), {'KPPE', 'KPPV'})
        self.assertEqual((emitter['path'], emitter['flags']), ('Effects\\Fire.pkfx', 'stand=on, death=off'))
        self.assertSurvives(model)
        # A node bit with no MDL name, as a game model may have.
        emitter['node']['flags'] |= 0x1000
        self.assertIn('// wc3files: UnnamedFlags 4096,', save_mdl(model))
        self.assertSurvives(model)

    def test_face_effects(self):
        model = self.hd_model(
            'FaceFX "Head" {\n\tPath "Units\\\\Human\\\\Arthas\\\\Arthas.facefx",\n}\n'
            'FaceFX "Head_Ingame" {\n\tPath "Units\\\\Human\\\\Arthas\\\\Arthas_ingame.facefx",\n}\n')
        self.assertEqual([effect['target'] for effect in model['faceEffects']], ['Head', 'Head_Ingame'])
        self.assertEqual(model['faceEffects'][0]['path'], 'Units\\Human\\Arthas\\Arthas.facefx')
        self.assertSurvives(model)

    LIGHT_1800 = (
        'Light "Portrait_Key_Light" {\n'
        '\tObjectId 5,\n'
        '\tDirectional,\n'
        '\tShadowCasting,\n'
        '\tstatic AttenuationStart 80,\n'
        '\tstatic AttenuationEnd 200,\n'
        '\tIntensity 2 {\n\t\tLinear,\n\t\t0: 1,\n\t\t500: 0.5,\n\t}\n'
        '\tstatic Color { 1, 0.9, 0.8 },\n'
        '\tstatic AmbIntensity 0,\n'
        '\tstatic AmbColor { 0, 0, 0 },\n'
        '\tstatic ShadowCastingStart 10,\n'
        '\tstatic ShadowCastingEnd 300,\n'
        '\tstatic QuadraticFalloff 0.0005,\n'
        '\tstatic LinearFalloff 0,\n'
        '\tDamping 1 {\n\t\tDontInterp,\n\t\t0: 0.00001,\n\t}\n'
        '\tShadowIntensity 0.4,\n'
        '}\n')

    def test_light_layout_of_version_1800(self):
        # As HiveWE reads it: the shadow-casting flag after the type, the
        # shadow intensity, casting start and end, and the falloff after the
        # ambient intensity. The flag was read as the attenuation start, and
        # 24 bytes were left over on every light of the game's models.
        import struct
        model = self.hd_model(self.LIGHT_1800)
        model['version'] = 1800
        binary = save_mdx(model)
        start = binary.index(b'LITE') + 12
        start += struct.unpack_from('<I', binary, start)[0]  # the node
        fields = struct.unpack_from('<II2f3ff3ff3f3f', binary, start)
        self.assertEqual(fields[:4], (1, 1, 80.0, 200.0))
        self.assertAlmostEqual(fields[12], 0.4, places=6)
        self.assertEqual(fields[13:15], (10.0, 300.0))
        self.assertAlmostEqual(fields[15], 0.0005, places=7)
        light = load_mdx(binary)['lights'][0]
        self.assertEqual((light['shadowCasting'], light['attenuationStart'], light['shadowCastingEnd']),
                         (1, 80.0, 300.0))
        self.assertNotIn('unparsedTail', light)
        self.assertEqual(set(light['tracks']), {'KLAI', 'KLDA'})

    def test_light_fields_of_version_1800_through_mdl(self):
        model = self.hd_model(self.LIGHT_1800)
        model['version'] = 1800
        light = load_mdl(save_mdl(load_mdx(save_mdx(model))))['lights'][0]
        self.assertEqual((light['shadowCasting'], light['shadowCastingStart'], light['shadowCastingEnd'],
                          light['linearFalloff']), (1, 10.0, 300.0, 0.0))
        self.assertEqual(set(light['tracks']), {'KLAI', 'KLDA'})
        self.assertSurvives(model)

    TRACK = ' 2 {\n\t\tLinear,\n\t\t0: %s,\n\t\t500: %s,\n\t}\n'

    def test_particle_emitter2_tracks(self):
        model = self.model(
            'ParticleEmitter2 "Sparks" {\n'
            '\tObjectId 5,\n'
            '\tSpeed' + self.TRACK % (100, 200) +
            '\tstatic Variation 0.5,\n'
            '\tEmissionRate' + self.TRACK % (10, 0) +
            '\tLength' + self.TRACK % (5, 8) +
            '\tVisibility' + self.TRACK % (1, 0) +
            '\tstatic TailLength 2,\n'
            '}\n')
        emitter = model['particleEmitters2'][0]
        self.assertEqual(set(emitter['tracks']), {'KP2S', 'KP2E', 'KP2N', 'KP2V'})
        self.assertEqual((emitter['variation'], emitter['tailLength']), (0.5, 2.0))
        self.assertSurvives(model)

    def test_particle_emitter_tracks(self):
        model = self.model(
            'ParticleEmitter "Smoke" {\n'
            '\tObjectId 5,\n'
            '\tGravity' + self.TRACK % (1, 2) +
            '\tstatic LifeSpan 3,\n'
            '\tVisibility' + self.TRACK % (1, 0) +
            '\tPath "Smoke.mdl",\n'
            '}\n')
        emitter = model['particleEmitters'][0]
        self.assertEqual(set(emitter['tracks']), {'KPEG', 'KPEV'})
        self.assertEqual(emitter['lifespan'], 3.0)
        self.assertSurvives(model)

    def test_ribbon_emitter_tracks(self):
        model = self.model(
            'RibbonEmitter "Trail" {\n'
            '\tObjectId 5,\n'
            '\tstatic HeightAbove 10,\n'
            '\tAlpha' + self.TRACK % (1, 0.5) +
            '\tColor 1 {\n\t\tDontInterp,\n\t\t0: { 0.1, 0.2, 0.3 },\n\t}\n'
            '\tTextureSlot' + self.TRACK % (0, 3) +
            '\tVisibility' + self.TRACK % (1, 0) +
            '\tEmissionRate 20,\n'
            '\tstatic Gravity 4,\n'
            '}\n')
        emitter = model['ribbonEmitters'][0]
        self.assertEqual(set(emitter['tracks']), {'KRAL', 'KRCO', 'KRTX', 'KRVS'})
        self.assertEqual((emitter['heightAbove'], emitter['emissionRate'], emitter['gravity']),
                         (10.0, 20, 4.0))
        self.assertSurvives(model)

    def assertHidden(self, model, line, path, value):
        """`line` is written for the static value behind a track, and the
        value at `path` in the model comes back with it (#423)."""
        text = save_mdl(model)
        self.assertIn(line, text)
        again = load_mdl(text)
        for key in path:
            again = again[key]
        self.assertEqual(again, value)
        self.assertSurvives(model)

    def test_geoset_animation_static_behind_track(self):
        model = self.model(
            'GeosetAnim {\n'
            '\tAlpha' + self.TRACK % (1, 0) +
            '\tColor 1 {\n\t\tDontInterp,\n\t\t0: { 0.1, 0.2, 0.3 },\n\t}\n'
            '\tGeosetId 0,\n'
            '}\n')
        anim = model['geosetAnimations'][-1]
        anim.update(alpha=0.25, color=[1.0, 0.5, 0.25])
        index = len(model['geosetAnimations']) - 1
        self.assertHidden(model, '\t// wc3files: static Alpha 0.25,\n',
                          ('geosetAnimations', index, 'alpha'), 0.25)
        self.assertHidden(model, '\t// wc3files: static Color { 1, 0.5, 0.25 },\n',
                          ('geosetAnimations', index, 'color'), [1.0, 0.5, 0.25])
        # the value the reader gives anyway is not written
        anim.update(alpha=1.0, color=[1.0, 1.0, 1.0])
        self.assertNotIn('wc3files: static', save_mdl(model))

    def test_layer_static_behind_track(self):
        model = self.model(
            'Textures 1 {\n\tBitmap {\n\t\tImage "Textures\\White.blp",\n\t}\n}\n'
            'Materials 1 {\n\tMaterial {\n\t\tLayer {\n'
            '\t\t\tFilterMode Blend,\n'
            '\t\t\tTextureID' + self.TRACK % (0, 0) +
            '\t\t\tAlpha' + self.TRACK % (1, 0) +
            '\t\t}\n\t}\n}\n')
        layer = model['materials'][0]['layers'][0]
        layer.update(alpha=0.5, textureId=7)
        self.assertHidden(model, '\t\t\t// wc3files: static Alpha 0.5,\n',
                          ('materials', 0, 'layers', 0, 'alpha'), 0.5)
        self.assertHidden(model, '\t\t\t// wc3files: static TextureID 7,\n',
                          ('materials', 0, 'layers', 0, 'textureId'), 7)

    def test_particle_emitter2_static_behind_track(self):
        model = self.model(
            'ParticleEmitter2 "Sparks" {\n'
            '\tObjectId 5,\n'
            '\tEmissionRate' + self.TRACK % (10, 0) +
            '\tWidth' + self.TRACK % (5, 8) +
            '}\n')
        model['particleEmitters2'][0].update(emissionRate=30.0, width=12.5)
        self.assertHidden(model, '\t// wc3files: static EmissionRate 30,\n',
                          ('particleEmitters2', 0, 'emissionRate'), 30.0)
        self.assertHidden(model, '\t// wc3files: static Width 12.5,\n',
                          ('particleEmitters2', 0, 'width'), 12.5)

    def test_ribbon_emitter_static_behind_track(self):
        model = self.model(
            'RibbonEmitter "Trail" {\n'
            '\tObjectId 5,\n'
            '\tAlpha' + self.TRACK % (1, 0.5) +
            '\tTextureSlot' + self.TRACK % (0, 3) +
            '\tEmissionRate 20,\n'
            '}\n')
        model['ribbonEmitters'][0].update(alpha=0.0, textureSlot=2)
        self.assertHidden(model, '\t// wc3files: static Alpha 0,\n',
                          ('ribbonEmitters', 0, 'alpha'), 0.0)
        self.assertHidden(model, '\t// wc3files: static TextureSlot 2,\n',
                          ('ribbonEmitters', 0, 'textureSlot'), 2)

    def test_light_type_mdl_has_no_name_for(self):
        """Type 512 came back as 0, Omnidirectional (#443)."""
        for version in (800, 1000):
            with self.subTest(version=version):
                model = self.model(self.NODES['lights'])
                model['version'] = version
                model['lights'][-1]['type'] = 512
                text = save_mdl(model)
                self.assertIn('\tOmnidirectional,\n\t// wc3files: LightType 512,\n', text)
                self.assertEqual(load_mdl(text)['lights'][-1]['type'], 512)
                self.assertSurvives(model)
        for light_type in (0, 1, 2):
            model['lights'][-1]['type'] = light_type
            self.assertNotIn('LightType', save_mdl(model))
            self.assertSurvives(model)

    def test_filter_mode_mdl_has_no_name_for(self):
        """Mode 38210436 came back as 0, None (#445)."""
        model = self.model(
            'Textures 1 {\n\tBitmap {\n\t\tImage "White.blp",\n\t}\n}\n'
            'Materials 1 {\n\tMaterial {\n\t\tLayer {\n\t\t\tFilterMode Blend,\n'
            '\t\t\tstatic TextureID 0,\n\t\t}\n\t}\n}\n')
        layer = model['materials'][0]['layers'][0]
        layer['filterMode'] = 38210436
        text = save_mdl(model)
        self.assertIn('\t\t\tFilterMode None,\n\t\t\t// wc3files: FilterMode 38210436,\n', text)
        self.assertEqual(load_mdl(text)['materials'][0]['layers'][0]['filterMode'], 38210436)
        self.assertSurvives(model)
        for mode in range(7):
            layer['filterMode'] = mode
            self.assertNotIn('wc3files: FilterMode', save_mdl(model))
            self.assertSurvives(model)

    def test_event_object_global_sequence(self):
        """Global sequence 2 came back as none (#452)."""
        model = self.model(
            'EventObject "SNDxDUDS" {\n\tObjectId 5,\n'
            '\tEventTrack 1 {\n\t\tGlobalSeqId 0,\n\t\t0,\n\t}\n}\n')
        event = model['eventObjects'][-1]
        self.assertEqual((event['globalSequenceId'], event['tracks']), (0, [0]))
        event['globalSequenceId'] = 2
        self.assertIn('\tEventTrack 1 {\n\t\tGlobalSeqId 2,\n\t\t0,\n\t}\n', save_mdl(model))
        self.assertSurvives(model)
        event['globalSequenceId'] = 0xFFFFFFFF
        self.assertNotIn('GlobalSeqId', save_mdl(model))
        self.assertSurvives(model)

    def test_head_or_tail_mdl_has_no_name_for(self):
        """Value 1698164 came back as 0, Head (#449)."""
        model = self.model('ParticleEmitter2 "Glow" {\n\tObjectId 5,\n\tTail,\n}\n')
        emitter = model['particleEmitters2'][0]
        emitter['headOrTail'] = 1698164
        text = save_mdl(model)
        self.assertIn('\tHead,\n\t// wc3files: HeadOrTail 1698164,\n', text)
        self.assertEqual(load_mdl(text)['particleEmitters2'][0]['headOrTail'], 1698164)
        self.assertSurvives(model)
        for value in range(3):
            emitter['headOrTail'] = value
            self.assertNotIn('wc3files: HeadOrTail', save_mdl(model))
            self.assertSurvives(model)

    def test_collision_shape_shorter_than_its_type(self):
        """A cylinder with two floats came back with none (#447)."""
        model = self.model(
            'CollisionShape "Plane_Col" {\n\tObjectId 5,\n\tCylinder,\n'
            '\tVertices 2 {\n\t\t{ 0, 0, 0 },\n\t\t{ 0, 0, 50 },\n\t}\n'
            '\tBoundsRadius 20,\n}\n')
        self.assertNotIn('UnparsedTail', save_mdl(model))
        self.assertSurvives(model)
        for tail in (struct.pack('<2f', 100.0, 100.0), b''):
            shape = model['collisionShapes'][0]
            shape.pop('vertices', None)
            shape.pop('radius', None)
            shape['unparsedTail'] = tail
            binary = save_mdx(model)
            self.assertEqual(load_mdx(binary)['collisionShapes'][0]['unparsedTail'], tail)
            text = save_mdl(model)
            self.assertIn(f'\t// wc3files: UnparsedTail {tail.hex()},'.replace(' ,', ','), text)
            self.assertEqual(load_mdl(text)['collisionShapes'][0], shape)
            self.assertSurvives(model)

    def test_light_static_behind_track(self):
        model = self.model(
            'Light "Lamp" {\n'
            '\tObjectId 5,\n'
            '\tOmnidirectional,\n'
            '\tIntensity' + self.TRACK % (1, 2) +
            '}\n')
        model['lights'][0]['intensity'] = 20.0
        self.assertHidden(model, '\t// wc3files: static Intensity 20,\n',
                          ('lights', 0, 'intensity'), 20.0)

    NODES = {
        'helpers': 'Helper "Box" {\n\tObjectId 5,\n\tBillboarded,\n}\n',
        'bones': 'Bone "Root" {\n\tObjectId 5,\n\tGeosetId Multiple,\n\tGeosetAnimId None,\n}\n',
        'lights': 'Light "Lamp" {\n\tObjectId 5,\n\tOmnidirectional,\n}\n',
        'ribbonEmitters': 'RibbonEmitter "Trail" {\n\tObjectId 5,\n\tEmissionRate 20,\n}\n',
    }

    def test_node_flags_mdl_has_no_name_for(self):
        # helper with the bone bit, bone with bit 31 and a named bit, light
        # and bone without their type bit, ribbon with 0x400000 alone (#424)
        for kind, flags in (('helpers', 0x108), ('bones', 0x80000008), ('lights', 0),
                            ('bones', 0), ('ribbonEmitters', 0x400000)):
            with self.subTest(kind=kind, flags=hex(flags)):
                model = self.model(self.NODES[kind])
                model[kind][-1]['node']['flags'] = flags
                text = save_mdl(model)
                self.assertIn(f'\t// wc3files: NodeFlags {flags},\n}}', text)
                self.assertEqual(load_mdl(text)[kind][-1]['node']['flags'], flags)
                self.assertSurvives(model)

    def test_node_flags_mdl_names_get_no_comment(self):
        for kind, flags in (('helpers', 0x8), ('bones', 0x108), ('lights', 0x200),
                            ('ribbonEmitters', 0x4000)):
            with self.subTest(kind=kind):
                model = self.model(self.NODES[kind])
                model[kind][-1]['node']['flags'] = flags
                self.assertNotIn('NodeFlags', save_mdl(model))

    def assertTrackOrder(self, model, path, order):
        """The tracks at `path` in MDX order `order` come back in it (#425)."""
        obj = model
        for key in path:
            obj = obj[key]
        obj['tracks'] = {tag: obj['tracks'][tag] for tag in order}
        text = save_mdl(model)
        self.assertIn(f'// wc3files: TrackOrder {" ".join(order)},', text)
        again = load_mdl(text)
        for key in path:
            again = again[key]
        self.assertEqual(list(again['tracks']), order)
        self.assertSurvives(model)

    def test_track_order(self):
        cases = (
            ('ParticleEmitter2 "Sparks" {\n\tObjectId 5,\n\tSpeed' + self.TRACK % (1, 2) +
             '\tEmissionRate' + self.TRACK % (10, 0) + '\tVisibility' + self.TRACK % (1, 0) + '}\n',
             ('particleEmitters2', 0), ['KP2V', 'KP2E', 'KP2S']),
            ('Bone "Root" {\n\tObjectId 5,\n\tGeosetId Multiple,\n\tGeosetAnimId None,\n'
             '\tRotation 1 {\n\t\tLinear,\n\t\t0: { 0, 0, 0, 1 },\n\t}\n'
             '\tScaling 1 {\n\t\tLinear,\n\t\t0: { 1, 1, 1 },\n\t}\n}\n',
             ('bones', -1, 'node'), ['KGSC', 'KGRT']),
            ('RibbonEmitter "Trail" {\n\tObjectId 5,\n\tHeightAbove' + self.TRACK % (1, 2) +
             '\tVisibility' + self.TRACK % (1, 0) + '\tEmissionRate 20,\n}\n',
             ('ribbonEmitters', 0), ['KRVS', 'KRHA']),
            ('Light "Lamp" {\n\tObjectId 5,\n\tOmnidirectional,\n\tIntensity' + self.TRACK % (1, 2) +
             '\tVisibility' + self.TRACK % (1, 0) + '}\n',
             ('lights', 0), ['KLAV', 'KLAI']),
            ('Camera "Portrait" {\n\tPosition { 100, 0, 50 },\n'
             '\tTranslation 1 {\n\t\tLinear,\n\t\t0: { 0, 0, 0 },\n\t}\n'
             '\tRotation 1 {\n\t\tLinear,\n\t\t0: 0,\n\t}\n'
             '\tFieldOfView 0.7,\n\tFarClip 1000,\n\tNearClip 8,\n'
             '\tTarget {\n\t\tPosition { 0, 0, 50 },\n'
             '\t\tTranslation 1 {\n\t\t\tLinear,\n\t\t\t0: { 0, 0, 5 },\n\t\t}\n\t}\n}\n',
             ('cameras', 0), ['KCTR', 'KTTR', 'KCRL']),
            ('Textures 1 {\n\tBitmap {\n\t\tImage "Textures\\White.blp",\n\t}\n}\n'
             'Materials 1 {\n\tMaterial {\n\t\tLayer {\n\t\t\tFilterMode Blend,\n'
             '\t\t\tTextureID' + self.TRACK % (0, 0) + '\t\t\tAlpha' + self.TRACK % (1, 0) +
             '\t\t}\n\t}\n}\n',
             ('materials', 0, 'layers', 0), ['KMTA', 'KMTF']),
        )
        for text, path, order in cases:
            with self.subTest(path=path):
                model = self.model(text)
                self.assertNotIn('TrackOrder', save_mdl(model))
                self.assertTrackOrder(model, path, order)

    PDR = b'\x00' * 252 + b'PDR' + b'\x00' * 5

    def padded_model(self):
        model = self.model(
            'Textures 1 {\n\tBitmap {\n\t\tImage "White.blp",\n\t}\n}\n'
            'Bone "Root" {\n\tObjectId 5,\n\tGeosetId Multiple,\n\tGeosetAnimId None,\n}\n')
        model['animationFile'] = FixedString('', self.PDR)
        model['bones'][-1]['node']['name'] = FixedString('Root', b'Root\x00\x00ab' + b'\x00' * 72)
        texture = model['textures'][0]['path']
        model['textures'][0]['path'] = FixedString(texture, (texture.encode() + b'\x00\x07')
                                                   .ljust(260, b'\x00'))
        return model

    def test_name_padding(self):
        model = self.padded_model()
        text = save_mdl(model)
        self.assertIn('\t// wc3files: AnimationFile "",\n\t// wc3files: Padding "" 252:504452,\n', text)
        self.assertIn('Bone "Root" {\n\t// wc3files: Padding "Root" 6:6162,\n', text)
        offset = len(model['textures'][0]['path']) + 1
        self.assertIn(f'\t\t// wc3files: Padding "White.blp" {offset}:07,\n', text)
        self.assertEqual(load_mdl(text)['animationFile'].raw, self.PDR.rstrip(b'\x00'))
        self.assertSurvives(model)

    def test_name_padding_after_an_edit(self):
        """An edited text gets clean padding, since the old bytes belong to
        the old text."""
        text = save_mdl(self.padded_model()).replace('Bone "Root"', 'Bone "Spine"')
        name = load_mdx(save_mdx(load_mdl(text)))['bones'][-1]['node']['name']
        self.assertEqual(name.raw, b'Spine'.ljust(80, b'\x00'))

    def test_clean_padding_gets_no_comment(self):
        text = save_mdl(self.model(''))
        self.assertNotIn('Padding', text)
        self.assertNotIn('AnimationFile', text)

    def test_unknown_chunks(self):
        """Chunks MDX does not know come back in their place (#428)."""
        model = self.model('')
        model['unknownChunks'] = [{'tag': 'ABCD', 'data': bytes(range(250, 256)) + b'\x00\x01'},
                                  {'tag': 'EMPT', 'data': b''}]
        order = load_mdx(save_mdx(model))['chunkOrder']
        self.assertEqual(order[-1], 'ABCD')
        # put them after VERS, as a tool may have written them
        model['chunkOrder'] = ['VERS', 'ABCD', 'EMPT'] + order[1:-1]
        text = save_mdl(model)
        self.assertIn('\t// wc3files: UnknownChunk ABCD fafbfcfdfeff0001,\n', text)
        self.assertIn('\t// wc3files: UnknownChunk EMPT,\n', text)
        self.assertSurvives(model)
        self.assertEqual(load_mdx(save_mdx(load_mdl(text)))['chunkOrder'][:3],
                         ['VERS', 'ABCD', 'EMPT'])

    def test_unknown_chunks_with_the_same_tag(self):
        """Two unknown chunks with one tag come back in their places (#428)."""
        model = self.model('')
        model['unknownChunks'] = [{'tag': 'MDVI', 'data': b'\x01'},
                                  {'tag': 'MDVI', 'data': b'\x02\x03'}]
        order = [tag for tag in load_mdx(save_mdx(model))['chunkOrder'] if tag != 'MDVI']
        model['chunkOrder'] = ['VERS', 'MDVI'] + order[1:] + ['MDVI']
        self.assertSurvives(model)
        back = load_mdx(save_mdx(load_mdl(save_mdl(model))))
        self.assertEqual([tag for tag in back['chunkOrder'] if tag == 'MDVI' or tag == 'VERS'],
                         ['VERS', 'MDVI', 'MDVI'])
        self.assertEqual(back['chunkOrder'][1], 'MDVI')
        self.assertEqual([chunk['data'] for chunk in back['unknownChunks']], [b'\x01', b'\x02\x03'])

    def test_unknown_chunk_with_an_odd_tag(self):
        model = self.model('')
        model['unknownChunks'] = [{'tag': 'a b\x01', 'data': b'\x07'}]
        text = save_mdl(model)
        self.assertIn('// wc3files: UnknownChunk 61206201 07,', text)
        self.assertEqual(load_mdl(text)['unknownChunks'], model['unknownChunks'])
        self.assertSurvives(model)

    # Every kind of object with a fixed-length name or path field.
    NAMED = (
        'Textures 1 {\n\tBitmap {\n\t\tImage "Textures\\\\Hero.blp",\n\t}\n}\n'
        'Materials 1 {\n\tMaterial {\n\t\tShader "Shader_SD_FixedFunction",\n'
        '\t\tLayer {\n\t\t\tFilterMode None,\n\t\t\tstatic TextureID 0,\n\t\t}\n\t}\n}\n'
        + GEOSET +
        'Bone "Root" {\n\tObjectId 0,\n\tGeosetId Multiple,\n\tGeosetAnimId None,\n}\n'
        'Helper "Mount" {\n\tObjectId 1,\n}\n'
        'Light "Lamp" {\n\tObjectId 2,\n\tOmnidirectional,\n}\n'
        'Attachment "Origin Ref" {\n\tObjectId 3,\n\tAttachmentID 0,\n'
        '\tPath "Abilities\\\\Spells\\\\Aura.mdl",\n}\n'
        'ParticleEmitter "Smoke" {\n\tObjectId 4,\n\tEmitterUsesMDL,\n'
        '\tPath "Abilities\\\\Weapons\\\\Smoke.mdl",\n}\n'
        'ParticleEmitter2 "Glow" {\n\tObjectId 5,\n}\n'
        'RibbonEmitter "Trail" {\n\tObjectId 6,\n}\n'
        'EventObject "SNDxFOOT" {\n\tObjectId 7,\n\tEventTrack 1 {\n\t\t100,\n\t}\n}\n'
        'CollisionShape "Hit" {\n\tObjectId 8,\n\tSphere,\n'
        '\tVertices 1 {\n\t\t{ 0, 0, 0 },\n\t}\n\tBoundsRadius 5,\n}\n'
        'ParticleEmitterPopcorn "Fire" {\n\tObjectId 9,\n\tPath "Effects\\\\Fire.pkfx",\n'
        '\tAnimVisibilityGuide "stand=on",\n}\n'
        'Camera "Portrait" {\n\tPosition { 1, 2, 3 },\n\tFieldOfView 0.7,\n'
        '\tFarClip 1000,\n\tNearClip 8,\n\tTarget {\n\t\tPosition { 0, 0, 0 },\n\t}\n}\n'
        'FaceFX "Head" {\n\tPath "Units\\\\Arthas.facefx",\n}\n')

    def named_fields(self, model):
        """(object, key) of every string in a fixed-length field."""
        fields = [(model, 'name'), (model, 'animationFile')]
        fields += [(seq, 'name') for seq in model['sequences']]
        fields += [(texture, 'path') for texture in model['textures']]
        fields += [(material, 'shader') for material in model['materials']]
        fields += [(geoset, 'name') for geoset in model['geosets']]
        for kind in ('bones', 'helpers', 'lights', 'attachments', 'particleEmitters',
                     'particleEmitters2', 'ribbonEmitters', 'eventObjects',
                     'collisionShapes', 'particleEmittersPopcorn'):
            fields += [(obj['node'], 'name') for obj in model[kind]]
        fields += [(obj, 'path') for obj in model['attachments']]
        fields += [(obj, 'spawnModelFileName') for obj in model['particleEmitters']]
        fields += [(obj, key) for obj in model['particleEmittersPopcorn'] for key in ('path', 'flags')]
        fields += [(camera, 'name') for camera in model['cameras']]
        fields += [(effect, key) for effect in model['faceEffects'] for key in ('target', 'path')]
        return fields

    def test_every_name_field(self):
        """Bytes after the text (#426), also when the text is empty
        (#451), and text that is not UTF-8 (#427) come back in every
        fixed-length name or path field."""
        for case in ('padding', 'empty', 'not utf-8'):
            with self.subTest(case=case):
                # version 1000: the material shader is in the MDX there
                model = self.hd_model(self.NAMED)
                model['version'] = 1000
                model['geosets'][0]['name'] = 'Body'
                fields = self.named_fields(model)
                self.assertEqual(len(fields), 23)
                for number, (obj, key) in enumerate(fields):
                    text = b'' if case == 'empty' else (obj.get(key) or '').encode('utf-8')
                    if case in ('padding', 'empty'):
                        raw = text + b'\x00' + bytes([number + 1]) + b'Z'
                    else:
                        raw = text + b'\xe9' + bytes([number + 1]) + b'\x00Z'
                    obj[key] = FixedString(raw.split(b'\x00')[0].decode('utf-8', errors='replace'), raw)
                binary = save_mdx(model)
                text = save_mdl(load_mdx(binary))
                keyword = 'Bytes' if case == 'not utf-8' else 'Padding'
                self.assertEqual(text.count(f'// wc3files: {keyword} '), 23)
                self.assertEqual(save_mdx(load_mdl(text)), binary)

    def test_names_that_are_not_utf8(self):
        """A Latin-1 and a Korean (CP949) name come back as their bytes,
        and an edited one is written as UTF-8 (#427)."""
        model = self.model(
            'Bone "Root" {\n\tObjectId 5,\n\tGeosetId Multiple,\n\tGeosetAnimId None,\n}\n')
        latin = 'Ma\xedz con Arrow'.encode('latin-1')
        korean = '뼈'.encode('cp949') + b'\x00junk'
        model['name'] = FixedString(latin.decode('utf-8', errors='replace'),
                                    latin.ljust(80, b'\x00'))
        model['bones'][-1]['node']['name'] = FixedString(
            korean.split(b'\x00')[0].decode('utf-8', errors='replace'), korean.ljust(80, b'\x00'))
        text = save_mdl(model)
        self.assertIn('Model "Ma�z con Arrow" {\n'
                      f'\t// wc3files: Bytes "Ma�z con Arrow" {latin.hex()},\n', text)
        self.assertIn(f'// wc3files: Bytes "{model["bones"][-1]["node"]["name"]}" {korean.hex()},', text)
        self.assertSurvives(model)
        edited = load_mdl(text.replace('Model "Ma�z con Arrow"', 'Model "Maiz"'))
        self.assertEqual(load_mdx(save_mdx(edited))['name'].raw, b'Maiz'.ljust(80, b'\x00'))

    @staticmethod
    def nan(bits):
        return struct.unpack('<f', struct.pack('<I', bits))[0]

    @staticmethod
    def bits(values):
        return [struct.unpack('<I', struct.pack('<f', v))[0] for v in values]

    def test_nan_bit_patterns(self):
        """NaNs come back with their bits: -nan for the sign, a NaNBits
        comment for any other pattern than the default one (#429), in the
        model extent and in a track key, where the corpus has them."""
        model = self.model(
            'Bone "Root" {\n\tObjectId 5,\n\tGeosetId Multiple,\n\tGeosetAnimId None,\n'
            '\tTranslation 1 {\n\t\tLinear,\n\t\t0: { 0, 0, 0 },\n\t}\n}\n')
        # a NaN that needs its bits before a default one on the same line
        minimum = [self.nan(0xFFFFFF00), self.nan(0x7FC00000), 1.0]
        maximum = [self.nan(0xFFC00000), 2.0, self.nan(0x7FC00001)]
        key = [self.nan(0xFFFF0000), self.nan(0xFFC00000), self.nan(0x7FC00000)]
        model['extent']['minimum'] = minimum
        model['extent']['maximum'] = maximum
        model['bones'][-1]['node']['tracks']['KGTR']['keys'][0]['value'] = key
        text = save_mdl(model)
        self.assertIn('\tMinimumExtent { -nan, nan, 1 },\n'
                      '\t// wc3files: NaNBits ffffff00 7fc00000,\n', text)
        self.assertIn('\tMaximumExtent { -nan, 2, nan },\n'
                      '\t// wc3files: NaNBits ffc00000 7fc00001,\n', text)
        self.assertIn('\t\t0: { -nan, -nan, nan },\n'
                      '\t\t// wc3files: NaNBits ffff0000 ffc00000 7fc00000,\n', text)
        self.assertNotIn('\x00', text)
        back = load_mdl(text)
        self.assertEqual(self.bits(back['extent']['minimum']), self.bits(minimum))
        self.assertEqual(self.bits(back['extent']['maximum']), self.bits(maximum))
        self.assertEqual(self.bits(back['bones'][-1]['node']['tracks']['KGTR']['keys'][0]['value']),
                         self.bits(key))
        self.assertSurvives(model)

    def test_default_nans_get_no_comment(self):
        model = self.model('')
        model['extent']['minimum'] = [self.nan(0x7FC00000), self.nan(0xFFC00000), 0.0]
        text = save_mdl(model)
        self.assertIn('\tMinimumExtent { nan, -nan, 0 },\n', text)
        self.assertNotIn('NaNBits', text)
        self.assertSurvives(model)

    def track_tags(self):
        """(object, tags, statics) for every object of a version 1600 model
        that has tracks: all its track tags, and for each tag the key of
        the static value MDX keeps behind it."""
        from wc3files.mdl.mdl_io import (_EMITTER2_FIELDS, _EMITTER_FIELDS, _LAYER_FIELDS,
                                         _LIGHT_FIELDS, _POPCORN_FIELDS, _RIBBON_FIELDS)

        def table(fields):
            return {tag: key for tag, _, key in fields.values() if tag}

        model = self.hd_model(
            self.NAMED +
            'GeosetAnim {\n\tGeosetId 0,\n}\n'
            'TextureAnims 1 {\n\tTVertexAnim {\n\t}\n}\n')
        model['version'] = 1600
        # a Color track without the colour flag (#441)
        model['geosetAnimations'][0]['flags'] = 0
        node = {'KGTR': None, 'KGRT': None, 'KGSC': None}
        objects = []
        for kind in ('bones', 'helpers', 'lights', 'attachments', 'particleEmitters',
                     'particleEmitters2', 'ribbonEmitters', 'eventObjects',
                     'collisionShapes', 'particleEmittersPopcorn'):
            for obj in model[kind]:
                objects.append((obj['node'], node))
        objects += [(anim, {'KGAO': 'alpha', 'KGAC': 'color'}) for anim in model['geosetAnimations']]
        layers = [layer for material in model['materials'] for layer in material['layers']]
        objects += [(layer, dict({'KMTA': 'alpha'}, **table(_LAYER_FIELDS))) for layer in layers]
        # From version 1100 the texture ID and its track are in each of the
        # layer's texture entries.
        objects += [(entry, {'KMTF': 'textureId'}) for layer in layers for entry in layer['textures']]
        objects += [(anim, {'KTAT': None, 'KTAR': None, 'KTAS': None})
                    for anim in model['textureAnimations']]
        objects += [(obj, table(_LIGHT_FIELDS)) for obj in model['lights']]
        objects += [(obj, {'KATV': None}) for obj in model['attachments']]
        objects += [(obj, table(_EMITTER_FIELDS)) for obj in model['particleEmitters']]
        objects += [(obj, table(_EMITTER2_FIELDS)) for obj in model['particleEmitters2']]
        objects += [(obj, table(_RIBBON_FIELDS)) for obj in model['ribbonEmitters']]
        objects += [(obj, {'KCTR': None, 'KCRL': None, 'KTTR': None}) for obj in model['cameras']]
        objects += [(obj, table(_POPCORN_FIELDS)) for obj in model['particleEmittersPopcorn']]
        return model, objects

    @staticmethod
    def make_track(tag, number):
        kind = TRACK_VALUE_SIZE[tag][0]
        value = {'f32': number + 0.5, 'u32': number, 'f32x3': [number, 1.0, 2.0],
                 'f32x4': [0.0, 0.0, 0.0, 1.0]}[kind]
        keys = [{'frame': frame, 'value': value} for frame in (0, 100)]
        return {'interpolationType': 1, 'globalSequenceId': 0xFFFFFFFF, 'keys': keys}

    def test_every_track(self):
        """Every object with tracks, with all of them in an order other
        than the one MDL writes (#425), a static value behind each track
        that has one (#423), and node flags MDL has no names for (#424),
        comes back byte for byte."""
        for case in ('reversed', 'rotated'):
            with self.subTest(case=case):
                model, objects = self.track_tags()
                self.assertEqual(len(objects), 21)
                for number, (obj, tags) in enumerate(objects):
                    order = list(tags)[::-1] if case == 'reversed' else list(tags)[1:] + list(tags)[:1]
                    obj['tracks'] = {tag: self.make_track(tag, number) for tag in order}
                    for tag, key in tags.items():
                        if key is None:
                            continue
                        kind = TRACK_VALUE_SIZE[tag][0]
                        if key == '_rgb':
                            obj['color'][:3] = [0.25, 0.5, 0.75]
                        elif key == '_alpha':
                            obj['color'][3] = 0.375
                        elif kind == 'u32':
                            obj[key] = 3
                        elif kind == 'f32x3':
                            obj[key] = [0.25, 0.5, 0.75]
                        else:
                            obj[key] = 0.375 + number
                    if 'flags' in obj and 'tracks' in obj and 'objectId' in obj:
                        # a node: unnamed high bits, and no type bit
                        obj['flags'] = (obj['flags'] & ~0x7F00) | 0xC0000000
                text = save_mdl(model)
                self.assertGreater(text.count('// wc3files: TrackOrder '), 10)
                self.assertGreater(text.count('// wc3files: static '), 20)
                back = load_mdl(text)
                for kind in ('bones', 'helpers', 'lights', 'attachments', 'particleEmitters',
                             'particleEmitters2', 'ribbonEmitters', 'eventObjects',
                             'collisionShapes', 'particleEmittersPopcorn'):
                    self.assertEqual([obj['node']['flags'] for obj in back[kind]],
                                     [obj['node']['flags'] for obj in model[kind]], kind)
                    self.assertEqual([list(obj['node']['tracks']) for obj in back[kind]],
                                     [list(obj['node']['tracks']) for obj in model[kind]], kind)
                self.assertSurvives(model)
