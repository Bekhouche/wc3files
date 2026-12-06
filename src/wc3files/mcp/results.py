"""The shape of each MCP tool's result, published as the tool's output schema
(#268), so a client knows what comes back without the description listing
it. The tool functions in tools.py return plain dicts of exactly this shape;
tests/test_mcp_server.py checks that the server's structured result equals
what the function returns, so no field is dropped or changed on the way.

Imported by server.py only, which needs the mcp extra; typing_extensions
comes with it (pydantic needs typing_extensions.TypedDict before 3.12).
"""
from typing import Annotated, Any, Literal

from pydantic import Field
from typing_extensions import NotRequired, TypedDict

ObjectType = Literal['', 'w3u', 'w3t', 'w3b', 'w3d', 'w3a', 'w3h', 'w3q']
CompileLanguage = Literal['', 'vjass', 'zinc', 'cjass', 'luck', 'jass']


class FileEntry(TypedDict):
    path: Annotated[str, Field(description='Full path, accepted as it is by the other tools.')]
    size: Annotated[int, Field(description='Size in bytes.')]


class ListFilesResult(TypedDict):
    files: list[FileEntry]
    truncated: Annotated[bool, Field(description='True when more than 1000 files matched.')]


class MapPlayer(TypedDict):
    id: int | None
    name: str | None
    type: Annotated[str | int | None, Field(description='user, computer, neutral or rescuable.')]
    race: Annotated[str | int | None, Field(description='human, orc, undead, night elf or selectable.')]


class MapForce(TypedDict):
    name: str | None
    players: Annotated[list[int], Field(description='Ids of the players in the force.')]


class MapInfoResult(TypedDict):
    path: str
    name: str | None
    author: str | None
    description: str | None
    suggested_players: str | None
    width: Annotated[int | None, Field(description='Playable width, in terrain tiles.')]
    height: Annotated[int | None, Field(description='Playable height, in terrain tiles.')]
    script_language: Annotated[str | None, Field(description='jass or lua; null in old maps.')]
    game_version: Annotated[list[int] | None, Field(
        description='Game version the map was saved with, as [major, minor, patch, build]; '
                    'null in old maps.')]
    editor_version: int | None
    w3i_version: Annotated[int | None, Field(description='Format version of war3map.w3i.')]
    players: list[MapPlayer]
    forces: list[MapForce]
    members: Annotated[int, Field(description='Number of files the map holds.')]


class Member(TypedDict):
    name: str
    size: Annotated[int | None, Field(description='Unpacked size in bytes.')]
    stored: Annotated[int | None, Field(description='Size in the archive, in bytes.')]


class ListMembersResult(TypedDict):
    path: str
    members: list[Member]


class ReadMemberResult(TypedDict):
    path: str
    member: str
    size: Annotated[int, Field(description='Size of the member in bytes.')]
    format: NotRequired[Annotated[str, Field(
        description='The wc3files reader used, such as w3i, w3e or wtg, when data is given.')]]
    data: NotRequired[Annotated[Any, Field(
        description='The parsed member, as `wc3files dump` gives it for that format.')]]
    text: NotRequired[Annotated[str, Field(description='The text of a script or text member.')]]
    note: NotRequired[Annotated[str, Field(description='Why neither data nor text is given.')]]


class ObjectDataResult(TypedDict):
    path: str
    objects: Annotated[dict[str, dict[str, dict[str, dict[str, Any]]]], Field(
        description='Object type (w3u, w3a, ...) to table to object id to fields. The original '
                    'table holds standard objects the map changes, the custom table new objects '
                    'with their template_id. Fields use the game\'s names, such as goldcost.')]


class TriggerLines(TypedDict):
    name: str | None
    lines: Annotated[list[str], Field(
        description='Events, conditions and actions, one per line, as the World Editor shows them.')]


class TriggerTextResult(TypedDict):
    path: str
    names: NotRequired[Annotated[list[str | None], Field(description='Given with names_only.')]]
    triggers: NotRequired[Annotated[list[TriggerLines], Field(
        description='Given without names_only.')]]


class RecoveredTrigger(TypedDict):
    name: str
    initially_on: bool
    recovered: Annotated[int, Field(description=(
        'Events, conditions and actions recovered as GUI functions.'))]
    total: Annotated[int, Field(description='Events, conditions and actions in all.')]
    lines: Annotated[list[str], Field(description='The trigger as the World Editor shows it.')]
    not_recovered: Annotated[list[str], Field(description=(
        'Script the recovery kept as custom script entries, as it reads in war3map.j.'))]


class ScriptToTriggersResult(TypedDict):
    path: str
    coverage: Annotated[dict[str, float], Field(description=(
        'Counts of triggers, variables, regions, cameras and sounds found, and of the '
        'trigger functions recovered against their total, with the ratio.'))]
    variables: Annotated[list[str], Field(description=(
        'GUI variables (udg_ globals), without the udg_ prefix.'))]
    names: NotRequired[Annotated[list[str], Field(description='Given with names_only.')]]
    triggers: NotRequired[Annotated[list[RecoveredTrigger], Field(
        description='Given without names_only.')]]


class Finding(TypedDict):
    severity: Annotated[str, Field(description='issue (likely an error in game) or note.')]
    message: str
    line: Annotated[int | None, Field(description='Line in the script, when known.')]


class CheckScriptResult(TypedDict):
    path: str
    script: Annotated[str, Field(description='The script checked, such as war3map.j.')]
    language: Annotated[str, Field(description='jass or lua.')]
    counts: Annotated[dict[str, int], Field(description='Number of findings by severity.')]
    findings: list[Finding]


class CompileError(TypedDict):
    message: str
    line: Annotated[int | None, Field(description='Line of the source, when known.')]
    file: Annotated[str | None, Field(description='Source file, when known.')]


