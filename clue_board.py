"""
Clue Board — ASCII map, pathfinding, movement advice, clue card logic.

Board is 24x25 squares (standard Clue).
Rooms occupy fixed rectangular regions. Corridors connect them.
Secret passages: Kitchen<->Study, Conservatory<->Lounge (corner rooms).
"""

from collections import deque

# ── Colors ────────────────────────────────────────────────────────────────────
G = "\033[92m"; R = "\033[91m"; C = "\033[96m"
B = "\033[1m";  D = "\033[2m";  X = "\033[0m"
def clr(t, *codes): return "".join(codes) + str(t) + X

# ── Room definitions ──────────────────────────────────────────────────────────
# Each room: (row_min, row_max, col_min, col_max) — 0-indexed, inclusive
# Board is 25 rows x 24 cols
ROOM_BOUNDS = {
    "Study":        (0,  3,  0,  6),
    "Hall":         (0,  6,  9, 14),
    "Lounge":       (0,  3, 17, 23),
    "Library":      (6, 11,  0,  5),
    "Billiard Room":(8, 12,  9, 14),
    "Dining Room":  (9, 14, 17, 23),
    "Conservatory": (14,18,  0,  5),
    "Ballroom":     (17,23,  8, 16),
    "Kitchen":      (18,23, 18, 23),
}

# Door positions: (row, col) of the corridor cell just outside the door
# These are the squares adjacent to the room that a player enters from
ROOM_DOORS = {
    "Study":         [(4, 4)],
    "Hall":          [(7, 11), (7, 13)],
    "Lounge":        [(4, 17)],
    "Library":       [(5, 6), (8, 6)],
    "Billiard Room": [(7, 10), (12, 12)],
    "Dining Room":   [(9, 16), (14, 17)],
    "Conservatory":  [(14, 5), (18, 5)],
    "Ballroom":      [(16, 9), (16, 14), (23, 11), (23, 13)],
    "Kitchen":       [(17, 20)],
}

# Secret passages (corner rooms)
SECRET_PASSAGES = {
    "Study": "Kitchen",
    "Kitchen": "Study",
    "Lounge": "Conservatory",
    "Conservatory": "Lounge",
}

# Starting positions for each character token (row, col)
CHARACTER_STARTS = {
    "Miss Scarlett": (7, 23),
    "Col. Mustard":  (0, 17),
    "Mrs. White":    (24, 9),
    "Mr. Green":     (24, 14),
    "Mrs. Peacock":  (18, 0),
    "Prof. Plum":    (0, 7),
}

# ── Board grid ────────────────────────────────────────────────────────────────
ROWS = 25
COLS = 24

def _build_walkable():
    """Return set of (r,c) cells that are walkable (corridor or room interior)."""
    walkable = set()
    # Mark room interiors
    for room, (r0, r1, c0, c1) in ROOM_BOUNDS.items():
        for r in range(r0, r1+1):
            for c in range(c0, c1+1):
                walkable.add((r, c))
    # Corridors: everything not in the impassable center (cellar) is walkable
    # Cellar is roughly rows 10-14, cols 10-13
    cellar = set()
    for r in range(10, 15):
        for c in range(10, 14):
            cellar.add((r, c))
    for r in range(ROWS):
        for c in range(COLS):
            if (r, c) not in cellar:
                walkable.add((r, c))
    return walkable

WALKABLE = _build_walkable()

def _cell_room(r, c):
    """Return room name if (r,c) is inside a room, else None."""
    for room, (r0, r1, c0, c1) in ROOM_BOUNDS.items():
        if r0 <= r <= r1 and c0 <= c <= c1:
            return room
    return None

