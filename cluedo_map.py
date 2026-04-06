"""
cluedo_map.py
=============
Cluedo board data + terminal map renderer.

Press M at any point in the game to call show_map().
Requires: pip install rich

Coordinate system: (col, row), origin (0,0) = top-left of play area.
Negative coords exist only as void border tiles.
"""

from __future__ import annotations
from collections import deque
from dataclasses import dataclass, field
from typing import Optional
from rich.console import Console
from rich.text import Text

console = Console()

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

Tile = tuple[int, int]

@dataclass
class Door:
    tile: Tile
    facing: str  # "N", "S", "E", "W"

@dataclass
class Room:
    name: str
    tiles: list[Tile]
    doors: list[Door]
    secret_passage_to: Optional[str] = None

# ---------------------------------------------------------------------------
# Board data  (mapped manually tile-by-tile — do NOT edit tile coordinates)
# ---------------------------------------------------------------------------

ROOMS: dict[str, Room] = {

    "Kitchen": Room(
        name="Kitchen",
        tiles=[(0,0),(1,0),(2,0),(3,0),(4,0),(5,0),(1,1),(0,1),(2,1),(3,1),(5,1),(4,1),(5,2),(4,2),(3,2),(2,2),(1,2),(0,2),(0,4),(0,3),(1,3),(2,4),(3,4),(4,4),(5,4),(5,3),(4,3),(3,3),(2,3),(1,4),(5,5),(3,5),(2,5),(1,5)],
        doors=[Door(tile=(4,5), facing="S")],
        secret_passage_to="Study",
    ),
    "Ballroom": Room(
        name="Ballroom",
        tiles=[(10,0),(11,0),(12,0),(13,0),(8,1),(9,1),(10,1),(11,1),(12,1),(13,1),(14,1),(15,1),(8,2),(9,2),(10,2),(11,2),(12,2),(13,2),(14,2),(15,2),(8,3),(9,3),(10,3),(11,3),(12,3),(13,3),(14,3),(15,3),(9,4),(10,4),(11,4),(12,4),(13,4),(14,4),(8,5),(9,5),(10,5),(11,5),(12,5),(13,5),(14,5),(15,5),(8,6),(10,6),(11,6),(12,6),(13,6),(15,6)],
        doors=[Door(tile=(8,4), facing="W"), Door(tile=(15,4), facing="E"), Door(tile=(9,6), facing="S"), Door(tile=(14,6), facing="S")],
        secret_passage_to=None,
    ),
    "Conservatory": Room(
        name="Conservatory",
        tiles=[(18,1),(18,0),(18,2),(19,3),(19,4),(20,4),(21,4),(22,4),(22,3),(23,3),(23,2),(23,1),(23,0),(22,0),(21,0),(20,0),(19,0),(19,1),(20,1),(21,1),(22,1),(22,2),(21,2),(20,2),(19,2),(20,3),(21,3)],
        doors=[Door(tile=(18,3), facing="S")],
        secret_passage_to="Lounge",
    ),
    "Billiard Room": Room(
        name="Billiard Room",
        tiles=[(18,7),(18,9),(18,10),(18,11),(19,11),(20,11),(21,11),(22,11),(23,11),(23,10),(23,9),(23,8),(23,7),(22,7),(21,7),(20,7),(19,7),(19,8),(20,8),(21,8),(22,8),(22,9),(21,9),(20,9),(19,9),(19,10),(20,10),(21,10),(22,10)],
        doors=[Door(tile=(18,8), facing="W"), Door(tile=(22,11), facing="S")],
        secret_passage_to=None,
    ),
    "Library": Room(
        name="Library",
        tiles=[(17,14),(17,16),(18,13),(18,14),(18,15),(18,16),(18,17),(19,17),(20,17),(21,17),(22,17),(22,16),(23,16),(23,15),(23,14),(22,14),(22,13),(21,13),(20,13),(19,13),(19,14),(19,15),(19,16),(20,16),(20,15),(20,14),(21,14),(21,15),(22,15),(21,16)],
        doors=[Door(tile=(17,15), facing="W")],
        secret_passage_to=None,
    ),
    "Study": Room(
        name="Study",
        tiles=[(22,20),(23,20),(21,20),(20,20),(19,20),(18,20),(17,21),(17,22),(18,22),(18,23),(19,23),(20,23),(21,23),(22,23),(23,23),(23,22),(23,21),(22,21),(22,22),(21,22),(20,22),(20,21),(21,21),(19,21),(19,22),(18,21)],
        doors=[Door(tile=(17,20), facing="N")],
        secret_passage_to="Kitchen",
    ),
    "Hall": Room(
        name="Hall",
        tiles=[(14,22),(14,23),(13,23),(12,23),(11,23),(10,23),(9,23),(14,21),(14,20),(14,18),(14,17),(13,17),(10,17),(9,17),(9,18),(9,19),(9,20),(9,21),(9,22),(10,22),(10,21),(10,20),(10,19),(10,18),(11,18),(11,19),(11,20),(11,21),(11,22),(12,22),(12,21),(12,20),(12,19),(12,18),(13,18),(13,19),(13,22),(13,21),(13,20)],
        doors=[Door(tile=(14,19), facing="E"), Door(tile=(12,17), facing="N"), Door(tile=(11,17), facing="N")],
        secret_passage_to=None,
    ),
    "Lounge": Room(
        name="Lounge",
        tiles=[(5,23),(6,22),(6,21),(6,20),(6,19),(6,18),(5,18),(4,18),(3,18),(2,18),(1,18),(0,18),(0,19),(1,19),(1,20),(0,20),(0,21),(0,22),(0,23),(4,23),(3,23),(2,23),(1,23),(5,19),(5,20),(5,21),(5,22),(4,22),(4,21),(4,20),(4,19),(3,19),(3,20),(3,21),(3,22),(2,22),(2,21),(2,20),(2,19),(1,21),(1,22)],
        doors=[Door(tile=(6,18), facing="N")],
        secret_passage_to="Conservatory",
    ),
    "Dining Room": Room(
        name="Dining Room",
        tiles=[(0,8),(0,9),(0,10),(0,11),(0,12),(0,13),(0,14),(1,8),(1,9),(1,10),(1,11),(1,12),(1,13),(1,14),(2,8),(2,9),(2,10),(2,11),(2,12),(2,13),(3,13),(2,14),(3,8),(3,9),(3,10),(3,11),(3,12),(3,14),(4,8),(4,9),(4,10),(4,11),(4,12),(4,13),(4,14),(5,9),(5,10),(5,11),(5,12),(5,13),(5,14),(6,9),(6,10),(6,11),(6,12),(6,13),(7,9),(7,10),(7,12),(7,13),(7,14)],
        doors=[Door(tile=(6,14), facing="S"), Door(tile=(7,11), facing="E")],
        secret_passage_to=None,
    ),
    "Cellar": Room(
        name="Cellar",
        tiles=[(10,9),(10,10),(10,11),(10,12),(10,13),(10,14),(10,15),(11,15),(12,15),(13,15),(14,15),(14,14),(14,13),(14,12),(14,11),(14,10),(14,9),(13,9),(12,9),(11,9),(11,10),(11,11),(11,12),(11,13),(11,14),(12,14),(12,13),(12,12),(12,11),(12,10),(13,10),(13,11),(13,12),(13,13),(13,14)],
        doors=[],
        secret_passage_to=None,
    ),
}