class CompileScriptResult(TypedDict):
    path: Annotated[str, Field(description='The source compiled: a path, or <code>.')]
    language: Annotated[str, Field(description='vjass, zinc, cjass, luck or jass.')]
    ok: Annotated[bool, Field(description=(
        'True when it compiled and the check found no issue (notes and leak warnings '
        'aside).'))]
    errors: Annotated[list[CompileError], Field(description=(
        'The compile error, if any: the compilers stop at the first one.'))]
    warnings: Annotated[list[str], Field(description="The compiler's warnings.")]
    counts: Annotated[dict[str, int], Field(description='Number of findings by severity.')]
    findings: Annotated[list[Finding], Field(description=(
        'Findings of the JASS checker on the compiled JASS, leaks included as warnings; '
        'their lines are lines of the compiled JASS.'))]
    jass: Annotated[str, Field(description='The compiled JASS; empty with include_jass false.')]
    lines: Annotated[int, Field(description='Lines of compiled JASS.')]


class GameFileEntry(TypedDict):
    path: Annotated[str, Field(description='The path game_file and game_image take.')]
    locale: Annotated[str, Field(description='The locale, such as enUS; empty for all.')]
    size: Annotated[int | None, Field(description='Size in bytes.')]
    installed: Annotated[bool, Field(description='False when the file is not downloaded.')]


class GameFilesResult(TypedDict):
    files: list[GameFileEntry]
    truncated: Annotated[bool, Field(description='True when more files matched than limit.')]


class GameFileResult(TypedDict):
    path: str
    size: int
    format: NotRequired[Annotated[str, Field(description='The reader used, such as slk.')]]
    data: NotRequired[Annotated[Any, Field(description='The parsed file.')]]
    model: NotRequired[Annotated[dict[str, Any], Field(description=(
        "A model's name, format, version, geosets, sequences and textures."))]]
    text: NotRequired[str]
    note: NotRequired[str]


class ActionPlayer(TypedDict):
    id: Annotated[int, Field(description='Player id in the action stream, from 1.')]
    name: str | None
    actions: int
    apm_actions: Annotated[int, Field(description='Actions that count for APM.')]
    apm: Annotated[float | None, Field(description='APM actions per minute of the game.')]


class ActionCount(TypedDict):
    id: int
    name: str
    count: int


class ActionEntry(TypedDict):
    time_ms: Annotated[int, Field(description='Game time of the action, in milliseconds.')]
    player: int
    action: Annotated[str, Field(description='The action, readable: name, object, order.')]


class ReplayActionsResult(TypedDict):
    path: str
    minutes: Annotated[float, Field(description='Length of the game.')]
    unfinished: Annotated[bool, Field(description='A replay the game never finished writing.')]
    players: list[ActionPlayer]
    by_action: Annotated[list[ActionCount], Field(description='The 30 most frequent actions.')]
    matched: Annotated[int, Field(description='Actions matching the filters; 0 without any.')]
    actions: Annotated[list[ActionEntry], Field(description=(
        'The matching actions in order, up to limit; empty without a filter.'))]
    truncated: bool
    w3mmd: Annotated[dict[str, Any] | None, Field(description=(
        'Stats the map recorded with W3MMD: players, variables, winners, losers; null '
        'when it recorded none.'))]


class MissingTexture(TypedDict):
    texture: Annotated[str, Field(description='The texture path a model uses.')]
    models: Annotated[list[str], Field(description='The models of the map that use it.')]


class OtherExtension(TypedDict):
    used: str
    imported: Annotated[str, Field(description='The import of the same name with another extension.')]


class UnusedFile(TypedDict):
    name: str
    size: int
    kind: Annotated[str, Field(description='image, model, sound or other.')]


class UnreadableModel(TypedDict):
    name: str
    error: str


class MissingFilesResult(TypedDict):
    path: str
    models: Annotated[int, Field(description='Models in the map.')]
    imports: Annotated[int, Field(description="Files in the map that are not the map's own data.")]
    checked_game: Annotated[bool, Field(description=(
        'True when the installed game was checked too (--game); otherwise game textures '
        'count as missing.'))]
    missing: Annotated[list[MissingTexture], Field(description=(
        'Textures models use that the map has not, nor the game when checked: shown green '
        'or black in game.'))]
    other_extension: list[OtherExtension]
    unused: Annotated[list[UnusedFile], Field(description=(
        'Imports that nothing names: no model, object data, script, trigger or other file.'))]
    unused_size: Annotated[int, Field(description='Bytes of the unused imports.')]
    unreadable: list[UnreadableModel]


class MapTranslationResult(TypedDict):
    path: str
    total: Annotated[int, Field(description='Strings with a key in the map.')]
    strings: Annotated[dict[str, str], Field(description=(
        'Key to text: w3u/h000/Name, w3a/A000/Ubertip/2 (level 2), w3i/map_name, '
        'script/Trig_Intro_Actions/1 (first string of that function).'))]


StringSeverity = Literal['', 'issue', 'note']
StringKind = Literal['', 'missing string', 'unresolved reference', "other object's name"]


class StringFinding(TypedDict):
    severity: Annotated[str, Field(description=(
        'issue: the game shows it wrong; note: worth a look, usually a copied object '
        'whose tooltip was not changed.'))]
    kind: Annotated[str, Field(description=(
        "missing string: a TRIGSTR_ reference with no entry in war3map.wts, shown as is; "
        "unresolved reference: a <A000,DataA1> whose object or field is not found, "
        "shown as nothing; other object's name: the tooltip names another object of "
        "the map."))]
    file: Annotated[str, Field(description='The object file, such as war3map.w3a.')]
    type: Annotated[str, Field(description='The object type, such as w3a.')]
    id: Annotated[str, Field(description='The object, such as A000.')]
    field: Annotated[str, Field(description='The field, such as Ubertip.')]
    level: Annotated[int | None, Field(description='The level, for a field with levels.')]
    string_id: Annotated[int | None, Field(description=(
        'The id in war3map.wts when the text is there, null when it is in the object data.'))]
    message: str


