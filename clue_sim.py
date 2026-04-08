#!/usr/bin/env python3
"""
Clue Simulator — 2–6 AI players using the full CluePlayer engine.

Movement rules:
  - Each player is assigned a Clue character with a board starting position.
  - Every turn the active player rolls 2d6.
  - They can only move to rooms reachable within that many steps (BFS).
  - Corner rooms have free secret passages regardless of roll.
  - If no useful room is reachable, the player advances through the corridor
    toward their desired room and skips their suggestion that turn.
  - Suggestions can only be made from inside a room.

Asking rules:
  - The active player targets ONE specific person per turn.
  - That person shows one card or passes. Nobody else is involved directly.
  - Third players learn only that an exchange happened (notation group).

Controls (interactive mode):
  Enter       — next turn
  1–6         — view that player's full deduction grid
  i1–i6       — view that player's inference board (reasoning chain)
  s1–s6       — view that player's scoresheet (compact notepad view)
  m / r       — show / re-show map
  a           — auto-run (no more pauses until someone wins)
  stats       — running win/turn stats so far
  q           — quit
"""

import io
import math
import random
import re
import sys
import time

_ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')

def _strip_ansi(s: str) -> str:
    return _ANSI_RE.sub('', s)

class _TeeStream:
    """Writes to both real stdout and a plain-text StringIO buffer."""
    def __init__(self, real, buf: io.StringIO):
        self._real = real
        self._buf  = buf
    def write(self, s: str):
        self._real.write(s)
        self._buf.write(_strip_ansi(s))
    def flush(self):
        self._real.flush()
    def isatty(self):
        return getattr(self._real, 'isatty', lambda: False)()
from clue_player import (
    CluePlayer, SUSPECTS, WEAPONS, ROOMS, ALL_CARDS,
    HAS, HASNT, UNK, clr, clear, pct_bar, G, R, C, B, D, X,
)
from clue_player_v2 import CluePlayerV2
from cluedo_map import (
    show_map_highlighted,
    get_room_display_tile,
    get_room_all_tiles,
    bfs_reachable,
    ROOMS as MAP_ROOMS,
    STARTING_POSITIONS as MAP_STARTING_POSITIONS,
    is_void, get_room_at,
)

ALL_NAMES = ["Alice", "Bob", "Carol", "Dave", "Eve", "Frank"]
NAMES: list = []   # set at runtime


# ─────────────────────────────────────────────────────────────────────────────
# MOVER  — physical position tracking per player
# ─────────────────────────────────────────────────────────────────────────────
class Mover:
    """Tracks a player's character token on the physical board (cluedo_map coords)."""

    def __init__(self, name: str, character: str):
        self.name      = name
        self.character = character
        map_name       = _CHAR_NAME_TO_MAP.get(character)
        self.pos: tuple = MAP_STARTING_POSITIONS.get(map_name, (0, 0))
        self.room: str | None = None   # None = in corridor

    # ── Movement ──────────────────────────────────────────────────────────────

    def get_reachable(self, roll: int) -> list:
        """Return [(room_name, dist)] reachable within this roll."""
        _, reachable = bfs_reachable(
            start_tile=self.pos if not self.room else None,
            start_room=self.room,
            steps=roll,
        )
        return reachable

    def move_to(self, room: str):
        """Physically enter a room."""
        self.room = room
        self.pos  = get_room_display_tile(room) or self.pos

    def advance(self, target_room: str, steps: int):
        """Move through corridor toward the nearest door of target_room."""
        from collections import deque
        self.room = None
        if not self.pos or target_room not in MAP_ROOMS:
            return
        doors = [d.tile for d in MAP_ROOMS[target_room].doors]
        if not doors:
            return
        # BFS shortest path to nearest door, then walk `steps` tiles along it
        visited: dict = {self.pos: None}
        queue: deque = deque([self.pos])
        found = None
        while queue and found is None:
            tile = queue.popleft()
            if tile in doors:
                found = tile
                break
            col, row = tile
            for dc, dr in [(0,1),(0,-1),(1,0),(-1,0)]:
                nb = (col+dc, row+dr)
                if not is_void(nb) and get_room_at(nb) is None and nb not in visited:
                    visited[nb] = tile
                    queue.append(nb)
        if not found:
            return
        path: list = []
        cur = found
        while cur != self.pos:
            path.append(cur)
            cur = visited[cur]
        path.reverse()
        if path:
            self.pos = path[min(steps, len(path)) - 1]

    # ── Display ───────────────────────────────────────────────────────────────

    def location_str(self) -> str:
        return self.room if self.room else f"corridor {self.pos}"

    def short_loc(self) -> str:
        return self.room or str(self.pos)


# ─────────────────────────────────────────────────────────────────────────────
# DEAL
# ─────────────────────────────────────────────────────────────────────────────
def deal(n_players: int):
    envelope = {
        "suspect": random.choice(SUSPECTS),
        "weapon":  random.choice(WEAPONS),
        "room":    random.choice(ROOMS),
    }
    remaining = [c for c in ALL_CARDS if c not in envelope.values()]
    random.shuffle(remaining)
    hands: list = [[] for _ in range(n_players)]
    for i, card in enumerate(remaining):
        hands[i % n_players].append(card)
    return envelope, hands


# ─────────────────────────────────────────────────────────────────────────────
# BUILD PLAYER — model-aware
# ─────────────────────────────────────────────────────────────────────────────
def build_player(name: str, hand: list, hand_sizes: dict,
                 model_version: str = "1.0") -> CluePlayer:
    p = CluePlayerV2() if model_version == "2.0" else CluePlayer()
    p.my_name    = name
    p.players    = NAMES[:]
    p.hand       = hand[:]
    p.hand_sizes = hand_sizes.copy()

    for card in ALL_CARDS:
        p.grid[card]  = {n: UNK for n in NAMES}
        p.notes[card] = {n: []   for n in NAMES}
    for n in NAMES:
        p.player_rooms[n] = None

    for card in hand:
        p.grid[card][name] = HAS
        p.trail.add(card, name, HAS, "In hand at deal")
        for other in NAMES:
            if other != name:
                p.grid[card][other] = HASNT
                p.trail.add(card, other, HASNT, f"{name} holds {card}")

    p._infer()
    return p


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def roll_dice() -> tuple:
    """Roll 2d6, return (die1, die2, total)."""
    d1 = random.randint(1, 6)
    d2 = random.randint(1, 6)
    return d1, d2, d1 + d2