# Void tiles — squares that physically do not exist on the board
VOID_TILES: set[Tile] = {
    (8,-1),(7,-1),(6,0),(6,-1),(5,-1),(4,-1),(3,-1),(2,-1),(2,-2),(1,-1),(0,-1),(-1,-1),(-2,-1),(-2,-2),(-1,-2),(0,-2),(1,-2),(3,-2),(4,-2),(5,-2),(6,-2),(7,-2),(8,-2),(9,-2),(10,-2),(11,-2),(12,-2),(13,-2),(14,-2),(15,-2),(16,-2),(17,-2),(18,-2),(19,-2),(20,-2),(21,-2),(22,-2),(23,-2),(24,-2),(25,-2),(15,-1),(13,-1),(12,-1),(11,-1),(10,-1),(16,-1),(17,-1),(17,0),(18,-1),(19,-1),(20,-1),(21,-1),(22,-1),(23,-1),(24,-1),(6,23),(8,23),(15,23),(17,23),(24,0),(24,1),(24,2),(24,3),(24,4),(24,5),(25,5),(25,6),(25,7),(25,8),(24,8),(24,9),(24,10),(24,7),(24,6),(24,11),(24,12),(24,13),(24,14),(24,15),(24,16),(24,17),(24,18),(24,19),(24,20),(24,21),(24,22),(24,23),(24,24),(24,25),(23,19),(23,17),(23,4),(23,6),(23,13),(23,12),(25,-1),(25,0),(25,1),(25,2),(25,3),(25,4),(25,9),(25,10),(25,11),(25,12),(25,13),(25,14),(25,15),(25,16),(25,17),(25,18),(25,19),(25,20),(25,21),(25,22),(25,23),(25,24),(25,25),(23,25),(22,25),(21,25),(20,25),(19,25),(18,25),(17,25),(16,25),(15,25),(14,25),(13,25),(12,25),(11,25),(10,25),(9,25),(8,25),(7,25),(6,25),(5,25),(4,25),(3,25),(2,25),(1,25),(0,25),(-1,25),(-2,25),(-2,24),(-1,24),(0,24),(1,24),(2,24),(3,24),(4,24),(5,24),(6,24),(7,24),(8,24),(9,24),(10,24),(11,24),(12,24),(13,24),(14,24),(15,24),(16,24),(17,24),(18,24),(19,24),(20,24),(21,24),(22,24),(23,24),(-2,0),(-2,1),(-2,2),(-2,3),(-2,4),(-2,5),(-2,6),(-2,7),(-2,8),(-2,9),(-2,10),(-1,10),(-1,11),(-1,12),(-1,13),(-1,14),(-1,15),(-1,16),(-1,17),(-2,12),(-2,11),(-2,13),(-2,14),(-2,15),(-2,16),(-2,17),(-2,18),(-2,19),(-2,20),(-2,21),(-2,22),(-2,23),(-1,23),(-1,22),(-1,21),(-1,20),(-1,19),(-1,18),(-1,9),(-1,8),(-1,7),(-1,6),(-1,5),(-1,4),(-1,3),(-1,2),(-1,1),(-1,0),(0,5),(0,7),(0,15),(0,17)
}