DescriptionFormat = Literal['bbcode', 'markdown']


class DescriptionPlayer(TypedDict):
    id: int | None
    name: str
    controller: Annotated[str, Field(description='User, Computer, Neutral or Rescuable.')]
    race: Annotated[str, Field(description='Selectable, Human, Orc, Undead or Night Elf.')]
    start: Annotated[list[float | None], Field(description='The start location, [x, y].')]


class DescriptionForce(TypedDict):
    name: str
    players: Annotated[list[str], Field(description='The names of its players.')]


class StartLocation(TypedDict):
    player: str
    x: float
    y: float


class GoldMine(TypedDict):
    gold: int
    x: float
    y: float
    main: Annotated[bool, Field(description=(
        'True for a mine near a start location (a main base), false for an expansion.'))]


class MapSummary(TypedDict):
    name: str
    author: str
    description: str
    players_recommended: str
    players: list[DescriptionPlayer]
    forces: list[DescriptionForce]
    size: Annotated[list[int | None], Field(description='The playable size, [width, height].')]
    tileset: str
    melee: Annotated[bool, Field(description=(
        'The melee flag of the map info, or start locations and gold mines placed.'))]
    editor_version: int | None
    start_locations: Annotated[list[StartLocation], Field(description='For a melee map.')]
    gold_mines: Annotated[list[GoldMine], Field(description='For a melee map.')]


class MapDescriptionResult(TypedDict):
    path: str
    format: str
    summary: Annotated[MapSummary, Field(description='The data the text is written from.')]
    text: Annotated[str, Field(description='The description, ready to paste.')]


PlacedPart = Literal['units', 'destructables', 'regions']
PlacedLanguage = Literal['jass', 'lua']


class PlacedCodeResult(TypedDict):
    path: str
    language: str
    code: Annotated[str, Field(description=(
        'The function, with the globals of its regions; JASS over 2,000 statements is '
        'split into functions the named one runs with ExecuteFunc.'))]
    units: Annotated[int, Field(description='Units created.')]
    items: Annotated[int, Field(description='Items created, on the ground or held.')]
    destructables: Annotated[int, Field(description='Destructables created.')]
    regions: Annotated[int, Field(description='Regions created.')]
    not_created: Annotated[dict[str, int], Field(description=(
        'What was left out and how many: doodads, start locations, random units and '
        'items, item drop tables.'))]


class CheckStringsResult(TypedDict):
    path: str
    issues: Annotated[int, Field(description='Every finding with severity issue.')]
    notes: Annotated[int, Field(description='Every finding with severity note.')]
    findings: Annotated[list[StringFinding], Field(description=(
        'The findings of the severity and kind asked for, at most limit.'))]
    shown: Annotated[int, Field(description='How many findings are listed.')]


ComparePart = Literal['all', 'members', 'objects', 'strings']
ImageKind = Literal['minimap', 'preview']


class MemberAdded(TypedDict):
    name: str
    size: int


class MemberChanged(TypedDict):
    name: str
    old_size: int
    new_size: int


class MembersDiff(TypedDict):
    added: list[MemberAdded]
    removed: list[MemberAdded]
    changed: Annotated[list[MemberChanged], Field(description='Members whose bytes differ.')]


class ObjectRef(TypedDict):
    type: Annotated[str, Field(description='w3u, w3t, ... with @skin for war3mapSkin files.')]
    id: str
    base: Annotated[str, Field(description='The object it was copied from; its own id if standard.')]


class FieldChange(TypedDict):
    field: Annotated[str, Field(description='The field code, such as unam or Hbz2.')]
    old: Annotated[Any, Field(description='Old value, per level for a field with levels; null if unset.')]
    new: Annotated[Any, Field(description='New value; null if unset.')]


class ObjectChanged(ObjectRef):
    fields: list[FieldChange]


class ObjectsDiff(TypedDict):
    added: list[ObjectRef]
    removed: list[ObjectRef]
    changed: list[ObjectChanged]


class StringAdded(TypedDict):
    key: Annotated[str, Field(description='The stable key, such as w3u/h000/Name.')]
    text: str


class StringChanged(TypedDict):
    key: str
    old: str
    new: str


class StringsDiff(TypedDict):
    added: list[StringAdded]
    removed: list[StringAdded]
    changed: list[StringChanged]
    unchanged: int


class CompareMapsResult(TypedDict):
    old: str
    new: str
    members: NotRequired[MembersDiff]
    objects: NotRequired[ObjectsDiff]
    strings: NotRequired[StringsDiff]
    summary: Annotated[dict[str, dict[str, int]], Field(description=(
        'Counts of each part, to ask for one part when the whole is too large.'))]


class RunScriptResult(TypedDict):
    path: str
    script: Annotated[str, Field(description=(
        'The script run: war3map.lua, or war3map.j (as Lua) for a JASS script.'))]
    ok: Annotated[bool, Field(description='True when the run made no error.')]
    errors: Annotated[list[str], Field(description=(
        'Runtime errors, each with its Lua position, such as "attempt to call a nil '
        'value".'))]
    warnings: Annotated[list[str], Field(description=(
        'Calls with arguments of the wrong type or count, which the game may accept or '
        'not.'))]
    messages: Annotated[list[str], Field(description='Text the map displayed or printed.')]
    game_time: Annotated[float, Field(description='Seconds of game time the run reached.')]
    callbacks: Annotated[int, Field(description='Timer and trigger callbacks run.')]
    stopped: Annotated[str | None, Field(description=(
        'Why the run stopped early (the step limit, an error), or null.'))]