def bfs_distance(start_room, target_room):
    """
    Return minimum steps from nearest door of start_room to
    nearest door of target_room, using BFS on the corridor graph.
    Returns None if unreachable.
    If start_room is None, treat start as a generic corridor (distance unknown).
    """
    if start_room == target_room:
        return 0
    if start_room is None:
        return None

    # Start from all door squares of start_room
    starts = set()
    for door in ROOM_DOORS.get(start_room, []):
        starts.add(door)

    # Target: any door square of target_room
    targets = set()
    for door in ROOM_DOORS.get(target_room, []):
        targets.add(door)

    if not starts or not targets:
        return None

    # BFS through corridor cells (not through room interiors except start/end)
    visited = set(starts)
    queue = deque((s, 0) for s in starts)
    room_cells = set()
    for r_name, (r0, r1, c0, c1) in ROOM_BOUNDS.items():
        if r_name not in (start_room, target_room):
            for r in range(r0, r1+1):
                for c in range(c0, c1+1):
                    room_cells.add((r, c))

    while queue:
        (r, c), dist = queue.popleft()
        if (r, c) in targets:
            return dist
        for dr, dc in [(-1,0),(1,0),(0,-1),(0,1)]:
            nr, nc = r+dr, c+dc
            if (nr, nc) in WALKABLE and (nr, nc) not in visited and (nr, nc) not in room_cells:
                visited.add((nr, nc))
                queue.append(((nr, nc), dist+1))
    return None

def reachable_rooms(current_room, roll):
    """
    Return list of rooms reachable in exactly `roll` steps from current_room.
    Includes secret passage rooms (always reachable if in corner room, cost=0 extra).
    """
    reachable = []
    for room in ROOM_BOUNDS:
        if room == current_room:
            continue
        dist = bfs_distance(current_room, room)
        if dist is not None and dist <= roll:
            reachable.append((room, dist))
    # Secret passage
    if current_room in SECRET_PASSAGES:
        passage_dest = SECRET_PASSAGES[current_room]
        if passage_dest not in [r for r, _ in reachable]:
            reachable.append((passage_dest, 0))  # free via passage
    return sorted(reachable, key=lambda x: x[1])

def best_room_to_visit(current_room, roll, unknown_rooms):
    """
    Given current room and roll, return the best reachable room to visit
    (prioritizing rooms that are still unknown/unconfirmed).
    Returns (room, distance, via_passage) or None.
    """
    reachable = reachable_rooms(current_room, roll)
    # Filter to only unknown rooms (ones we still want info about)
    unknowns_reachable = [(r, d) for r, d in reachable if r in unknown_rooms]
    if unknowns_reachable:
        return unknowns_reachable[0][0], unknowns_reachable[0][1], unknowns_reachable[0][1] == 0
    # Fall back to any reachable room
    if reachable:
        return reachable[0][0], reachable[0][1], reachable[0][1] == 0
    return None, None, False


def bfs_from_pos(start_rc: tuple, roll: int) -> list:
    """
    Return list of (room, dist) reachable in at most `roll` steps
    from corridor position start_rc. Does not walk through room interiors.
    """
    room_cells: dict = {}
    for room, (r0, r1, c0, c1) in ROOM_BOUNDS.items():
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                room_cells[(r, c)] = room

    reachable: list  = []
    entered:   set   = set()
    visited:   set   = {start_rc}
    queue            = deque([(start_rc, 0)])

    while queue:
        (r, c), dist = queue.popleft()
        if dist >= roll:
            continue
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = r + dr, c + dc
            nrc = (nr, nc)
            if nrc not in WALKABLE or nrc in visited:
                continue
            room = room_cells.get(nrc)
            if room and room not in entered:
                entered.add(room)
                reachable.append((room, dist + 1))
                # Don't walk further through room interiors
            elif not room:
                visited.add(nrc)
                queue.append((nrc, dist + 1))

    return reachable


def advance_toward_room(start_rc: tuple, target_room: str, steps: int) -> tuple:
    """
    Return new (row, col) after taking up to `steps` corridor steps toward
    the nearest door of target_room. Returns start_rc if unreachable or steps=0.
    """
    doors = ROOM_DOORS.get(target_room, [])
    if not doors or steps <= 0:
        return start_rc

    room_cells: set = set()
    for _, (r0, r1, c0, c1) in ROOM_BOUNDS.items():
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                room_cells.add((r, c))

    target_set         = {tuple(d) for d in doors}
    visited: dict      = {start_rc: None}
    queue              = deque([start_rc])
    found: tuple | None = None

    while queue:
        rc = queue.popleft()
        if rc in target_set:
            found = rc
            break
        r, c = rc
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nrc = (r + dr, c + dc)
            if nrc in WALKABLE and nrc not in visited and nrc not in room_cells:
                visited[nrc] = rc
                queue.append(nrc)

    if not found:
        return start_rc

    # Reconstruct corridor path from start to door
    path: list = []
    cur = found
    while cur != start_rc:
        path.append(cur)
        cur = visited[cur]
    path.reverse()

    return path[min(steps, len(path)) - 1] if path else start_rc