# Starting positions
STARTING_POSITIONS: dict[str, Tile] = {
    "Mrs. White":      (9,  -1),
    "Reverend Green":  (14, -1),
    "Colonel Mustard": (0,  16),
    "Professor Plum":  (23, 18),
    "Miss Scarlett":   (7,  23),
    "Mrs. Peacock":    (23,  5),
}

WEAPONS = ["Candlestick", "Knife", "Lead Pipe", "Revolver", "Rope", "Wrench"]
SUSPECTS = list(STARTING_POSITIONS.keys())

# ---------------------------------------------------------------------------
# Pre-built lookup tables  (built once at import time)
# ---------------------------------------------------------------------------

_TILE_TO_ROOM: dict[Tile, str] = {}
_DOOR_TO_ROOM: dict[Tile, Door] = {}

for _room in ROOMS.values():
    for _tile in _room.tiles:
        _TILE_TO_ROOM[_tile] = _room.name
    for _door in _room.doors:
        _DOOR_TO_ROOM[_door.tile] = _door

_DOOR_TILE_TO_ROOM_NAME: dict[Tile, str] = {}
for _room in ROOMS.values():
    for _door in _room.doors:
        _DOOR_TILE_TO_ROOM_NAME[_door.tile] = _room.name

def get_room_at(tile: Tile) -> Optional[str]:
    """Return room name if tile is inside a room, else None."""
    return _TILE_TO_ROOM.get(tile)