class ModelSequence(TypedDict):
    name: str | None
    start: Annotated[int | None, Field(description='First frame, in milliseconds.')]
    end: Annotated[int | None, Field(description='Last frame, in milliseconds.')]


class ModelTexture(TypedDict):
    path: Annotated[str, Field(description='Texture file; empty for a replaceable texture.')]
    replaceable_id: Annotated[int, Field(
        description='0 for a texture file; otherwise the replaceable texture, such as 1 for '
                    'team colour or 2 for team glow.')]


class ModelInfoResult(TypedDict):
    path: str
    member: Annotated[str | None, Field(description='The model inside the map, or null.')]
    name: str | None
    format: Annotated[str, Field(description='mdx or mdl.')]
    version: int | None
    geosets: Annotated[int, Field(description='Number of geosets (meshes).')]
    sequences: list[ModelSequence]
    textures: list[ModelTexture]


class ModelTextResult(TypedDict):
    path: str
    member: Annotated[str | None, Field(description='The model inside the map, or null.')]
    format: Annotated[str, Field(description='mdx or mdl: the format of the model read.')]
    total_lines: Annotated[int, Field(description='Lines of the whole MDL text.')]
    start_line: int
    end_line: Annotated[int, Field(description='The last line given, counting from 1.')]
    text: Annotated[str, Field(description=(
        'The MDL text of those lines. Data MDL has no field for is in '
        '"// wc3files:" comment lines; keep them so the model is written back exactly.'))]


class ReplayPlayer(TypedDict):
    slot: Annotated[int, Field(description='Slot in the lobby, from 0.')]
    player_id: Annotated[int | None, Field(description='Id chat and leaves use; null for a computer.')]
    name: Annotated[str | None, Field(description='Battle tag or name; Computer (strength) for an AI.')]
    computer: bool
    team: Annotated[int, Field(description='Team number from 0.')]
    observer: Annotated[bool, Field(description='Team 24 in a 24-slot game, team 12 in a 12-slot one.')]
    color: Annotated[int, Field(description='Player colour from 0 (red).')]
    color_name: str | None
    race: Annotated[str | None, Field(description='human, orc, night elf, undead or random.')]
    race_selectable: bool
    handicap: Annotated[int, Field(description='Handicap in percent.')]
    host: bool


class ReplayLeave(TypedDict):
    time_ms: Annotated[int, Field(description='When, from the start of the game.')]
    player_id: int | None
    name: str | None
    slot: int | None
    reason: Annotated[str | None, Field(description=(
        'remote (closed by another game) or local (by the one that saved the replay).'))]
    reason_code: int | None
    result_code: Annotated[int | None, Field(description=(
        'Raw result code. Its meaning depends on the reason and on whether it is the last '
        'leave; use w3mmd for winners.'))]


class ReplayChat(TypedDict):
    time_ms: int
    player_id: int | None
    name: str | None
    to: Annotated[str | None, Field(description='all, allies, observers, player (see to_slot) or lobby.')]
    to_slot: int | None
    text: str


class W3mmdResult(TypedDict):
    players: Annotated[dict[str, str], Field(description='Player id to name, as W3MMD records it.')]
    winners: list[int]
    losers: list[int]


class ReplayInfoResult(TypedDict):
    path: str
    game_name: str | None
    map: Annotated[str | None, Field(description='Path of the map the game was played on.')]
    host: str | None
    length_ms: Annotated[int | None, Field(description='Length of the game in milliseconds, from the header.')]
    time_slots_ms: Annotated[int, Field(description=(
        'The recorded time slots in milliseconds, which chat and leave times count on; it can '
        'run past length_ms.'))]
    unfinished: Annotated[bool, Field(description='The game never wrote the header (a crash).')]
    version: Annotated[int | None, Field(description='Game version number, such as 10100 or 10200 for Reforged replays.')]
    build: int | None
    reforged: bool | None
    slots: Annotated[int, Field(description='Lobby slots, such as 12 or 24.')]
    select_mode: str | int | None
    players: Annotated[list[ReplayPlayer], Field(description='Used slots, in slot order.')]
    leaves: list[ReplayLeave]
    chat: NotRequired[Annotated[list[ReplayChat], Field(description='Not given with chat false.')]]
    w3mmd: NotRequired[Annotated[W3mmdResult, Field(
        description='Given only when the map records W3MMD results.')]]


PlacedKind = Literal['units', 'doodads']
RecordKind = Literal['regions', 'cameras', 'sounds', 'imports', 'strings', 'terrain']


class OverviewCounts(TypedDict):
    units: Annotated[int | None, Field(description='Units and items placed on the map.')]
    doodads: Annotated[int | None, Field(description='Doodads and destructables placed on the map.')]
    regions: int | None
    cameras: int | None
    sounds: int | None
    imports: Annotated[int | None, Field(description='Files listed in war3map.imp.')]
    strings: Annotated[int | None, Field(description='Entries of war3map.wts.')]
    triggers: Annotated[int | None, Field(description='GUI triggers in war3map.wtg.')]


class OverviewTerrain(TypedDict):
    main_tileset: str | None
    width: int | None
    height: int | None


class MapOverviewResult(TypedDict):
    path: str
    name: str | None
    author: str | None
    suggested_players: str | None
    players: int
    forces: int
    script: Annotated[str | None, Field(description='The script member, such as war3map.j.')]
    script_language: str | None
    game_version: list[int] | None
    members: Annotated[int, Field(description='Number of files the map holds.')]
    terrain: Annotated[OverviewTerrain | None, Field(description='Null without war3map.w3e.')]
    counts: Annotated[OverviewCounts, Field(
        description='How many of each the map holds; null when that file cannot be read.')]
    objects: Annotated[dict[str, dict[str, int] | None], Field(
        description='Object type (w3u, w3a, ...) to the number of original (changed standard) '
                    'and custom objects; only the types the map has.')]