def best_guess(player: CluePlayer):
    conf = player._confidence()
    sol  = player.solution
    s, ps = player._best_in("suspect", SUSPECTS, conf)
    w, pw = player._best_in("weapon",  WEAPONS,  conf)
    r, pr = player._best_in("room",    ROOMS,    conf)
    ov = (ps if not sol["suspect"] else 1.0) * \
         (pw if not sol["weapon"]  else 1.0) * \
         (pr if not sol["room"]    else 1.0)
    return sol["suspect"] or s, sol["weapon"] or w, sol["room"] or r, ov


def new_entries(player: CluePlayer, before: int):
    return player.trail.all_entries()[before:]


def _bfs_corridor_distance(start_tile: tuple, target_room: str) -> int:
    """
    Return minimum corridor steps from start_tile to nearest door of target_room.
    Returns 0 if already at a door, 9999 if unreachable.
    """
    if target_room not in MAP_ROOMS:
        return 9999
    doors = {d.tile for d in MAP_ROOMS[target_room].doors}
    if start_tile in doors:
        return 0
    from collections import deque
    visited = {start_tile}
    queue: deque = deque([(start_tile, 0)])
    while queue:
        tile, dist = queue.popleft()
        if tile in doors:
            return dist
        col, row = tile
        for dc, dr in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
            nb = (col + dc, row + dr)
            if not is_void(nb) and get_room_at(nb) is None and nb not in visited:
                visited.add(nb)
                queue.append((nb, dist + 1))
    return 9999


# ─────────────────────────────────────────────────────────────────────────────
# MOVEMENT DECISION
# ─────────────────────────────────────────────────────────────────────────────
def pick_move(player: CluePlayer, mover: Mover, roll: int, conf=None) -> tuple:
    """
    Decide where to move given the dice roll.
    Returns (target_room | None, entered_new_room: bool, reachable_list,
             corridor_target_room | None, corridor_new_pos | None, est_turns | None).
    Updates mover.room / mover.pos and player.current_room.
    conf may be pre-computed and passed in to avoid a redundant _confidence() call.
    """
    if conf is None:
        conf = player._confidence()
    sol       = player.solution
    reachable = mover.get_reachable(roll)
    r_set     = {r for r, _ in reachable}

    # Rooms still worth investigating
    unknown = [r for r in ROOMS
               if not any(player.grid[r][p] == HAS for p in player.players)
               and r not in player.shown_to_table]

    # Priority 1: solution room is known and reachable → go accuse
    if sol.get("room") and sol["room"] in r_set:
        room = sol["room"]
        mover.move_to(room)
        player.current_room = room
        return room, True, reachable, None, None, None

    # Priority 2: best unknown room that's reachable — also consider staying in current room
    unk_reachable = [(r, d) for r, d in reachable if r in unknown]
    if mover.room and mover.room in unknown and not any(r == mover.room for r, _ in unk_reachable):
        unk_reachable.append((mover.room, 0))   # staying counts as reachable at distance 0
    if unk_reachable:
        best = max(unk_reachable, key=lambda x: conf.get(x[0], 0))[0]
        if best == mover.room:
            player.current_room = mover.room
            return mover.room, False, reachable, None, None, None
        mover.move_to(best)
        player.current_room = best
        return best, True, reachable, None, None, None

    # Priority 3: any reachable room (might still learn about suspects/weapons)
    if reachable:
        closest = reachable[0][0]
        mover.move_to(closest)
        player.current_room = closest
        return closest, True, reachable, None, None, None

    # No room reachable this roll
    if mover.room:
        # Stay in current room — can still suggest here
        player.current_room = mover.room
        return mover.room, False, reachable, None, None, None

    # In corridor, advance toward best target
    target = (max(unknown, key=lambda r: conf.get(r, 0))
              if unknown else random.choice(ROOMS))
    mover.advance(target, roll)
    player.current_room = None
    new_pos = mover.pos
    rem_dist = _bfs_corridor_distance(new_pos, target)
    est_turns = math.ceil(rem_dist / 7) if rem_dist < 9999 else 0
    return None, False, reachable, target, new_pos, est_turns


# ─────────────────────────────────────────────────────────────────────────────
# DEDUCTION GRID VIEW
# ─────────────────────────────────────────────────────────────────────────────
def show_player_grid(player: CluePlayer, name: str):
    clear()
    print(clr(f"─── {name.upper()}'S DEDUCTION GRID ────────────────────────────────────", C, B))
    print()

    conf = player._confidence()
    sol  = player.solution
    pw   = 8
    header = f"  {'':22}"
    for n in NAMES:
        label = n[:pw-1]
        header += clr(f"{label:<{pw}}", G, B) if n == name else f"{label:<{pw}}"
    print(clr(header, B))
    print(clr("  " + "─" * (22 + pw * len(NAMES) + 14), D))

    for cat, cards in [("SUSPECTS", SUSPECTS), ("WEAPONS", WEAPONS), ("ROOMS", ROOMS)]:
        print(clr(f"  {cat}", C, D))
        for card in cards:
            is_sol   = card in sol.values()
            is_shown = card in player.shown_to_table
            row = f"  {card:<22}"
            for n in NAMES:
                status = player.grid[card][n]
                cell = (clr(" ✓  ", G) if status == HAS
                        else clr(" ✗  ", D) if status == HASNT
                        else clr(" ~  ", B) if player.notes[card][n]
                        else " ?  ")
                row += f"{cell:<{pw}}"
            p_val = conf.get(card, 0.0)
            if is_sol:
                row += clr("  ◄ SOLUTION", R, B)
            elif is_shown:
                row += clr("  ◄ TABLE", C, D)
            elif p_val > 0.01:
                row += f"  {pct_bar(p_val, 6)} {clr(f'{p_val*100:.0f}%', B)}"
            print(row)
        print()

    gs, gw, gr, ov = best_guess(player)
    print(clr(f"  Best guess: {gs} | {gw} | {gr}  ({ov*100:.0f}%)", B))
    print()
    input(clr("  Enter=back  > ", D)).strip().lower()