def get_door_at(tile: Tile) -> Optional[Door]:
    """Return Door if tile is a door, else None."""
    return _DOOR_TO_ROOM.get(tile)

def is_void(tile: Tile) -> bool:
    return tile in VOID_TILES

def get_secret_passage(room_name: str) -> Optional[str]:
    return ROOMS[room_name].secret_passage_to if room_name in ROOMS else None

# ---------------------------------------------------------------------------
# Rich colour map
# ---------------------------------------------------------------------------
# Each room gets a rich background colour style.
# Format: "on <rich_colour>"  — these are 256-colour terminal codes.

ROOM_STYLES: dict[str, str] = {
    "Kitchen":      "on steel_blue1",
    "Ballroom":     "on dark_sea_green2",
    "Conservatory": "on light_salmon1",
    "Billiard Room":"on dark_olive_green2",
    "Library":      "on wheat1",
    "Study":        "on plum2",
    "Hall":         "on light_steel_blue1",
    "Lounge":       "on gold1",
    "Dining Room":  "on orange1",
    "Cellar":       "on grey70",
}

CORRIDOR_STYLE = ""           # default terminal bg
VOID_STYLE     = "on grey3"   # near-black
DOOR_STYLE     = "on red3"

# Suspect token colours (foreground, shown on top of room/corridor bg)
SUSPECT_COLOURS: dict[str, str] = {
    "Miss Scarlett":   "bold red",
    "Colonel Mustard": "bold yellow",
    "Mrs. White":      "bold white",
    "Reverend Green":  "bold green",
    "Mrs. Peacock":    "bold blue",
    "Professor Plum":  "bold magenta",
}

# Two-char tokens for each suspect
SUSPECT_TOKENS: dict[str, str] = {
    "Miss Scarlett":   "SC",
    "Colonel Mustard": "MU",
    "Mrs. White":      "WH",
    "Reverend Green":  "GR",
    "Mrs. Peacock":    "PE",
    "Professor Plum":  "PL",
}

# ---------------------------------------------------------------------------
# Map renderer
# ---------------------------------------------------------------------------

# Board display bounds — covers all non-void play area plus a 1-tile margin
_MIN_COL, _MAX_COL = -1, 24
_MIN_ROW, _MAX_ROW = -1, 24


def show_map(character_positions: Optional[dict[str, Tile]] = None) -> None:
    """
    Render the full Cluedo board to the terminal using rich.

    Args:
        character_positions: dict mapping suspect name -> current (col, row).
                             If None, shows board with no characters.

    Usage:
        from cluedo_map import show_map
        # During a game, call when player presses M:
        show_map({"Miss Scarlett": (7, 8), "Colonel Mustard": (0, 16)})
    """
    if character_positions is None:
        character_positions = {}

    # Build reverse lookup: tile -> list of suspect tokens on it
    tokens_at: dict[Tile, list[str]] = {}
    for name, pos in character_positions.items():
        tokens_at.setdefault(pos, []).append(name)

    console.print()
    console.rule("[bold]Cluedo Board[/bold]")

    for row in range(_MIN_ROW, _MAX_ROW + 1):
        line = Text()
        for col in range(_MIN_COL, _MAX_COL + 1):
            tile = (col, row)

            # Determine background style for this tile
            if is_void(tile):
                bg = VOID_STYLE
            elif get_door_at(tile):
                bg = DOOR_STYLE
            elif get_room_at(tile):
                bg = ROOM_STYLES.get(get_room_at(tile), "")
            else:
                bg = CORRIDOR_STYLE

            # Determine the 2-char cell content
            suspects_here = tokens_at.get(tile, [])
            if suspects_here:
                # If multiple suspects on same tile, show first two initials
                token = SUSPECT_TOKENS[suspects_here[0]]
                fg = SUSPECT_COLOURS[suspects_here[0]]
                style = f"{fg} {bg}".strip()
                cell = token
            elif is_void(tile):
                style = bg
                cell = "  "
            elif get_door_at(tile):
                door = get_door_at(tile)
                style = f"bold white {bg}"
                # Show arrow based on facing direction
                arrows = {"N": "↑↑", "S": "↓↓", "E": "→→", "W": "←←"}
                cell = arrows.get(door.facing, "██")
            elif get_room_at(tile):
                style = bg
                cell = "  "
            else:
                # Corridor
                style = ""
                cell = "░░"

            line.append(cell, style=style)

        console.print(line)

    console.rule()
    _print_legend(character_positions)
    console.print()