class PlacedObject(TypedDict):
    index: Annotated[int, Field(description='Position in the file.')]
    id: Annotated[str, Field(description='Four-character type id, such as hfoo or LTlt.')]
    x: float
    y: float
    z: float
    facing: Annotated[float | None, Field(description='Facing in degrees, as the World Editor shows it.')]
    scale: Annotated[list[float], Field(description='Scale on x, y and z.')]
    variation: int | None
    owner: NotRequired[Annotated[int | None, Field(description='Units: player number, from 0.')]]
    hp: NotRequired[Annotated[int | None, Field(description='Units: hit points; -1 is the default.')]]
    mana: NotRequired[Annotated[int | None, Field(description='Units: mana; -1 is the default.')]]
    creation_number: NotRequired[Annotated[int | None, Field(
        description='Units: the number the World Editor names the unit by in triggers.')]]
    life: NotRequired[Annotated[int | None, Field(description='Doodads: life in percent.')]]
    editor_id: NotRequired[Annotated[int | None, Field(
        description='Doodads: the number the World Editor names the doodad by in triggers.')]]


class PlacedObjectsResult(TypedDict):
    path: str
    kind: PlacedKind
    total: Annotated[int, Field(description='How many match, before limit.')]
    objects: list[PlacedObject]
    truncated: Annotated[bool, Field(description='True when limit left some out.')]


class TerrainSummary(TypedDict):
    version: int | None
    main_tileset: str | None
    custom_tileset: bool | None
    ground_tilesets: Annotated[list[str], Field(description='Ground texture ids, such as Ldrt.')]
    cliff_tilesets: list[str]
    width: Annotated[int | None, Field(description='Width in tile corners.')]
    height: Annotated[int | None, Field(description='Height in tile corners.')]
    offset_x: float | None
    offset_y: float | None
    corners: int
    water_corners: int
    ramp_corners: int
    blight_corners: int
    cliff_levels: Annotated[list[int] | None, Field(description='Lowest and highest cliff level.')]
    ground_texture_use: Annotated[dict[str, int], Field(
        description='Ground texture id to the number of corners that use it, most used first.')]


class MapRecordsResult(TypedDict):
    path: str
    kind: RecordKind
    member: Annotated[str, Field(description='The map file read, such as war3map.w3r.')]
    records: NotRequired[Annotated[list[dict[str, Any]], Field(
        description='One record per region, camera, sound, import or string, with the fields '
                    '`wc3files dump` gives; strings are {id, text}. Not given for terrain.')]]
    terrain: NotRequired[Annotated[TerrainSummary, Field(
        description='Given for kind terrain when the map has war3map.w3e.')]]


EditObjectType = Literal['w3u', 'w3t', 'w3b', 'w3d', 'w3a', 'w3h', 'w3q']


class ObjectChange(TypedDict):
    id: Annotated[str, Field(description=(
        'The four-character object id: a standard id such as hfoo, a custom id of the map '
        'such as h000, or a new unused id when base is given.'), min_length=4, max_length=4)]
    base: NotRequired[Annotated[str, Field(description=(
        'Create id as a new custom object based on this standard id, such as hfoo.'),
        min_length=4, max_length=4)]]
    set: NotRequired[Annotated[dict[str, Any], Field(description=(
        'Field to value. A field is named as object_data shows it (goldcost, Name) or by its '
        'four-character id (ugol). A field with levels takes {"1": value, "2": value}.'))]]
    reset: NotRequired[Annotated[list[str], Field(description=(
        'Fields to take back to the default of the base object.'))]]
    delete: NotRequired[Annotated[bool, Field(description=(
        'Remove the object from the map: a custom object, or the changes to a standard one.'))]]


class EditResult(TypedDict):
    path: Annotated[str, Field(description='The map written.')]
    source: Annotated[str, Field(description='The map read.')]
    overwrote_source: bool
    changed_members: Annotated[list[str], Field(description='The map files that were rewritten.')]


class AddUiResult(EditResult):
    trigger: Annotated[str, Field(description='The trigger added or replaced.')]
    language: Annotated[str, Field(description="The map's script language: jass or lua.")]
    frames: Annotated[int, Field(description='Frames the trigger creates.')]
    warnings: Annotated[list[str], Field(description=(
        'Legal but usually a mistake, such as a point outside the 0.8 x 0.6 screen.'))]
    left_out: Annotated[list[str], Field(description=(
        'Properties and blocks of the .fdf that a layout does not carry.'))]


MinimapPart = Literal['minimap', 'preview']


class NewMapPlayer(TypedDict, total=False):
    race: Annotated[str, Field(description=(
        'selectable (the default), human, orc, undead or nightelf.'))]
    controller: Annotated[str, Field(description='user (the default) or computer.')]
    start: Annotated[list[float], Field(description=(
        'The start location [x, y] in game units; spread on the map when left out.'))]
    name: str


class CreateMapResult(TypedDict):
    path: Annotated[str, Field(description='The map written.')]
    members: Annotated[list[str], Field(description='The files in the map.')]
    size: Annotated[list[int], Field(description='Width and height in tiles.')]
    playable: Annotated[list[int], Field(description='The playable area in tiles.')]
    tileset: str
    players: Annotated[list[NewMapPlayer], Field(description=(
        'Each player with its race, controller and start location.'))]


class UpdateMinimapResult(EditResult):
    parts: Annotated[list[str], Field(description='The images written.')]
    notes: Annotated[list[str], Field(description=(
        'Where each image came from, and what was left plain without the installed game.'))]
    game_colours: Annotated[bool, Field(description=(
        "True when the installed game gave the tileset colours and icons; false when the "
        'ground takes the bundled colours and the icons are plain squares.'))]


class ApplyTranslationResult(EditResult):
    applied: Annotated[int, Field(description='Strings written.')]
    empty: Annotated[int, Field(description='Keys given with an empty text, left as they were.')]