# ─────────────────────────────────────────────────────────────────────────────
# INFERENCE BOARD
# ─────────────────────────────────────────────────────────────────────────────
def show_inference_board(player: CluePlayer, name: str):
    clear()
    print(clr(f"─── {name.upper()}'S INFERENCE BOARD ───────────────────────────────────", C, B))
    print(clr("  How each envelope slot was narrowed down, step by step.", D))
    print()

    conf        = player._confidence()
    sol         = player.solution
    all_entries = player.trail.all_entries()

    for cat_label, cat_key, cards in [
        ("SUSPECT", "suspect", SUSPECTS),
        ("WEAPON",  "weapon",  WEAPONS),
        ("ROOM",    "room",    ROOMS),
    ]:
        solved = sol[cat_key]
        print(clr(f"  ── {cat_label} ──────────────────────────────────────────────────", C, B))
        print()

        if solved:
            print(clr(f"  SOLVED: {solved}", G, B))
            confirm = next((e for e in reversed(all_entries)
                            if e["card"] == solved and e["result"] == HAS
                            and e["player"] == "ENVELOPE"), None)
            if confirm:
                print(clr(f"  Confirmed at turn {confirm['turn']}: {confirm['reason']}", D))
            print()
        else:
            print(clr(f"  Still deducing...", D))

        for card in cards:
            status_map = {n: player.grid[card][n] for n in NAMES}
            all_hasnt  = all(v == HASNT for v in status_map.values())
            any_has    = any(v == HAS   for v in status_map.values())
            p_val      = conf.get(card, 0.0)

            if card == solved:
                label = clr(f"  ★ {card}", G, B)
            elif all_hasnt:
                label = clr(f"  ✓ {card}", G)
            elif any_has:
                holder = next(n for n in NAMES if status_map[n] == HAS)
                label = clr(f"  ✗ {card} ({holder})", D)
            else:
                label = f"    {card}"

            cells = ""
            for n in NAMES:
                v = status_map[n]
                if v == HAS:
                    cells += clr(f" {n[0]}✓", G)
                elif v == HASNT:
                    cells += clr(f" {n[0]}✗", D)
                else:
                    cells += clr(f" {n[0]}?", B)

            pct_str = clr(f" {p_val*100:.0f}%", G if p_val >= 0.8 else B) if p_val > 0.01 else ""
            print(f"  {label:<28}{cells}{pct_str}")

            for e in [e for e in all_entries if e["card"] == card]:
                sym = clr("  ✓", G) if e["result"] == HAS else clr("  ✗", D)
                print(clr(f"      T{e['turn']} {sym} {e['player']:10} ← {e['reason']}", D))

        print()

    uncertain = [(k, [(c, conf[c]) for c in cards
                      if c not in player.shown_to_table
                      and not any(player.grid[c][p] == HAS for p in NAMES)
                      and sol[k] is None])
                 for k, cards in [("suspect", SUSPECTS), ("weapon", WEAPONS), ("room", ROOMS)]]

    print(clr("  ── REMAINING UNCERTAINTY ─────────────────────────────────", C))
    print()
    any_uncertain = False
    for cat_key, candidates in uncertain:
        if candidates:
            any_uncertain = True
            print(clr(f"  {cat_key.upper()}:", B))
            for card, p in sorted(candidates, key=lambda x: x[1], reverse=True):
                print(f"    {card:<22} {pct_bar(p, 8)} {p*100:.0f}%")
            print()
    if not any_uncertain:
        print(clr("  All slots solved!", G, B))
        print()

    input(clr("  Press Enter to go back...", D))


# ─────────────────────────────────────────────────────────────────────────────
# SCORESHEET
# ─────────────────────────────────────────────────────────────────────────────
def show_scoresheet(player: CluePlayer, name: str):
    clear()
    print(clr(f"─── {name.upper()}'S SCORESHEET ──────────────────────────────────────────", C, B))
    print(clr("  ✓ mine   ✗ held by other   ~ partial info   ? unknown   ★ envelope", D))
    print()

    sol  = player.solution
    conf = player._confidence()

    for cat_label, cat_key, cards in [
        ("SUSPECTS", "suspect", SUSPECTS),
        ("WEAPONS",  "weapon",  WEAPONS),
        ("ROOMS",    "room",    ROOMS),
    ]:
        print(clr(f"  {cat_label}", C, D))

        for card in cards:
            in_mine     = card in player.hand
            is_sol      = card == sol.get(cat_key)
            is_shown    = card in player.shown_to_table
            holder_name = next((n for n in NAMES if player.grid[card][n] == HAS), None)
            any_partial = any(bool(player.notes[card][n]) for n in NAMES)

            if is_sol:
                mark   = clr("★", G, B)
                detail = clr("ENVELOPE SOLUTION", G, B)
            elif in_mine:
                mark   = clr("✓", G, B)
                detail = clr("in my hand", G)
            elif holder_name:
                mark   = clr("✗", D)
                detail = clr(f"held by {holder_name}", D)
            elif is_shown:
                mark   = clr("✗", D)
                detail = clr("shown to table", D)
            elif any_partial:
                mark   = clr("~", B)
                partial_players = [n for n in NAMES if player.notes[card][n]]
                detail = clr(f"partial: {', '.join(partial_players)}", B)
            else:
                p_val  = conf.get(card, 0.0)
                mark   = clr("?", C)
                detail = f"{pct_bar(p_val, 6)} {p_val*100:.0f}%" if p_val > 0.01 else ""

            print(f"  {mark} {card:<22}  {detail}")

        print()

    gs, gw, gr, ov = best_guess(player)
    print(clr(f"  Best guess: {gs} | {gw} | {gr}  ({ov*100:.0f}%)", B))
    print()
    print(clr("  HAND:", B))
    for card in player.hand:
        print(clr(f"    {card}", G))
    print()
    input(clr("  Enter=back  > ", D)).strip().lower()