def _print_legend(character_positions: dict[str, Tile]) -> None:
    """Print a compact legend below the map."""
    console.print()
    console.print("[bold]Rooms:[/bold]", end="  ")
    for room_name, style in ROOM_STYLES.items():
        console.print(Text(f" {room_name[:3]} ", style=style), end=" ")
    console.print()

    console.print(Text(" ↓↓ ", style="bold white on red3"), end=" ")
    console.print("[dim]Door    [/dim]", end="")
    console.print(Text(" ░░ ", style=""), end=" ")
    console.print("[dim]Corridor    [/dim]", end="")
    console.print(Text("    ", style="on grey3"), end=" ")
    console.print("[dim]Void[/dim]")

    if character_positions:
        console.print()
        console.print("[bold]Characters:[/bold]")
        for name, pos in character_positions.items():
            token = SUSPECT_TOKENS[name]
            colour = SUSPECT_COLOURS[name]
            room = get_room_at(pos)
            location = room if room else f"corridor {pos}"
            console.print(f"  [{colour}]{token}[/{colour}] {name:20s} → {location}")

    # Secret passages reminder
    console.print()
    console.print("[dim]Secret passages: Kitchen ↔ Study   |   Conservatory ↔ Lounge[/dim]")


# ---------------------------------------------------------------------------
# Helpers for external map integration
# ---------------------------------------------------------------------------

def bfs_reachable(
    start_tile: Optional[Tile] = None,
    start_room: Optional[str] = None,
    steps: int = 0,
) -> tuple:
    """
    BFS on the cluedo_map tile graph.

    Args:
        start_tile: (col, row) if the character is in the corridor.
        start_room: room name if the character is currently inside a room.
        steps: dice roll — number of movement steps available.

    Returns:
        reachable_tiles: set of corridor + door tiles reachable within `steps` moves.
        reachable_rooms: list of (room_name, distance) sorted by distance.
                         Distance = steps used to reach that room's door tile.

    Movement rules applied:
        - Room interior tiles are walls (blocked).  Entry is through door tiles only.
        - If starting inside a room, each exit door costs 1 step to reach.
        - Stepping onto a door tile = entering that room (the BFS does not continue
          past a door into the room interior).
        - Secret passages are added separately: costs the full turn (distance = steps).
    """
    reachable_tiles: set = set()
    rooms_found: dict    = {}   # room_name -> min distance

    visited: dict = {}   # tile -> min cost to reach
    queue:   deque = deque()

    if start_room and start_room in ROOMS:
        # Starting inside a room: exit through any of its doors (costs 1 step each)
        if steps >= 1:
            for door in ROOMS[start_room].doors:
                dt = door.tile
                if dt not in visited or visited[dt] > 1:
                    visited[dt] = 1
                    queue.append((dt, 1))
    elif start_tile is not None and not is_void(start_tile):
        visited[start_tile] = 0
        queue.append((start_tile, 0))

    while queue:
        tile, cost = queue.popleft()

        # Discard stale BFS entries
        if visited.get(tile, float('inf')) < cost:
            continue

        reachable_tiles.add(tile)

        # If this tile is a door, record the room it leads into
        room_name = _DOOR_TILE_TO_ROOM_NAME.get(tile)
        if room_name and room_name != start_room:
            if room_name not in rooms_found or rooms_found[room_name] > cost:
                rooms_found[room_name] = cost

        if cost >= steps:
            continue

        col, row = tile
        for dc, dr in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
            nb = (col + dc, row + dr)

            if is_void(nb):
                continue
            # Room interior tiles are walls — only door tiles are passable
            if get_room_at(nb) is not None:
                continue

            new_cost = cost + 1
            if visited.get(nb, float('inf')) <= new_cost:
                continue

            visited[nb] = new_cost
            queue.append((nb, new_cost))

    # Secret passage: using it costs the full turn
    if start_room:
        passage = get_secret_passage(start_room)
        if passage and passage not in rooms_found:
            rooms_found[passage] = steps

    reachable_rooms = sorted(rooms_found.items(), key=lambda x: x[1])
    return reachable_tiles, reachable_rooms