Locale = Literal['enUS', 'deDE', 'esES', 'esMX', 'frFR', 'itIT', 'jaJP', 'koKR', 'plPL',
                 'ptBR', 'ruRU', 'thTH', 'zhCN', 'zhTW']


class LocaleReport(TypedDict):
    applied: Annotated[int, Field(description='Strings written in the translation.')]
    empty: Annotated[int, Field(description=(
        'Keys given with an empty text; the table keeps the map\'s text for them.'))]
    not_written: Annotated[list[str], Field(description=(
        'Keys whose text in the map is empty, so no table can replace it.'))]
    member: Annotated[str, Field(description='The string table written.')]


class AddLocaleTablesResult(TypedDict):
    path: Annotated[str | None, Field(description='The map written; null for a dry run.')]
    source: str
    dry_run: bool
    locales: Annotated[dict[str, LocaleReport], Field(description='Per locale.')]
    externalized: Annotated[int, Field(description=(
        'Inline texts of the object data and map info moved into war3map.wts, since a '
        'table only replaces texts with a TRIGSTR_ reference.'))]
    changed: Annotated[list[str], Field(description='Members written or added.')]
    overwrote_source: NotRequired[bool]
    changed_members: NotRequired[list[str]]


ConvertMode = Literal['slk', 'obj']


class ConvertMapResult(TypedDict):
    path: Annotated[str | None, Field(description='The map written; null for a dry run.')]
    source: str
    dry_run: bool
    mode: str
    files: Annotated[dict[str, str], Field(description=(
        'Per object file, what was done: converted with the tables written and the objects '
        'that keep fields only the object file can hold, rebuilt from the tables, or kept '
        'and why.'))]
    added: Annotated[list[str], Field(description='Members added, such as Units\\UnitData.slk.')]
    removed: Annotated[list[str], Field(description='Members removed.')]
    changed: Annotated[list[str], Field(description='Members rewritten.')]
    overwrote_source: NotRequired[bool]
    changed_members: NotRequired[list[str]]


CampaignPart = Literal['objects', 'interface', 'constants', 'imports']


class CampaignMap(TypedDict):
    path: Annotated[str, Field(description='The map written.')]
    mission: Annotated[int, Field(description=(
        "The mission index: the map's place in war3campaign.w3f's map list, from 1."))]
    member: Annotated[str, Field(description='The map\'s name in the campaign.')]
    title: Annotated[str, Field(description=(
        "The chapter and title of the map's campaign button, or the map's own name "
        'when no button names it.'))]
    renamed: Annotated[bool, Field(description='Whether war3map.w3i took the title as the map name.')]
    replaced: Annotated[bool, Field(description='Whether a file of that name was there before.')]
    copied: Annotated[list[str], Field(description='Members copied from the campaign.')]
    strings: Annotated[int, Field(description='Campaign strings copied into war3map.wts.')]
    renumbered: Annotated[int, Field(description=(
        'Of those, the strings given a new number because the map used theirs.'))]
    objects: Annotated[dict[str, list[str]], Field(description=(
        'Per object file, the rawcodes both had, where the map\'s own object was kept.'))]
    notes: list[str]


class SplitCampaignResult(TypedDict):
    source: Annotated[str, Field(description='The campaign read.')]
    out_dir: Annotated[str, Field(description='The folder the maps were written to.')]
    parts: list[str]
    maps: list[CampaignMap]


OptimizePass = Literal['remove_unused_objects', 'computed_text', 'mdx_squeeze', 'remove_we_only']


# 'pass' is a Python keyword, so this type is written the functional way.
PassReport = TypedDict('PassReport', {
    'pass': Annotated[str, Field(description='The pass run.')],
    'summary': Annotated[str, Field(description='What it did, in a few words.')],
    'details': Annotated[dict[str, Any], Field(description=(
        'removed: the objects (by file type) or files removed; squeezed: the models '
        'squeezed.'))]})


class OptimizeMapResult(TypedDict):
    path: Annotated[str | None, Field(description='The map written; null for a dry run.')]
    source: str
    dry_run: bool
    passes: list[PassReport]
    members_before: Annotated[int, Field(description='Bytes of all members, unpacked, before.')]
    members_after: Annotated[int, Field(description='Bytes of all members, unpacked, after.')]
    changed: Annotated[list[str], Field(description='Members rewritten.')]
    removed: Annotated[list[str], Field(description='Members removed.')]
    overwrote_source: NotRequired[bool]
    changed_members: NotRequired[list[str]]
    file_size_before: NotRequired[Annotated[int, Field(description='Size of the map file read.')]]
    file_size_after: NotRequired[Annotated[int, Field(description='Size of the map file written.')]]


class ModelSummary(TypedDict):
    name: str | None
    format: str
    version: int | None
    geosets: int
    sequences: list[ModelSequence]
    textures: list[ModelTexture]


class ModelReplace(TypedDict):
    old: Annotated[str, Field(description=(
        'Text of the MDL that model_text gives; it must be found exactly once.'))]
    new: Annotated[str, Field(description='The text to put in its place.')]


class EditModelResult(TypedDict):
    path: Annotated[str, Field(description='The map or model file written.')]
    source: Annotated[str, Field(description='The map or model file read.')]
    overwrote_source: bool
    member: Annotated[str | None, Field(description='The model inside the map, or null.')]
    size: Annotated[int, Field(description='Bytes of the model written.')]
    before: Annotated[ModelSummary, Field(description='The model as it was.')]
    after: Annotated[ModelSummary, Field(description=(
        'The model written; compare with before to see that only what was meant changed.'))]
    changed_members: NotRequired[list[str]]


RepairPass = Literal['unit_skins', 'ability_levels']