# ─────────────────────────────────────────────────────────────────────────────
# MAP VIEW
# ─────────────────────────────────────────────────────────────────────────────

# Maps old clue_board character names to cluedo_map suspect names
_CHAR_NAME_TO_MAP: dict = {
    "Miss Scarlett": "Miss Scarlett",
    "Col. Mustard":  "Colonel Mustard",
    "Mrs. White":    "Mrs. White",
    "Mr. Green":     "Reverend Green",
    "Mrs. Peacock":  "Mrs. Peacock",
    "Prof. Plum":    "Professor Plum",
}

# Set by run() each turn so show_map() knows which player is active
active_player_name: str = ""
active_target_room: str = ""


def _mover_display_tile(mover):
    """Return the cluedo_map (col, row) tile for a mover's current position."""
    if mover.room:
        return get_room_display_tile(mover.room)
    return mover.pos  # pos is now in cluedo_map (col, row) coordinates


def show_map():
    """
    Display the board using cluedo_map.
    4F — all players shown simultaneously.
    Active player: blue highlight. Active player's target room: green highlight.
    """
    blue_tiles:    set = set()
    green_tiles:   set = set()
    char_positions: dict = {}

    # All players
    for name, mover in movers_ref.items():
        tile     = _mover_display_tile(mover)
        map_name = _CHAR_NAME_TO_MAP.get(mover.character)
        if map_name and tile:
            char_positions[map_name] = tile

    # Active player blue highlight
    active_mover = movers_ref.get(active_player_name)
    if active_mover:
        if active_mover.room:
            blue_tiles = get_room_all_tiles(active_mover.room)
        else:
            t = _mover_display_tile(active_mover)
            if t:
                blue_tiles = {t}

    # Target room green highlight
    if active_target_room:
        green_tiles = get_room_all_tiles(active_target_room)

    show_map_highlighted(char_positions, blue_tiles, green_tiles)

    if active_player_name:
        loc = (active_mover.room or "corridor") if active_mover else "?"
        model_tag = ""
        # Show model version in map header if available
        for i, n in enumerate(NAMES):
            if n == active_player_name and i < len(_player_models):
                mv = _player_models[i]
                model_tag = clr(f" [{mv}]", D)
                break
        print(clr(f"  Active: {active_player_name}{model_tag}  —  {loc}", B))
    if active_target_room:
        print(clr(f"  → Target: {active_target_room}", G, B))

    # Show all players location summary
    print()
    for name, mover in movers_ref.items():
        marker = clr("  ▶ ", G, B) if name == active_player_name else "    "
        print(clr(f"{marker}{name:<10} {mover.location_str()}", D))
    print()
    input(clr("  Enter=back  > ", D))


# ─────────────────────────────────────────────────────────────────────────────
# VIEW DISPATCHER
# ─────────────────────────────────────────────────────────────────────────────
def handle_view(raw: str, players: list) -> bool:
    n = len(players)
    if raw in ("m", "r"):
        show_map()
        return True
    if len(raw) == 1 and raw.isdigit() and 1 <= int(raw) <= n:
        show_player_grid(players[int(raw)-1], NAMES[int(raw)-1])
        return True
    if len(raw) == 2 and raw[0] == "i" and raw[1].isdigit() and 1 <= int(raw[1]) <= n:
        show_inference_board(players[int(raw[1])-1], NAMES[int(raw[1])-1])
        return True
    if len(raw) == 2 and raw[0] == "s" and raw[1].isdigit() and 1 <= int(raw[1]) <= n:
        show_scoresheet(players[int(raw[1])-1], NAMES[int(raw[1])-1])
        return True
    return False


# ─────────────────────────────────────────────────────────────────────────────
# STANDINGS
# ─────────────────────────────────────────────────────────────────────────────
def _print_standings(players: list, envelope: dict):
    """Print current standings table."""
    print(clr("  ── CURRENT STANDINGS ──────────────────────────────────", C))
    print(clr(f"  {'Player':<12} {'Model':<8} {'Character':<16} {'Location':<18} {'Guess':<50} Conf", D))
    print(clr("  " + "─" * 120, D))
    for k, p in enumerate(players):
        gs, gw, gr, ov = best_guess(p)
        bar  = pct_bar(ov, 6)
        flag = clr("  ← READY", G, B) if ov >= 0.95 else ""
        cs   = clr("✓", G) if gs == envelope["suspect"] else clr("✗", R)
        cw   = clr("✓", G) if gw == envelope["weapon"]  else clr("✗", R)
        cr   = clr("✓", G) if gr == envelope["room"]    else clr("✗", R)
        char = movers_ref.get(NAMES[k])
        loc  = char.short_loc() if char else "?"
        mv   = _player_models[k] if k < len(_player_models) else "?"
        print(f"  {clr(NAMES[k], B):<14} "
              f"{mv:<10} "
              f"{(char.character if char else '?'):<18} "
              f"{loc:<20} "
              f"{cs}{(gs or '?'):<18} "
              f"{cw}{(gw or '?'):<14} "
              f"{cr}{(gr or '?'):<14} "
              f"{bar} {ov*100:.0f}%{flag}")
    print()
    print(clr(f"  (Actual: {envelope['suspect']} / {envelope['weapon']} / {envelope['room']})", D))
    print()


# ─────────────────────────────────────────────────────────────────────────────
# MODULE-LEVEL STATE (set in run())
# ─────────────────────────────────────────────────────────────────────────────
movers_ref:     dict = {}
_player_models: list = []   # parallel list to NAMES, holds model version string