# ── ASCII Board ───────────────────────────────────────────────────────────────
# Room abbreviations for the map (max 4 chars)
ROOM_ABBR = {
    "Study":         "STDY",
    "Hall":          "HALL",
    "Lounge":        "LNGE",
    "Library":       "LIB ",
    "Billiard Room": "BILL",
    "Dining Room":   "DINE",
    "Conservatory":  "CONS",
    "Ballroom":      "BALL",
    "Kitchen":       "KTCH",
}

def render_board(player_room=None, highlighted_rooms=None, player_positions=None):
    """
    Render a compact ASCII board.
    player_room       = room to highlight green (unused by map view, kept for compat)
    highlighted_rooms = list of rooms to highlight as targets
    player_positions  = {room: [player_name, ...]} — tokens shown inside each room cell
    """
    HL = highlighted_rooms or []
    PP = player_positions or {}

    layout = [
        ["Study",        "Hall",          "Lounge"],
        ["Library",      "Billiard Room", "Dining Room"],
        ["Conservatory", "Ballroom",      "Kitchen"],
    ]
    passages = {
        "Study":        "↔ Kitchen",
        "Kitchen":      "↔ Study",
        "Lounge":       "↔ Conservatory",
        "Conservatory": "↔ Lounge",
    }

    cell_w = 16
    sep     = "─" * cell_w
    line    = f"┼{sep}┼{sep}┼{sep}┼"
    top     = f"┌{sep}┬{sep}┬{sep}┐"
    bot     = f"└{sep}┴{sep}┴{sep}┘"

    lines = []
    lines.append(top)
    for ri, row in enumerate(layout):
        # Name row
        name_row = "│"
        for room in row:
            name = room[:cell_w-2]
            pad  = cell_w - 2 - len(name)
            cell = f" {name}{' '*pad} "
            if room == player_room:
                cell_str = clr(cell, G, B)
            elif room in HL:
                cell_str = clr(cell, C, B)
            else:
                cell_str = cell
            name_row += cell_str + "│"
        lines.append(name_row)

        # Passage / info row
        info_row = "│"
        for room in row:
            passage = passages.get(room, "")
            cell    = f" {passage:<{cell_w-2}} "
            if room == player_room:
                info_row += clr(cell, G) + "│"
            elif room in HL:
                info_row += clr(cell, C) + "│"
            else:
                info_row += clr(cell, D) + "│"
        lines.append(info_row)

        # Player tokens row — show first letter of each player's name in that room
        token_row = "│"
        for room in row:
            tokens = PP.get(room, [])
            token_str = " ".join(clr(n[0], C, B) for n in tokens) if tokens else ""
            # raw length for padding (ANSI codes don't count toward visible width)
            raw_len   = len(" ".join(n[0] for n in tokens)) if tokens else 0
            pad       = cell_w - 2 - raw_len
            token_row += f" {token_str}{' ' * pad} │"
        lines.append(token_row)

        if ri < 2:
            lines.append(line)
    lines.append(bot)

    return "\n".join(lines)


# ── Full-grid board renderer (image-accurate layout) ─────────────────────────
# Image layout: Kitchen=top-left, Ballroom=top-center, Conservatory=top-right,
#               Dining Room=left, Billiard Room=right-upper, Library=right-lower,
#               Lounge=bottom-left, Hall=bottom-center, Study=bottom-right.
# This is 180° rotated from the internal code coordinate system.