class RepairMapResult(TypedDict):
    path: Annotated[str | None, Field(description=(
        'The map written; null for a dry run or when no pass changed anything.'))]
    source: str
    dry_run: bool
    passes: Annotated[list[PassReport], Field(description=(
        'Per pass, its summary and its report. unit_skins: tables (per old table, the '
        'columns moved and its rows) and skins (per skin file, keys written, kept because '
        'the map already has them, and left out as the game\'s own value). '
        'ability_levels: abilities ({object id: {column: [levels written]}}) and values.'))]
    changed: Annotated[list[str], Field(description='Members the passes rewrite or add.')]
    overwrote_source: NotRequired[bool]
    changed_members: NotRequired[list[str]]


TransferConflict = Literal['source', 'target', 'remap']


class TransferredObjects(TypedDict):
    type: str
    member: Annotated[str, Field(description='war3map.w3u, war3mapSkin.w3u, ...')]
    added: Annotated[int, Field(description=(
        'Source objects copied in with no conflict.'))]
    replaced: Annotated[list[str], Field(description=(
        'Rawcodes both maps had, where the source object replaced the target one.'))]
    kept: Annotated[list[str], Field(description=(
        'Rawcodes both maps had, where the target kept its own object.'))]
    remapped: Annotated[dict[str, str], Field(description=(
        'With remap, source rawcode to the new rawcode it took.'))]


class TransferObjectsResult(TypedDict):
    path: Annotated[str | None, Field(description=(
        'The map written; null for a dry run or when nothing changed.'))]
    source: Annotated[str, Field(description='The target map the objects went into.')]
    from_map: Annotated[str, Field(description='The map the objects came from.')]
    dry_run: bool
    objects: list[TransferredObjects]
    strings: Annotated[dict[str, int], Field(description=(
        'Source war3map.wts string number to the number it has in the target, for each '
        'string the copied objects use.'))]
    changed: Annotated[list[str], Field(description='Members the transfer rewrites or adds.')]
    overwrote_source: NotRequired[bool]
    changed_members: NotRequired[list[str]]


IconObjectType = Literal['w3u', 'w3t', 'w3a', 'w3h']
IconKind = Literal['', 'active', 'passive', 'autocast', 'none']
IconStyle = Literal['classic', 'reforged', 'none']


class SetIconResult(EditResult):
    icon: Annotated[str, Field(description='The icon imported and set on the object.')]
    disabled: Annotated[str | None, Field(description=(
        'Its disabled version, where the game looks for it; null for a buff.'))]
    kind: Annotated[str, Field(description='active, passive, autocast or none.')]
    field: Annotated[str, Field(description='The icon field set: uico, iico, aart or fart.')]
    warnings: list[str]


LoadingLayout = Literal['classic', 'reforged']


class SetLoadingScreenResult(EditResult):
    model: Annotated[str, Field(description='The model the map info now points at.')]
    layout: str
    added: Annotated[list[str], Field(description='Members imported.')]
    replaced: Annotated[list[str], Field(description='Members of the same name replaced.')]
    map_info: Annotated[dict[str, Any], Field(description=(
        'The war3map.w3i fields set: the model path, and the id -1 for a custom screen.'))]


class EditObjectsResult(EditResult):
    object_type: str
    created: list[str]
    changed: list[str]
    deleted: list[str]
    warnings: Annotated[list[str], Field(description=(
        'Set values past the limits of the World Editor (minimum, maximum, allowed values). '
        'The edit is written anyway, as the game takes such values.'))]


class PlacedValues(TypedDict, total=False):
    id: Annotated[str, Field(description='Type id, such as hfoo for a unit or LTlt for a tree.',
                             min_length=4, max_length=4)]
    x: float
    y: float
    z: Annotated[float, Field(description='Height; the World Editor sets it from the terrain.')]
    facing: Annotated[float, Field(description='Facing in degrees, 0 east, 90 north. New: 270.')]
    scale: Annotated[float | list[float], Field(description='One number, or [x, y, z]. New: 1.')]
    variation: int
    owner: Annotated[int, Field(description='Units: player number from 0. New: 0.')]
    hp: Annotated[int, Field(description='Units: hit points; -1 is the type default.')]
    mana: Annotated[int, Field(description='Units: mana; -1 is the type default.')]
    life: Annotated[int, Field(description='Doodads: life in percent, 0 to 255. New: 100.')]


class PlacedSelector(TypedDict, total=False):
    index: Annotated[int, Field(description='Position in the file, as placed_objects gives it.')]
    id: Annotated[str, Field(description='Every record of this type id.')]
    creation_number: Annotated[int, Field(description='Units: the editor number of one unit.')]
    editor_id: Annotated[int, Field(description='Doodads: the editor number of one doodad.')]


class PlacedChange(TypedDict):
    select: Annotated[PlacedSelector, Field(description='Exactly one of index, id, creation_number '
                                                        'or editor_id.')]
    set: PlacedValues


class PlacedAdded(TypedDict, total=False):
    index: int
    id: str
    creation_number: int
    editor_id: int


class EditPlacedResult(EditResult):
    kind: PlacedKind
    added: Annotated[list[PlacedAdded], Field(description='New records with their editor numbers.')]
    changed: Annotated[list[int], Field(description='Indices changed, in the file before the edit.')]
    deleted: Annotated[list[int], Field(description='Indices deleted, in the file before the edit.')]
    total: Annotated[int, Field(description='Records in the file after the edit.')]


EditRecordKind = Literal['regions', 'cameras', 'strings']