# ─────────────────────────────────────────────────────────────────────────────
# BATCH STATS TABLE
# ─────────────────────────────────────────────────────────────────────────────
def _print_batch_stats(n_players: int, models: dict, n_games: int,
                       results: list):
    """
    4C — Print end-of-batch stats table.
    results: list of (winner_name | None, turn_count, correct: bool)
    Turn order is randomised each game, so Win% reflects strategy not seat position.
    """
    wins        = {n: 0 for n in NAMES}
    wrong_acc   = {n: 0 for n in NAMES}   # won but accused incorrectly
    win_turns: dict = {n: [] for n in NAMES}
    correct_count = 0
    no_winner = 0
    total_turns = 0

    for winner, turns, correct in results:
        total_turns += turns
        if correct:
            correct_count += 1
        if winner:
            wins[winner] += 1
            win_turns[winner].append(turns)
            if not correct:
                wrong_acc[winner] += 1
        else:
            no_winner += 1

    wrong_total = sum(wrong_acc.values())
    w = 72
    print()
    print(clr("═" * w, C, B))
    label = f"  SIMULATION RESULTS — {n_games} game{'s' if n_games > 1 else ''}  (turn order shuffled per game)"
    print(clr(label, C, B))
    print(clr("═" * w, C, B))
    header = (f"  {'Player':<10} {'Model':<8} {'Wins':<7} {'Win%':<7}"
              f" {'Wrong acc':>10} {'Avg turns':>12}")
    print(clr(header, B))
    print(clr("  " + "─" * (w - 2), D))
    for name in NAMES:
        mv    = models.get(name, "?")
        w_n   = wins[name]
        pct   = f"{w_n/n_games*100:.0f}%"
        wa    = wrong_acc[name]
        wa_str = clr(f"{wa}", R) if wa else "0"
        avg   = f"{sum(win_turns[name])/len(win_turns[name]):.1f} turns" if win_turns[name] else "—"
        print(f"  {name:<10} {mv:<8} {w_n:<7} {pct:<7} {wa_str:>10} {avg:>12}")
    print(clr("  " + "─" * (w - 2), D))
    nw_pct = f"{no_winner/n_games*100:.0f}%"
    print(f"  {'No winner':<10} {'':8} {no_winner:<7} {nw_pct:<7} {'':>10} {'(capped 80 rounds)':>12}")
    print()
    corr_pct   = f"{correct_count/n_games*100:.0f}%" if n_games else "—"
    mean_turns = f"{total_turns/n_games:.1f}" if n_games else "—"
    print(clr(f"  Total correct accusations: {corr_pct}", G if correct_count == n_games else B))
    if wrong_total:
        print(clr(f"  Wrong accusations: {wrong_total}  ({wrong_total/n_games*100:.1f}% of games)", R))
    print(clr(f"  Mean game length: {mean_turns} turns", D))
    print(clr("═" * w, C, B))
    print()


# ─────────────────────────────────────────────────────────────────────────────
# RUNNING STATS (mid-simulation)
# ─────────────────────────────────────────────────────────────────────────────
def _print_running_stats(results: list):
    n = len(results)
    if not n:
        print(clr("  No games completed yet.", D))
        return
    wins = {}
    for winner, turns, correct in results:
        if winner:
            wins[winner] = wins.get(winner, 0) + 1
    total_turns = sum(t for _, t, _ in results)
    correct = sum(1 for _, _, c in results if c)
    print(clr(f"  ── Running stats ({n} games so far) ──────────────────────────", C))
    for name in NAMES:
        w = wins.get(name, 0)
        print(f"    {name:<12} {w} wins  ({w/n*100:.0f}%)")
    print(clr(f"  Mean turns: {total_turns/n:.1f}   Correct: {correct/n*100:.0f}%", D))
    print()


# ─────────────────────────────────────────────────────────────────────────────
# INNER GAME LOOP
# ─────────────────────────────────────────────────────────────────────────────
def _run_one_game(n_players: int, models: dict,
                  interactive: bool,
                  envelope_override=None,
                  running_results: list | None = None) -> tuple:
    """
    Run one complete game.
    Returns (winner_name | None, turn_count, correct: bool).
    interactive=True: displays turns + map + pauses; =False: silent.

    Turn order is shuffled each game to eliminate positional bias.
    The original NAMES order is always restored on exit.
    """
    global NAMES, movers_ref, active_player_name, active_target_room, _player_models

    # Shuffle turn order each game — removes positional-win bias.
    # Wrapped in try/finally so the original order is always restored.
    orig_names = NAMES[:]
    shuffled   = NAMES[:]
    random.shuffle(shuffled)
    NAMES = shuffled

    try:
        return _run_one_game_inner(
            n_players, models, interactive,
            envelope_override, running_results,
        )
    finally:
        NAMES = orig_names


def _dump_game_log(buf: io.StringIO | None) -> None:
    """Print the full plain-text game log as a pasteable blob."""
    sep = "─" * 70
    print(f"\n{sep}")
    print("GAME LOG DUMP — copy everything below this line")
    print(sep)
    print(buf.getvalue() if buf else "(no log captured)")
    print(sep + "\n")


def _run_one_game_inner(n_players: int, models: dict,
                        interactive: bool,
                        envelope_override=None,
                        running_results: list | None = None) -> tuple:
    """Inner game loop — called by _run_one_game after turn-order shuffle."""
    global movers_ref, active_player_name, active_target_room, _player_models

    _log_buf     = io.StringIO()
    _orig_stdout = sys.stdout
    if interactive:
        sys.stdout = _TeeStream(_orig_stdout, _log_buf)

    try:
      return _run_one_game_body(
          n_players, models, interactive, envelope_override,
          running_results, _log_buf,
      )
    finally:
        sys.stdout = _orig_stdout