def get_room_display_tile(room_name: str) -> Optional[Tile]:
    """Return a representative interior tile for placing a character token in a room."""
    room = ROOMS.get(room_name)
    if not room or not room.tiles:
        return None
    return room.tiles[len(room.tiles) // 2]


def get_room_all_tiles(room_name: str) -> set:
    """Return all interior tiles for a room as a set (used for full-room highlighting)."""
    room = ROOMS.get(room_name)
    if not room:
        return set()
    return set(room.tiles)


def show_map_highlighted(
    character_positions: Optional[dict[str, Tile]] = None,
    blue_tiles: Optional[set] = None,
    green_tiles: Optional[set] = None,
) -> None:
    """
    Render the Cluedo board with custom tile highlights.

    Args:
        character_positions: dict mapping suspect name -> (col, row) tile.
        blue_tiles:  Set of tiles rendered with blue background  (player's position).
        green_tiles: Set of tiles rendered with green background (suggested destination).
    """
    if character_positions is None:
        character_positions = {}
    _blue  = blue_tiles  or set()
    _green = green_tiles or set()

    tokens_at: dict[Tile, list[str]] = {}
    for name, pos in character_positions.items():
        tokens_at.setdefault(pos, []).append(name)

    console.print()
    console.rule("[bold]Cluedo Board[/bold]")

    for row in range(_MIN_ROW, _MAX_ROW + 1):
        line = Text()
        for col in range(_MIN_COL, _MAX_COL + 1):
            tile = (col, row)

            # Void tiles are always void — highlights never override them
            if is_void(tile):
                bg = VOID_STYLE
            elif tile in _blue:
                bg = "on blue"
            elif tile in _green:
                bg = "on dark_green"
            elif get_door_at(tile):
                bg = DOOR_STYLE
            elif get_room_at(tile):
                bg = ROOM_STYLES.get(get_room_at(tile), "")
            else:
                bg = CORRIDOR_STYLE

            suspects_here = tokens_at.get(tile, [])
            if suspects_here:
                token = SUSPECT_TOKENS[suspects_here[0]]
                fg    = SUSPECT_COLOURS[suspects_here[0]]
                style = f"{fg} {bg}".strip()
                cell  = token
            elif is_void(tile):
                style = bg
                cell  = "  "
            elif get_door_at(tile):
                door   = get_door_at(tile)
                style  = f"bold white {bg}"
                arrows = {"N": "↑↑", "S": "↓↓", "E": "→→", "W": "←←"}
                cell   = arrows.get(door.facing, "██")
            elif get_room_at(tile):
                style = bg
                cell  = "  "
            else:
                # Corridor tile
                if tile in _blue or tile in _green:
                    style = bg
                    cell  = "  "
                else:
                    style = ""
                    cell  = "░░"

            line.append(cell, style=style)

        console.print(line)

    console.rule()
    _print_legend(character_positions)

    # Highlight legend
    if _blue or _green:
        console.print()
        if _blue:
            console.print(Text("  ██  ", style="on blue"), end=" ")
            console.print("[dim]Your position   [/dim]", end="")
        if _green:
            console.print(Text("  ██  ", style="on dark_green"), end=" ")
            console.print("[dim]Suggested destination[/dim]")
        else:
            console.print()
    console.print()


# ---------------------------------------------------------------------------
# Standalone test — run this file directly to see the board
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # Show board with suspects at their starting positions
    show_map(STARTING_POSITIONS)