class RecordValues(TypedDict, total=False):
    name: Annotated[str, Field(description='Regions and cameras: the name; the script global is '
                                           'gg_rct_ or gg_cam_ and the name with _ for spaces.')]
    left: float
    right: float
    bottom: float
    top: float
    weather: Annotated[str, Field(description='Regions: a weather id such as RAhr, or empty.')]
    ambient_sound: Annotated[str, Field(description='Regions: a sound name, or empty.')]
    color: Annotated[list[int], Field(description='Regions: [red, green, blue], 0 to 255.')]
    target_x: float
    target_y: float
    z_offset: float
    rotation: Annotated[float, Field(description='Cameras: degrees. New: 90.')]
    angle_of_attack: Annotated[float, Field(description='Cameras: degrees. New: 304.')]
    distance: Annotated[float, Field(description='Cameras: new: 1650.')]
    roll: float
    field_of_view: Annotated[float, Field(description='Cameras: degrees. New: 70.')]
    far_clipping_plane: Annotated[float, Field(description='Cameras: new: 5000.')]
    near_clipping_plane: Annotated[float, Field(description='Cameras: new: 16.')]
    id: Annotated[int, Field(description='Strings: the string id (TRIGSTR_ number) to change.')]
    text: Annotated[str, Field(description='Strings: the text.')]


class RecordSelector(TypedDict, total=False):
    index: Annotated[int, Field(description='Position, as map_records gives it.')]
    name: Annotated[str, Field(description='Every record of this name.')]


class RecordChange(TypedDict, total=False):
    select: Annotated[RecordSelector, Field(description='Regions and cameras: index or name.')]
    set: RecordValues
    id: Annotated[int, Field(description='Strings: the id of the string to change.')]
    text: Annotated[str, Field(description='Strings: its new text.')]


class EditRecordsResult(EditResult):
    kind: EditRecordKind
    added: Annotated[list[dict[str, Any]], Field(description=(
        'New records: {index, name} for regions and cameras, {id, reference} for strings, '
        'where reference is the TRIGSTR_ text other files use.'))]
    changed: Annotated[list[int], Field(description='Indices (or string ids) changed.')]
    deleted: Annotated[list[int], Field(description='Indices deleted.')]


class EditScriptResult(EditResult):
    script: Annotated[str, Field(description='The script member, such as war3map.j.')]
    language: Annotated[str, Field(description='jass or lua.')]
    replaced: bool
    init_function: str | None
    issues_before: Annotated[int, Field(description='Issue findings of the script checker before.')]
    issues_after: Annotated[int, Field(description='Issue findings after; never a new one.')]


class ImportFileResult(EditResult):
    member: Annotated[str, Field(description='The file inside the map.')]
    size: Annotated[int, Field(description='Its size in bytes.')]
    replaced: Annotated[bool, Field(description='True when the map had a file of that name.')]
    listed: Annotated[bool, Field(description='True when it was added to war3map.imp.')]


class DesyncRecord(TypedDict):
    turn: int
    turns: Annotated[list[int], Field(description='The turns the record holds blocks of.')]
    blocks: int


class DesyncPlayer(TypedDict):
    slot: int
    name: str | None
    team: int
    observer: bool
    host: bool


class DesyncLeave(TypedDict):
    time_ms: int
    name: str | None
    slot: int | None
    reason: Any


class DesyncSummary(TypedDict):
    folder: str
    date: Annotated[str | None, Field(description="From the folder's name.")]
    build: NotRequired[int | None]
    game: NotRequired[str | None]
    turn: NotRequired[Annotated[int | None, Field(description='The desync turn.')]]
    map: NotRequired[str | None]
    map_hash: NotRequired[str | None]
    game_type: NotRequired[str | None]
    player_count: NotRequired[int | None]
    checksums: NotRequired[Annotated[dict[str, str], Field(description=(
        'The checksums Desync.txt gives, in hex.'))]]
    records: NotRequired[Annotated[list[DesyncRecord], Field(description=(
        'The records of the .log file, each a few turns of blocks.'))]]
    checksums_in_log: NotRequired[Annotated[dict[str, bool], Field(description=(
        "Per non-zero checksum of Desync.txt, whether this player's log has it at the "
        'desync turn.'))]]
    replay_length_ms: NotRequired[int]
    players: NotRequired[list[DesyncPlayer]]
    leaves: NotRequired[list[DesyncLeave]]
    replay_error: NotRequired[Annotated[str, Field(description=(
        'Why the replay of the folder could not be read; the desync often cuts it off.'))]]


class DesyncDifference(TypedDict):
    turn: int
    category: Annotated[str, Field(description='The block kind: gwar, cust, rand, ...')]
    index: Annotated[int, Field(description='Which block of that kind and turn, from 0.')]
    checksums: Annotated[list[str | None], Field(description=(
        "The block's checksum in each log, in hex; null when a log has no such block."))]
    first_at: Annotated[str, Field(description=(
        'Where in the block the first value differs, as kind[n]/kind[n]; empty when '
        'one log has no such block.'))]
    values: Annotated[list[str | None], Field(description=(
        'That first value in each log, in hex.'))]


class DesyncInfoResult(TypedDict):
    path: str
    summary: NotRequired[Annotated[DesyncSummary, Field(description=(
        'Given when path is a desync folder.'))]]
    other: NotRequired[str]
    differing_blocks: NotRequired[Annotated[int, Field(description=(
        'How many blocks differ in all, over every turn.'))]]
    differences: NotRequired[Annotated[list[DesyncDifference], Field(description=(
        'The differing blocks: those of the first turn apart, or all with all_turns.'))]]


class SaveInfoResult(TypedDict):
    path: str
    version: int
    build: int
    length: int
    unpacked_size: int
    blocks: int
    has_password: Annotated[bool, Field(description=(
        'Whether the save has a password; the password itself is never given.'))]
    map_path: Annotated[str, Field(description='The map path as the saving computer had it.')]
    game_name: str
    settings_map: str
    host: str
    slots: int
    game_caches: Annotated[list[str], Field(description=(
        'The game caches (.w3v) the save names, which a campaign carries between maps.'))]
    flag: NotRequired[int]
    text: NotRequired[str]
    number: NotRequired[int]