_ROOM_COL = {
    "Kitchen":       "\033[91m",   # bright red
    "Ballroom":      "\033[93m",   # bright yellow
    "Conservatory":  "\033[92m",   # bright green
    "Dining Room":   "\033[35m",   # magenta
    "Billiard Room": "\033[34m",   # blue
    "Library":       "\033[32m",   # green
    "Lounge":        "\033[31m",   # red
    "Hall":          "\033[36m",   # cyan
    "Study":         "\033[33m",   # yellow
}
_ROOM_CODE = {
    "Kitchen":       "KT",
    "Ballroom":      "BA",
    "Conservatory":  "CO",
    "Dining Room":   "DR",
    "Billiard Room": "BR",
    "Library":       "LB",
    "Lounge":        "LG",
    "Hall":          "HL",
    "Study":         "SD",
}

# Display-coordinate room bounds  (row_start, row_end, col_start, col_end) inclusive
# Board canvas: 33 rows × 64 cols (rows 0-32, cols 0-63)
_DISP_ROOMS = {
    "Kitchen":       ( 1,  5,  1, 14),
    "Ballroom":      ( 1, 10, 18, 42),
    "Conservatory":  ( 1,  6, 46, 62),
    "Dining Room":   ( 7, 20,  1, 14),
    "Billiard Room": ( 8, 14, 46, 62),
    "Library":       (16, 21, 46, 62),
    "Lounge":        (23, 29,  1, 14),
    "Hall":          (22, 31, 18, 42),
    "Study":         (23, 29, 46, 62),
}
_DISP_CELLAR = (12, 18, 24, 36)   # rows 12-18, cols 24-36

# Character starting positions on display canvas and their piece colours
_CHAR_DISP = {
    "Mrs. White":    (( 0, 21), "\033[97m", "W"),   # white, above Ballroom left door
    "Mr. Green":     (( 0, 37), "\033[92m", "G"),   # green, above Ballroom right door
    "Miss Scarlett": ((32, 28), "\033[91m", "S"),   # red, below Hall
    "Col. Mustard":  ((14,  0), "\033[93m", "M"),   # yellow, left edge
    "Mrs. Peacock":  (( 7, 63), "\033[94m", "P"),   # blue, right edge
    "Prof. Plum":    ((22, 63), "\033[35m", "L"),   # purple, right edge
}