def _run_one_game_body(n_players: int, models: dict,
                       interactive: bool,
                       envelope_override=None,
                       running_results: list | None = None,
                       _log_buf: io.StringIO | None = None) -> tuple:
    """Actual game body — called by _run_one_game_inner after tee setup."""
    global movers_ref, active_player_name, active_target_room, _player_models

    characters = random.sample(SUSPECTS, n_players)
    char_map   = {NAMES[i]: characters[i] for i in range(n_players)}

    envelope = envelope_override or {
        "suspect": random.choice(SUSPECTS),
        "weapon":  random.choice(WEAPONS),
        "room":    random.choice(ROOMS),
    }

    hands     = []
    remaining = [c for c in ALL_CARDS if c not in envelope.values()]
    random.shuffle(remaining)
    for i in range(n_players):
        hands.append([])
    for i, card in enumerate(remaining):
        hands[i % n_players].append(card)

    hand_sizes = {NAMES[i]: len(hands[i]) for i in range(n_players)}
    players    = [build_player(NAMES[i], hands[i], hand_sizes,
                               models.get(NAMES[i], "1.0"))
                  for i in range(n_players)]
    movers     = {NAMES[i]: Mover(NAMES[i], char_map[NAMES[i]])
                  for i in range(n_players)}
    movers_ref    = movers
    _player_models = [models.get(n, "1.0") for n in NAMES]

    if interactive:
        print(clr("  ── THE DEAL ──────────────────────────────────────────", C, B))
        print()
        print(clr(f"  ENVELOPE (secret):  {envelope['suspect']}  /  {envelope['weapon']}  /  {envelope['room']}", R, B))
        print()
        for i in range(n_players):
            char     = char_map[NAMES[i]]
            map_name = _CHAR_NAME_TO_MAP.get(char)
            starts   = MAP_STARTING_POSITIONS.get(map_name, "?")
            mv       = models.get(NAMES[i], "1.0")
            print(f"  {clr(NAMES[i], B)} [{mv}] plays {clr(char, C)} "
                  f"starts at {starts}  "
                  f"({len(hands[i])} cards): {', '.join(hands[i])}")
        print()
        print(clr("  Movement: players roll 2d6, enter reachable rooms only.", D))
        print(clr("  Secret passages (Study↔Kitchen, Lounge↔Conservatory) are always free.", D))
        print()
        hint_str = (f"  Enter=next  1–{n_players}=grid  i{{n}}=inference  "
                    f"s{{n}}=scoresheet  m/r=map  a=auto  stats  q=quit")
        print(clr(hint_str, D))
        print()
        input(clr("  Press Enter to begin...", D))

    autorun  = False
    turn_num = 0
    winner   = None
    correct  = False

    while turn_num < 80 and not winner:
        for pi in range(n_players):
            player = players[pi]
            name   = NAMES[pi]
            mover  = movers[name]

            # ── Accusation check ─────────────────────────────────────────────
            gs, gw, gr, ov = best_guess(player)
            _conf_acc = player._confidence()
            _ready = all(
                player.solution[cat] is not None or
                _conf_acc.get(best, 0.0) >= 1.0
                for cat, best in [("suspect", gs), ("weapon", gw), ("room", gr)]
                if best is not None
            ) and gs and gw and gr
            if _ready:
                correct = (gs == envelope["suspect"] and
                           gw == envelope["weapon"]  and
                           gr == envelope["room"])
                winner  = name

                if interactive:
                    clear()
                    print(clr(f"═══ {name.upper()} IS READY TO ACCUSE ══════════════════════════════", G, B))
                    print()
                    print(f"  {clr(name, B)} ({clr(mover.character, C)}) accuses:")
                    print(f"    {clr(gs, B)} / {clr(gw, B)} / {clr(gr, B)}")
                    print()
                    if correct:
                        print(clr(f"  ✓  CORRECT!  {name} wins!", G, B))
                    else:
                        print(clr(f"  ✗  WRONG!  Actual: {envelope['suspect']} / {envelope['weapon']} / {envelope['room']}", R, B))
                    print()
                    print(clr(f"  Game over after {turn_num+1} round(s).", D))
                    print()
                    raw = input(clr("  View boards? (1–n / i1–in / s1–sn / m=map  dump=log  or Enter to skip) > ", D)).strip().lower()
                    while True:
                        if raw == "dump":
                            _dump_game_log(_log_buf)
                        elif not handle_view(raw, players):
                            if not (raw and (raw in ("m","r") or raw.isdigit() or (len(raw)>1 and raw[0] in ("i","s")))):
                                break
                        raw = input(clr("  View another? (1–n / i1–in / s1–sn / m=map  dump=log  or Enter to exit) > ", D)).strip().lower()
                break

            if winner:
                break

            # ── Roll dice ────────────────────────────────────────────────────
            d1, d2, roll = roll_dice()

            # ── Decide movement ──────────────────────────────────────────────
            was_at = mover.location_str()
            conf   = player._confidence()
            target_room, entered_new, reachable, corr_target, corr_pos, est_turns = \
                pick_move(player, mover, roll, conf=conf)

            active_player_name = name
            active_target_room = target_room or corr_target or ""

            if interactive and not autorun:
                # 4D — mandatory map before turn summary
                clear()
                print(clr(f"═══ ROUND {turn_num+1}  —  {name.upper()} ({mover.character}) [{models.get(name,'1.0')}] ══════════════════════", C, B))
                print()
                show_map()

            if interactive:
                if not autorun:
                    pass  # map already shown above
                else:
                    clear()
                    print(clr(f"═══ ROUND {turn_num+1}  —  {name.upper()} ({mover.character}) [{models.get(name,'1.0')}] ══════════════════════", C, B))
                    print()

                print(clr(f"  Was at: {was_at}", D))
                print(clr(f"  Rolls:  {d1} + {d2} = {roll}", B))

                if reachable:
                    r_list = "  ".join(f"{r}({d})" for r, d in reachable[:5])
                    extra  = f"  +{len(reachable)-5} more" if len(reachable) > 5 else ""
                    print(clr(f"  Reachable: {r_list}{extra}", D))
                else:
                    print(clr(f"  No rooms reachable with roll of {roll}", R))

                if target_room and entered_new:
                    print(clr(f"  → Moves to: {target_room}", G, B))
                elif target_room and not entered_new:
                    print(clr(f"  → Stays in: {target_room}", C) +
                          clr("  (can't reach elsewhere this roll)", D))
                else:
                    # 4E — corridor move with specific tile
                    col, row = corr_pos if corr_pos else (0, 0)
                    est_str  = f"est. {est_turns} more turn(s)" if est_turns else "close"
                    print(clr(f"  → Moves to corridor tile (col={col}, row={row})"
                              f" — heading toward {corr_target}  ({est_str})", D))
                    print(clr("  No suggestion this turn (not in a room).", R))

            # Skip suggestion if no room reached
            if not target_room and not (mover.room and not entered_new):
                player.trail.next_turn()
                if interactive:
                    print()
                    _print_standings(players, envelope)
                    if not autorun:
                        hint = (f"  Enter=next  1–{n_players}=grid  i{{n}}=inference  "
                                f"s{{n}}=scoresheet  m/r=map  a=auto  stats  q=quit  > ")
                        while True:
                            raw = input(clr(hint, D)).strip().lower()
                            if handle_view(raw, players):
                                continue
                            if raw == "a":
                                autorun = True
                            elif raw == "stats":
                                if running_results is not None:
                                    _print_running_stats(running_results)
                                continue
                            elif raw == "q":
                                print(clr("\nSimulation ended.\n", D))
                                return None, turn_num + 1, False
                            break
                    else:
                        time.sleep(0.15)
                continue

            # ── Build suggestion ─────────────────────────────────────────────
            suspect, ps = player._best_in("suspect", SUSPECTS, conf)
            weapon,  pw = player._best_in("weapon",  WEAPONS,  conf)
            room         = target_room
            pr           = conf.get(room, 0.5)

            if not suspect or not weapon:
                player.trail.next_turn()
                continue

            ask_target = player._best_target(suspect, weapon, room)
            if not ask_target:
                player.trail.next_turn()
                continue
            ti   = NAMES.index(ask_target)
            resp = players[ti]

            if interactive:
                print()
                print(clr(f"  {name}'s beliefs:", B))
                print(f"    Suspect: {clr(suspect, B)}  {pct_bar(ps, 8)} {ps*100:.0f}%")
                print(f"    Weapon:  {clr(weapon,  B)}  {pct_bar(pw, 8)} {pw*100:.0f}%")
                print(f"    Room:    {clr(room,    B)}  {pct_bar(pr, 8)} {pr*100:.0f}%")
                held = [c for c in [suspect, weapon] if c in player.hand]
                if held:
                    print(clr(f"    ({name} holds {', '.join(held)} — knows not in envelope)", D))
                print()
                print(clr(f"  Suggestion: {suspect} / {weapon} / {room}", B, C))
                print(clr(f"  Asking:     {ask_target}  ({movers[ask_target].character})", B))
                print()

            # ── The targeted person responds ─────────────────────────────────
            can_show = [c for c in [suspect, weapon, room] if c in resp.hand]

            if can_show:
                already_known = [c for c in can_show if player.grid[c][ask_target] == HAS]
                shown = already_known[0] if already_known else can_show[0]

                if interactive:
                    print(f"  {clr(ask_target, B)}: shows a card")
                    print(clr(f"  → {name} sees: {clr(shown, G, B)}", G))

                t_before = len(player.trail.all_entries())
                player._set_with_trail(shown, ask_target, HAS,
                    f"{ask_target} showed it when asked {suspect}/{weapon}/{room}")
                player._infer()
                new_for_suggester = new_entries(player, t_before)

                # 3E — record ask for v2 players
                if hasattr(player, 'record_ask'):
                    player.record_ask(ask_target, [suspect, weapon, room], True)

                for k in range(n_players):
                    if k == pi or k == ti:
                        continue
                    third = players[k]
                    group = frozenset([suspect, weapon, room])
                    for card in [suspect, weapon, room]:
                        if third.grid[card][ask_target] != HASNT:
                            third.notes[card][ask_target].append(group)
                    t3_before = len(third.trail.all_entries())
                    third._infer()
                    new_for_third = new_entries(third, t3_before)
                    if interactive and new_for_third:
                        print(clr(f"    {NAMES[k]} deduces from notation:", D))
                        for e in new_for_third[:3]:
                            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                            print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                if interactive and new_for_suggester:
                    print(clr(f"    {name} deduces:", D))
                    for e in new_for_suggester[:4]:
                        sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                        print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                for c in [suspect, weapon, room]:
                    player.ask_counts[ask_target][c] += 1

                showed_by = ask_target
                if interactive:
                    print()

            else:
                if interactive:
                    print(f"  {clr(ask_target, B)}: {clr('no — passes', D)}")

                for k, other in enumerate(players):
                    if k == ti:
                        continue
                    o_before = len(other.trail.all_entries())
                    for card in [suspect, weapon, room]:
                        other._set_with_trail(card, ask_target, HASNT,
                            f"{ask_target} passed when {name} asked {suspect}/{weapon}/{room}")
                    other._infer()
                    new_o = new_entries(other, o_before)
                    chain = [e for e in new_o if f"{ask_target} passed" not in e["reason"]]
                    if interactive and chain:
                        print(clr(f"    {NAMES[k]} deduces:", D))
                        for e in chain[:3]:
                            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                            print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                for c in [suspect, weapon, room]:
                    player.ask_counts[ask_target][c] += 1

                # 3E — record ask for v2 players
                if hasattr(player, 'record_ask'):
                    player.record_ask(ask_target, [suspect, weapon, room], False)

                showed_by = None

                for card, cat in [(suspect, "suspect"), (weapon, "weapon"), (room, "room")]:
                    if card not in player.hand and player.solution[cat] is None:
                        if all(player.grid[card][n] == HASNT for n in NAMES):
                            player.solution[cat] = card
                            if interactive:
                                print(clr(f"  → {name} concludes {card} is in the envelope!", G, B))
                player._infer()

            player.log.append({
                "turn": turn_num, "suggester": name,
                "suspect": suspect, "weapon": weapon, "room": room,
                "asked": ask_target, "showed": showed_by is not None,
            })
            player.trail.next_turn()

            if interactive:
                print()
                _print_standings(players, envelope)

            if interactive and not autorun:
                hint = (f"  Enter=next  1–{n_players}=grid  i{{n}}=inference  "
                        f"s{{n}}=scoresheet  m/r=map  a=auto  stats  q=quit  > ")
                while True:
                    raw = input(clr(hint, D)).strip().lower()
                    if handle_view(raw, players):
                        continue
                    if raw == "a":
                        autorun = True
                    elif raw == "stats":
                        if running_results is not None:
                            _print_running_stats(running_results)
                        continue
                    elif raw == "q":
                        print(clr("\nSimulation ended.\n", D))
                        return None, turn_num + 1, False
                    break
            elif interactive:
                time.sleep(0.15)

            if winner:
                break

        if not winner:
            turn_num += 1

    if interactive and not winner:
        print(clr(f"\n  No winner in 80 rounds.", R))
        print(clr(f"  Actual: {envelope['suspect']} / {envelope['weapon']} / {envelope['room']}", C))
        print()
        input(clr("  Press Enter to exit...", D))

    return winner, turn_num + 1, correct