def render_board_full(player_positions=None, corridor_positions=None):
    """
    Render the Clue board as ASCII art that exactly matches the physical game image.
    Layout: Kitchen=top-left … Study=bottom-right (180° from internal code coords).
    Canvas: 33 rows × 64 cols.

    player_positions   = {room: [player_name, ...]}
    corridor_positions = {(code_row, code_col): initial_char}  ← code coords
    """
    PP = player_positions or {}
    CP = corridor_positions or {}   # code-coordinate corridor tokens

    H, W_BOARD = 33, 64

    # ── Canvas helpers ────────────────────────────────────────────────────────
    grid = [['·'] * W_BOARD for _ in range(H)]
    ctag = [[None]           * W_BOARD for _ in range(H)]  # room name or 'cellar'

    def put(r, c, ch):
        if 0 <= r < H and 0 <= c < W_BOARD:
            grid[r][c] = ch

    def settag(r, c, t):
        if 0 <= r < H and 0 <= c < W_BOARD:
            ctag[r][c] = t

    def hline(r, c0, c1, ch='─'):
        for c in range(c0, min(c1 + 1, W_BOARD)):
            put(r, c, ch)

    def vline(r0, r1, c, ch='│'):
        for r in range(r0, min(r1 + 1, H)):
            put(r, c, ch)

    def fill(r0, r1, c0, c1, room_tag, ch='░'):
        for r in range(r0, min(r1 + 1, H)):
            for c in range(c0, min(c1 + 1, W_BOARD)):
                put(r, c, ch)
                settag(r, c, room_tag)

    def txt(r, c, text, tag=None):
        for i, ch in enumerate(text):
            put(r, c + i, ch)
            if tag is not None:
                settag(r, c + i, tag)

    # ── Draw every room ───────────────────────────────────────────────────────
    for room, (r0, r1, c0, c1) in _DISP_ROOMS.items():
        fill(r0, r1, c0, c1, room)          # shade interior + tag
        # Borders
        hline(r0, c0, c1); hline(r1, c0, c1)
        vline(r0, r1, c0); vline(r0, r1, c1)
        put(r0, c0, '┌'); put(r0, c1, '┐')
        put(r1, c0, '└'); put(r1, c1, '┘')
        # Re-tag border cells so they colour correctly
        for c in range(c0, c1 + 1):
            settag(r0, c, room); settag(r1, c, room)
        for r in range(r0, r1 + 1):
            settag(r, c0, room); settag(r, c1, room)
        # Centred room name
        mid_r  = (r0 + r1) // 2
        iw     = c1 - c0 - 1
        txt(mid_r, c0 + 1, room.center(iw), room)

    # ── Cellar (impassable centre) ────────────────────────────────────────────
    cr0, cr1, cc0, cc1 = _DISP_CELLAR
    fill(cr0, cr1, cc0, cc1, 'cellar', '▓')
    hline(cr0, cc0, cc1); hline(cr1, cc0, cc1)
    vline(cr0, cr1, cc0); vline(cr0, cr1, cc1)
    put(cr0, cc0, '┌'); put(cr0, cc1, '┐')
    put(cr1, cc0, '└'); put(cr1, cc1, '┘')
    for c in range(cc0, cc1 + 1):
        settag(cr0, c, 'cellar'); settag(cr1, c, 'cellar')
    for r in range(cr0, cr1 + 1):
        settag(r, cc0, 'cellar'); settag(r, cc1, 'cellar')
    # "?" label centred inside cellar
    q_label = '?'.center(cc1 - cc0 - 1)
    txt((cr0 + cr1) // 2, cc0 + 1, q_label, 'cellar')

    # ── Ballroom: two door gaps in top border (row 1) ─────────────────────────
    # Left door: cols 23-24  |  right door: cols 34-35
    for c in (23, 24, 34, 35):
        put(1, c, '·')
        settag(1, c, None)

    # ── Hall: two door gaps in bottom border (row 31) ─────────────────────────
    # Left door: cols 25-26  |  right door: cols 33-34
    for c in (25, 26, 33, 34):
        put(31, c, '·')
        settag(31, c, None)

    # ── Secret-passage arrows (inside corner rooms) ───────────────────────────
    # Kitchen ↔ Study  (magenta)
    put(2,  2,  '↘');  settag(2,  2,  'Kitchen')
    put(27, 60, '↖');  settag(27, 60, 'Study')
    # Conservatory ↔ Lounge  (magenta)
    put(5,  60, '↙');  settag(5,  60, 'Conservatory')
    put(24,  2, '↗');  settag(24,  2, 'Lounge')

    # ── Character starting-position markers ───────────────────────────────────
    # Shown as coloured initials on the corridor/edge cells.
    # Will be overwritten by actual player tokens if a player is there.
    _CHAR_COL = {v[2]: v[1] for v in _CHAR_DISP.values()}
    for (dr, dc), col, init in _CHAR_DISP.values():
        if ctag[dr][dc] is None:           # only draw if it's a corridor cell
            put(dr, dc, init)

    # ── Player tokens in rooms ────────────────────────────────────────────────
    for room, names in PP.items():
        if room not in _DISP_ROOMS:
            continue
        r0, r1, c0, c1 = _DISP_ROOMS[room]
        tok_row = (r0 + r1) // 2 + 1      # one row below the name label
        iw      = c1 - c0 - 1
        tokens  = ' '.join(n[0] for n in names)
        txt(tok_row, c0 + 1, tokens.center(iw), room)

    # ── Player tokens in corridors (code-coord → display-coord mapping) ───────
    # 180° rotation + scale: code(24,23)=top-left of image → display(1,1)
    for (code_r, code_c), ch in CP.items():
        dr = round((24 - code_r) / 24 * 30) + 1   # display rows 1-31
        dc = round((23 - code_c) / 23 * 62) + 1   # display cols 1-62
        if ctag[dr][dc] is None:                   # only place in corridor cells
            put(dr, dc, ch)

    # ── Render with ANSI colours ──────────────────────────────────────────────
    WH = "\033[97m"  # bright white for player/char tokens
    lines: list = []
    for r in range(H):
        row = ''
        for c in range(W_BOARD):
            ch = grid[r][c]
            t  = ctag[r][c]
            if t and t in _ROOM_COL:
                # Room cell — colour it; arrows and tokens get bold
                if ch in ('░', '─', '│', '┌', '┐', '└', '┘'):
                    row += _ROOM_COL[t] + ch + X
                else:
                    row += _ROOM_COL[t] + B + ch + X
            elif t == 'cellar':
                row += D + ch + X
            elif ch == '·':
                row += D + '·' + X
            elif ch.isalpha() or ch in ('↘', '↗', '↙', '↖'):
                # Char starting-position initial on corridor/edge
                init_col = _CHAR_COL.get(ch, WH)
                row += init_col + B + ch + X
            else:
                row += ch
        lines.append(row)

    return '\n'.join(lines)


# ── Clue Card Logic ───────────────────────────────────────────────────────────
CLUE_CARDS = [
    {
        "name": "Airtight Alibi!",
        "desc": "Name one suspect — anyone holding it must reveal it publicly.",
        "type": "reveal_suspect",
    },
    {
        "name": "Wink Wink!",
        "desc": "Name one room — anyone holding it must reveal it publicly.",
        "type": "reveal_room",
    },
    {
        "name": "Look What I Found!",
        "desc": "Name one weapon — anyone holding it must reveal it publicly.",
        "type": "reveal_weapon",
    },
    {
        "name": "You Don't Say!",
        "desc": "All players show one card to the player on their left.",
        "type": "all_show_left",
    },
    {
        "name": "Dun-Dun-Duuun!",
        "desc": "All players reveal one card from their hand, left face-up.",
        "type": "all_reveal",
    },
    {
        "name": "Under Pressure!",
        "desc": "Choose one player — they put one card face-up in front of them.",
        "type": "one_reveal",
    },
    {
        "name": "Screeeam!",
        "desc": "All players move to the room of their choice.",
        "type": "all_move",
    },
    {
        "name": "Creeeak!",
        "desc": "Secret passage! Place this card in a room — it now connects to all other passages.",
        "type": "secret_passage",
    },
    {
        "name": "Colonel Mustard is limping.",
        "desc": "Anyone holding Colonel Mustard must reveal it face-up.",
        "type": "reveal_specific",
        "card": "Col. Mustard",
    },
    {
        "name": "Prof. Plum's glasses are taped.",
        "desc": "Anyone holding Prof. Plum must reveal it face-up.",
        "type": "reveal_specific",
        "card": "Prof. Plum",
    },
    {
        "name": "Mrs. Peacock has a stain on her glove.",
        "desc": "Anyone holding Mrs. Peacock must reveal it face-up.",
        "type": "reveal_specific",
        "card": "Mrs. Peacock",
    },
    {
        "name": "Miss Scarlett has a scratch on her cheek.",
        "desc": "Anyone holding Miss Scarlett must reveal it face-up.",
        "type": "reveal_specific",
        "card": "Miss Scarlett",
    },
    {
        "name": "Mr. Green is sitting alone in silence.",
        "desc": "Anyone holding Mr. Green must reveal it face-up.",
        "type": "reveal_specific",
        "card": "Mr. Green",
    },
    {
        "name": "Dr. Orchid has a bandage on her hand.",
        "desc": "Anyone holding Dr. Orchid must reveal it face-up.",
        "type": "reveal_specific",
        "card": "Dr. Orchid",
    },
    {
        "name": "We must trigger a reaction.",
        "desc": "Anyone holding the Revolver must reveal it face-up.",
        "type": "reveal_specific",
        "card": "Revolver",
    },
]

def get_clue_card_advice(card_name, game):
    """
    Purely directive advice — tells the player exactly what to do, no explanations.
    """
    from clue_player import SUSPECTS, WEAPONS, ROOMS
    card = next((c for c in CLUE_CARDS if c["name"] == card_name), None)
    if not card:
        return "Log what happened manually."

    conf  = game._confidence()
    ctype = card["type"]

    def best_unknown(cards, sol_key):
        sol = game.solution.get(sol_key)
        if sol:
            return sol, 1.0
        candidates = [c for c in cards
                      if not any(game.grid[c][p] == "HAS" for p in game.players)
                      and c not in game.shown_to_table]
        if not candidates:
            return None, 0.0
        best = max(candidates, key=lambda c: conf.get(c, 0))
        return best, conf.get(best, 0)

    def best_card_to_show(exclude_player=None):
        from clue_player import ROOMS
        rooms_in_hand   = [c for c in game.hand if c in ROOMS]
        already_shown   = [c for c in game.hand if c in game.shown_to_table]
        if already_shown:
            return already_shown[0]
        if rooms_in_hand:
            return rooms_in_hand[0]
        return game.hand[0] if game.hand else None

    def most_unknown_opponent():
        opponents = [p for p in game.players
                     if p != game.my_name and p not in game.eliminated]
        if not opponents:
            return None
        return max(opponents,
                   key=lambda p: sum(1 for c in game.grid if game.grid[c][p] == "UNK"))

    if ctype == "reveal_suspect":
        best, pct = best_unknown(SUSPECTS, "suspect")
        if not best:
            return "All suspects are already accounted for — name any one."
        return clr(f"Name: {best}  ({pct*100:.0f}%)", B)

    elif ctype == "reveal_room":
        best, pct = best_unknown(ROOMS, "room")
        if not best:
            return "All rooms are already accounted for — name any one."
        return clr(f"Name: {best}  ({pct*100:.0f}%)", B)

    elif ctype == "reveal_weapon":
        best, pct = best_unknown(WEAPONS, "weapon")
        if not best:
            return "All weapons are already accounted for — name any one."
        return clr(f"Name: {best}  ({pct*100:.0f}%)", B)

    elif ctype == "reveal_specific":
        target  = card.get("card", "?")
        holders = [p for p in game.players if game.grid.get(target, {}).get(p) == "HAS"]
        if target in game.shown_to_table:
            return clr(f"{target} is already on the table — nothing to do.", D)
        if target in game.solution.values():
            return clr(f"Nobody holds {target} — it is in the envelope. Mark it confirmed.", G)
        if holders:
            return clr(f"{holders[0]} will reveal {target} — mark it confirmed.", G)
        return clr(f"Watch who shows. If nobody does — {target} is in the envelope.", B)

    elif ctype == "all_show_left":
        show = best_card_to_show()
        lines = []
        if show:
            lines.append(clr(f"Show: {show}", B))
        lines.append("Log every card you receive.")
        return "\n  ".join(lines)

    elif ctype == "all_reveal":
        show = best_card_to_show()
        lines = []
        if show:
            lines.append(clr(f"Reveal: {show}", B))
        lines.append("Log every card other players put down.")
        return "\n  ".join(lines)

    elif ctype == "one_reveal":
        target = most_unknown_opponent()
        if target:
            return clr(f"Pick: {target}", B) + "\n  Log what they reveal."
        return "Pick any opponent. Log what they reveal."

    elif ctype == "all_move":
        best, pct = best_unknown(ROOMS, "room")
        if not best:
            return "All rooms are solved — move anywhere and make an accusation."
        return clr(f"Move to: {best}  ({pct*100:.0f}%)", B)

    elif ctype == "secret_passage":
        current = game.current_room
        unknown_rooms = [r for r in ROOMS
                         if not any(game.grid[r][p] == "HAS" for p in game.players)
                         and r not in game.shown_to_table
                         and game.solution.get("room") != r
                         and r not in (SECRET_PASSAGES.keys())]
        if current and unknown_rooms:
            farthest = max(unknown_rooms,
                           key=lambda r: bfs_distance(current, r) or 0)
            return clr(f"Place passage in: {farthest}", B) + "\n  (farthest unknown room from you)"
        return clr("Place passage in the room hardest for you to reach.", B)

    return "Log what happened."