# ─────────────────────────────────────────────────────────────────────────────
# BATCH MODE
# ─────────────────────────────────────────────────────────────────────────────
def _run_batch(n_players: int, models: dict, n_games: int):
    results       = []
    flagged_state = None   # rng state before first wrong-accusation game
    flagged_idx   = None   # 1-based game number

    print()
    print(clr(f"  Running {n_games} games silently...", D))
    print(clr(f"  (Turn order is shuffled each game to remove positional bias.)", D))

    for game_i in range(n_games):
        rng_state = random.getstate()          # capture state before this game
        winner, turns, correct = _run_one_game(
            n_players, models, interactive=False
        )
        results.append((winner, turns, correct))

        # Flag the first game where someone accused incorrectly
        if not correct and winner is not None and flagged_state is None:
            flagged_state = rng_state
            flagged_idx   = game_i + 1

        if (game_i + 1) % max(1, n_games // 10) == 0:
            done_pct = (game_i + 1) / n_games * 100
            print(clr(f"  {game_i+1}/{n_games} ({done_pct:.0f}%)...", D), end="\r")

    print()
    _print_batch_stats(n_players, models, n_games, results)

    if flagged_state is not None:
        print(clr(f"  ⚠  Game {flagged_idx} ended with a WRONG accusation.", R, B))
        print(clr("     Replay it interactively to step through every turn.", D))
        raw = input(clr("  Replay game now? (y/n) → ", B)).strip().lower()
        if raw in ("y", "yes"):
            random.setstate(flagged_state)   # rewind RNG to reproduce exact game
            _run_one_game(n_players, models, interactive=True)
            return

    input(clr("  Press Enter to exit...", D))


# ─────────────────────────────────────────────────────────────────────────────
# SETUP — ask n_players, model per player, batch/interactive
# ─────────────────────────────────────────────────────────────────────────────
def prompt_setup() -> tuple:
    """
    Returns (n_players, models: dict, n_games: int).
    4A: model selection per player.
    4B: batch/interactive selection.
    """
    clear()
    print(clr("╔═══════════════════════════════════════════════════╗", C, B))
    print(clr("║        CLUE SIMULATOR — AI PLAYERS                ║", C, B))
    print(clr("╚═══════════════════════════════════════════════════╝", C, B))
    print()

    while True:
        raw = input(clr("  How many players? (2–6): ", B)).strip()
        if raw.isdigit() and 2 <= int(raw) <= 6:
            n_players = int(raw)
            break
        print(clr("  Enter a number between 2 and 6.", R))

    names = ALL_NAMES[:n_players]
    print()

    # 4A — model selection
    print(clr("  Model selection per player:", B))
    print(clr("    1 = v1.0  (CluePlayer — original engine)", D))
    print(clr("    2 = v2.0  (CluePlayerV2 — hand-weighted, pigeonhole, IG targeting)", D))
    print()
    models = {}
    for name in names:
        while True:
            raw = input(clr(f"  {name:<8} — model?  1=v1.0  2=v2.0  [default=1]: ", B)).strip()
            if not raw or raw == "1":
                models[name] = "1.0"
                break
            elif raw == "2":
                models[name] = "2.0"
                break
            print(clr("  Enter 1 or 2.", R))
    print()

    # 4B — batch / interactive
    while True:
        raw = input(clr(
            "  How many games to simulate?  [1 = interactive, 2–1000 = batch]: ", B
        )).strip()
        if not raw:
            n_games = 1
            break
        try:
            n_games = int(raw)
            if 1 <= n_games <= 1000:
                break
        except ValueError:
            pass
        print(clr("  Enter 1–1000.", R))

    return n_players, models, n_games


# ─────────────────────────────────────────────────────────────────────────────
# MAIN ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────
def run():
    global NAMES, movers_ref, active_player_name, active_target_room, _player_models

    n_players, models, n_games = prompt_setup()
    NAMES = ALL_NAMES[:n_players]

    if n_games == 1:
        # 4B interactive mode — show deal screen then run
        characters = random.sample(SUSPECTS, n_players)
        clear()
        print(clr("╔═══════════════════════════════════════════════════╗", C, B))
        print(clr(f"║   CLUE SIMULATOR — {n_players} AI PLAYERS{' '*(28-len(str(n_players)))}║", C, B))
        print(clr("╚═══════════════════════════════════════════════════╝", C, B))
        print()
        _run_one_game(n_players, models, interactive=True)
    else:
        # 4B batch mode
        clear()
        print(clr("╔═══════════════════════════════════════════════════╗", C, B))
        print(clr(f"║   CLUE SIMULATOR — BATCH MODE                     ║", C, B))
        print(clr("╚═══════════════════════════════════════════════════╝", C, B))
        print()
        print(clr(f"  Players: {', '.join(f'{n} [{models[n]}]' for n in ALL_NAMES[:n_players])}", D))
        _run_batch(n_players, models, n_games)


if __name__ == "__main__":
    run()
