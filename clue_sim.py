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
  - The third player only learns that an exchange happened (notation group).

Controls at each turn-break:
  Enter       — next turn
  1–6         — view that player's full deduction grid
  i1–i6       — view that player's inference board (reasoning chain)
  s1–s6       — view that player's scoresheet (compact notepad view)
  a           — auto-run (no more pauses until someone wins)
  q           — quit
"""

import random
import time
from clue_player import (
    CluePlayer, SUSPECTS, WEAPONS, ROOMS, ALL_CARDS,
    HAS, HASNT, UNK, clr, clear, pct_bar, G, R, C, B, D, X,
)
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
# BUILD PLAYER
# ─────────────────────────────────────────────────────────────────────────────
def build_player(name: str, hand: list, hand_sizes: dict) -> CluePlayer:
    p = CluePlayer()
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


# ─────────────────────────────────────────────────────────────────────────────
# MOVEMENT DECISION
# ─────────────────────────────────────────────────────────────────────────────
def pick_move(player: CluePlayer, mover: Mover, roll: int) -> tuple:
    """
    Decide where to move given the dice roll.
    Returns (target_room | None, entered_new_room: bool, reachable_list).
    Updates mover.room / mover.pos and player.current_room.
    """
    conf      = player._confidence()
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
        return room, True, reachable

    # Priority 2: best unknown room that's reachable
    unk_reachable = [(r, d) for r, d in reachable if r in unknown]
    if unk_reachable:
        best = max(unk_reachable, key=lambda x: conf.get(x[0], 0))[0]
        mover.move_to(best)
        player.current_room = best
        return best, True, reachable

    # Priority 3: any reachable room (might still learn about suspects/weapons)
    if reachable:
        closest = reachable[0][0]
        mover.move_to(closest)
        player.current_room = closest
        return closest, True, reachable

    # No room reachable this roll
    if mover.room:
        # Stay in current room — can still suggest here
        player.current_room = mover.room
        return mover.room, False, reachable

    # In corridor, advance toward best target
    target = (max(unknown, key=lambda r: conf.get(r, 0))
              if unknown else random.choice(ROOMS))
    mover.advance(target, roll)
    player.current_room = None
    return None, False, reachable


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
    """Display the board using cluedo_map with the active player highlighted."""
    mover = movers_ref.get(active_player_name)

    blue_tiles:    set = set()
    green_tiles:   set = set()
    char_positions: dict = {}

    if mover:
        tile = _mover_display_tile(mover)
        if mover.room:
            blue_tiles = get_room_all_tiles(mover.room)
        elif tile:
            blue_tiles = {tile}
        map_name = _CHAR_NAME_TO_MAP.get(mover.character)
        if map_name and tile:
            char_positions[map_name] = tile

    if active_target_room:
        green_tiles = get_room_all_tiles(active_target_room)

    show_map_highlighted(char_positions, blue_tiles, green_tiles)
    if mover:
        loc = mover.room or "corridor"
        print(clr(f"  Active player: {active_player_name}  ({mover.character})  —  {loc}", B))
    if active_target_room:
        print(clr(f"  → Target:      {active_target_room}", G, B))
    print()
    input(clr("  Enter=back  > ", D))


# ─────────────────────────────────────────────────────────────────────────────
# VIEW DISPATCHER
# ─────────────────────────────────────────────────────────────────────────────
def handle_view(raw: str, players: list) -> bool:
    n = len(players)
    if raw == "m":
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
# SETUP PROMPT
# ─────────────────────────────────────────────────────────────────────────────
def prompt_setup() -> int:
    clear()
    print(clr("╔═══════════════════════════════════════════════════╗", C, B))
    print(clr("║        CLUE SIMULATOR — AI PLAYERS                ║", C, B))
    print(clr("╚═══════════════════════════════════════════════════╝", C, B))
    print()
    while True:
        raw = input(clr("  How many players? (2–6): ", B)).strip()
        if raw.isdigit() and 2 <= int(raw) <= 6:
            return int(raw)
        print(clr("  Enter a number between 2 and 6.", R))


# ─────────────────────────────────────────────────────────────────────────────
# MAIN SIM
# ─────────────────────────────────────────────────────────────────────────────
def run():
    global NAMES

    n_players = prompt_setup()
    NAMES = ALL_NAMES[:n_players]

    # Assign one Clue character (game piece) to each player
    characters = random.sample(SUSPECTS, n_players)
    char_map   = {NAMES[i]: characters[i] for i in range(n_players)}

    clear()
    print(clr("╔═══════════════════════════════════════════════════╗", C, B))
    print(clr(f"║   CLUE SIMULATOR — {n_players} AI PLAYERS{' '*(28-len(str(n_players)))}║", C, B))
    print(clr("╚═══════════════════════════════════════════════════╝", C, B))
    print()

    envelope, hands = deal(n_players)
    hand_sizes = {NAMES[i]: len(hands[i]) for i in range(n_players)}

    print(clr("  ── THE DEAL ──────────────────────────────────────────", C, B))
    print()
    print(clr(f"  ENVELOPE (secret):  {envelope['suspect']}  /  {envelope['weapon']}  /  {envelope['room']}", R, B))
    print()
    for i in range(n_players):
        char   = char_map[NAMES[i]]
        starts = CHARACTER_STARTS[char]
        print(f"  {clr(NAMES[i], B)} plays {clr(char, C)} "
              f"(starts at {starts})  "
              f"({len(hands[i])} cards): {', '.join(hands[i])}")
    print()
    print(clr("  MOVEMENT: players roll 2d6 each turn and can only enter reachable rooms.", D))
    print(clr("  Secret passages (Study↔Kitchen, Lounge↔Conservatory) are always free.", D))
    print(clr("  Suggestions can only be made from inside a room.", D))
    print()
    print(clr(f"  Controls: Enter=next  1–{n_players}=grid  i{{n}}=inference  s{{n}}=scoresheet  m=map  a=auto  q=quit", D))
    print()
    input(clr("  Press Enter to begin...", D))

    players = [build_player(NAMES[i], hands[i], hand_sizes) for i in range(n_players)]
    movers  = {NAMES[i]: Mover(NAMES[i], char_map[NAMES[i]]) for i in range(n_players)}

    autorun  = False
    turn_num = 0
    winner   = None

    while turn_num < 80 and not winner:
        for pi in range(n_players):
            player = players[pi]
            name   = NAMES[pi]
            mover  = movers[name]

            # ── Accusation check ──────────────────────────────────────────────
            gs, gw, gr, ov = best_guess(player)
            if ov >= 0.99:
                clear()
                print(clr(f"═══ {name.upper()} IS READY TO ACCUSE ══════════════════════════════", G, B))
                print()
                print(f"  {clr(name, B)} ({clr(mover.character, C)}) accuses:")
                print(f"    {clr(gs, B)} / {clr(gw, B)} / {clr(gr, B)}")
                print()
                correct = (gs == envelope["suspect"] and
                           gw == envelope["weapon"]  and
                           gr == envelope["room"])
                if correct:
                    print(clr(f"  ✓  CORRECT!  {name} wins!", G, B))
                else:
                    print(clr(f"  ✗  WRONG! Actual: {envelope['suspect']} / {envelope['weapon']} / {envelope['room']}", R, B))
                print()
                print(clr(f"  Game over after {turn_num} full round(s).", D))
                winner = name

                print()
                raw = input(clr("  View boards? (1–n / i1–in / s1–sn / m=map or Enter to skip) >", D)).strip().lower()
                while handle_view(raw, players) or (raw and (raw == "m" or raw.isdigit() or raw[0] in ("i","s"))):
                    raw = input(clr("  View another? (or Enter to exit) > ", D)).strip().lower()
                break

            # ── Roll dice ─────────────────────────────────────────────────────
            d1, d2, roll = roll_dice()

            # ── Decide movement ───────────────────────────────────────────────
            was_at       = mover.location_str()
            target_room, entered_new, reachable = pick_move(player, mover, roll)

            # ── Display turn header ───────────────────────────────────────────
            clear()
            print(clr(f"═══ ROUND {turn_num+1}  —  {name.upper()} ({mover.character}) ══════════════════════", C, B))
            print()

            # Dice + movement block
            print(clr(f"  📍 Was: {was_at}", D))
            die_str = clr(f"  🎲 Rolls: {d1} + {d2} = {clr(str(roll), B, C)}", B)
            print(die_str)

            # Show reachable rooms
            if reachable:
                r_list = "  ".join(f"{r}({d})" for r, d in reachable[:5])
                print(clr(f"  Reachable: {r_list}", D))
                if len(reachable) > 5:
                    print(clr(f"             ...+{len(reachable)-5} more", D))
            else:
                print(clr(f"  No rooms reachable with roll of {roll}", R))

            if target_room and entered_new:
                print(clr(f"  → Moves to: {clr(target_room, G, B)}", G))
            elif target_room and not entered_new:
                print(clr(f"  → Stays in: {clr(target_room, C)}", C) +
                      clr("  (can't reach elsewhere)", D))
            else:
                print(clr(f"  → Advances in corridor toward target", D) +
                      clr(f"  (now at {mover.pos})", D))
                print(clr("  No suggestion this turn (not in a room).", R))
                # Log trail turn, skip to next player
                player.trail.next_turn()
                print()
                # Show standings briefly
                _print_standings(players, envelope)
                if not autorun:
                    hint = f"  Enter=next  1–{n_players}=grid  i{{n}}=inference  s{{n}}=scoresheet  m=map  a=auto  q=quit  > "
                    while True:
                        raw = input(clr(hint, D)).strip().lower()
                        if handle_view(raw, players):
                            continue
                        if raw == "a":
                            autorun = True
                        elif raw == "q":
                            print(clr("\nSimulation ended.\n", D))
                            return
                        break
                else:
                    time.sleep(0.3)
                continue

            # ── Build suggestion (room is fixed = current room) ───────────────
            print()
            conf = player._confidence()
            suspect, ps = player._best_in("suspect", SUSPECTS, conf)
            weapon,  pw = player._best_in("weapon",  WEAPONS,  conf)
            room         = target_room
            pr           = conf.get(room, 0.5)

            if not suspect or not weapon:
                player.trail.next_turn()
                continue

            # ── Pick who to ask ───────────────────────────────────────────────
            ask_target = player._best_target(suspect, weapon, room)
            if not ask_target:
                player.trail.next_turn()
                continue
            ti   = NAMES.index(ask_target)
            resp = players[ti]

            print(clr(f"  {name}'s current beliefs:", B))
            print(f"    Suspect: {clr(suspect, B)}  {pct_bar(ps, 8)} {ps*100:.0f}%")
            print(f"    Weapon:  {clr(weapon,  B)}  {pct_bar(pw, 8)} {pw*100:.0f}%")
            print(f"    Room:    {clr(room,    B)}  {pct_bar(pr, 8)} {pr*100:.0f}%")
            held = [c for c in [suspect, weapon] if c in player.hand]
            if held:
                print(clr(f"    ({name} holds {', '.join(held)} — knows it's not in the envelope)", D))
            print()
            print(clr(f"  Suggestion: {suspect} / {weapon} / {room}", B, C))
            print(clr(f"  Asking:     {ask_target}  ({clr(movers[ask_target].character, C)})", B))
            print()

            # ── The targeted person responds ──────────────────────────────────
            can_show = [c for c in [suspect, weapon, room] if c in resp.hand]

            if can_show:
                already_known = [c for c in can_show if player.grid[c][ask_target] == HAS]
                shown = already_known[0] if already_known else can_show[0]

                print(f"  {clr(ask_target, B)}: shows a card")
                print(clr(f"  → {name} sees: {clr(shown, G, B)}", G))

                t_before = len(player.trail.all_entries())
                player._set_with_trail(shown, ask_target, HAS,
                    f"{ask_target} showed it when asked {suspect}/{weapon}/{room}")
                player._infer()
                new_for_suggester = new_entries(player, t_before)

                # All other players get only a notation group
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
                    if new_for_third:
                        print(clr(f"    {NAMES[k]} deduces from the notation:", D))
                        for e in new_for_third[:3]:
                            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                            print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                if new_for_suggester:
                    print(clr(f"    {name} deduces:", D))
                    for e in new_for_suggester[:4]:
                        sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                        print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                for c in [suspect, weapon, room]:
                    player.ask_counts[ask_target][c] += 1

                showed_by = ask_target
                print()

            else:
                print(f"  {clr(ask_target, B)}: {clr('no — passes', D)}")

                for k, other in enumerate(players):
                    if k == ti:
                        continue
                    o_before = len(other.trail.all_entries())
                    for card in [suspect, weapon, room]:
                        other._set_with_trail(card, ask_target, HASNT,
                            f"{ask_target} passed when {name} asked {suspect}/{weapon}/{room}")
                    other._infer()
                    new_o  = new_entries(other, o_before)
                    chain  = [e for e in new_o if f"{ask_target} passed" not in e["reason"]]
                    if chain:
                        print(clr(f"    {NAMES[k]} deduces:", D))
                        for e in chain[:3]:
                            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                            print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                for c in [suspect, weapon, room]:
                    player.ask_counts[ask_target][c] += 1

                showed_by = None

                for card, cat in [(suspect, "suspect"), (weapon, "weapon"), (room, "room")]:
                    if card not in player.hand and player.solution[cat] is None:
                        if all(player.grid[card][n] == HASNT for n in NAMES):
                            player.solution[cat] = card
                            print(clr(f"  → {name} concludes {card} is in the envelope!", G, B))
                player._infer()

            player.log.append({
                "turn": turn_num, "suggester": name,
                "suspect": suspect, "weapon": weapon, "room": room,
                "asked": ask_target, "showed": showed_by is not None,
            })
            player.trail.next_turn()

            # ── Standings ─────────────────────────────────────────────────────
            print()
            _print_standings(players, envelope)

            # ── Controls ──────────────────────────────────────────────────────
            if not autorun:
                hint = f"  Enter=next  1–{n_players}=grid  i{{n}}=inference  s{{n}}=scoresheet  m=map  a=auto  q=quit  > "
                while True:
                    raw = input(clr(hint, D)).strip().lower()
                    if handle_view(raw, players):
                        continue
                    if raw == "a":
                        autorun = True
                    elif raw == "q":
                        print(clr("\nSimulation ended.\n", D))
                        return
                    break
            else:
                time.sleep(0.3)

            if winner:
                break

        if not winner:
            turn_num += 1

    if not winner:
        print(clr(f"\n  No winner in 80 rounds.", R))
        print(clr(f"  Actual: {envelope['suspect']} / {envelope['weapon']} / {envelope['room']}", C))
    print()
    input(clr("  Press Enter to exit...", D))


def _print_standings(players: list, envelope: dict):
    """Print current standings table."""
    print(clr("  ── CURRENT STANDINGS ──────────────────────────────────", C))
    print(clr(f"  {'Player':<12} {'Character':<16} {'Location':<18} {'Guess':<50} Conf", D))
    print(clr("  " + "─" * 110, D))
    for k, p in enumerate(players):
        gs, gw, gr, ov = best_guess(p)
        bar  = pct_bar(ov, 6)
        flag = clr("  ← READY", G, B) if ov >= 0.99 else ""
        cs   = clr("✓", G) if gs == envelope["suspect"] else clr("✗", R)
        cw   = clr("✓", G) if gw == envelope["weapon"]  else clr("✗", R)
        cr   = clr("✓", G) if gr == envelope["room"]    else clr("✗", R)
        char = movers_ref.get(NAMES[k])
        loc  = char.short_loc() if char else "?"
        print(f"  {clr(NAMES[k], B):<14} "
              f"{(char.character if char else '?'):<18} "
              f"{loc:<20} "
              f"{cs}{(gs or '?'):<18} "
              f"{cw}{(gw or '?'):<14} "
              f"{cr}{(gr or '?'):<14} "
              f"{bar} {ov*100:.0f}%{flag}")
    print()
    print(clr(f"  (Actual: {envelope['suspect']} / {envelope['weapon']} / {envelope['room']})", D))
    print()


# Module-level ref to movers so _print_standings can use it (set in run())
movers_ref: dict = {}


def run():
    global NAMES, movers_ref, active_player_name, active_target_room

    n_players = prompt_setup()
    NAMES = ALL_NAMES[:n_players]

    characters = random.sample(SUSPECTS, n_players)
    char_map   = {NAMES[i]: characters[i] for i in range(n_players)}

    clear()
    print(clr("╔═══════════════════════════════════════════════════╗", C, B))
    print(clr(f"║   CLUE SIMULATOR — {n_players} AI PLAYERS{' '*(28-len(str(n_players)))}║", C, B))
    print(clr("╚═══════════════════════════════════════════════════╝", C, B))
    print()

    envelope, hands = deal(n_players)
    hand_sizes = {NAMES[i]: len(hands[i]) for i in range(n_players)}

    print(clr("  ── THE DEAL ──────────────────────────────────────────", C, B))
    print()
    print(clr(f"  ENVELOPE (secret):  {envelope['suspect']}  /  {envelope['weapon']}  /  {envelope['room']}", R, B))
    print()
    for i in range(n_players):
        char     = char_map[NAMES[i]]
        map_name = _CHAR_NAME_TO_MAP.get(char)
        starts   = MAP_STARTING_POSITIONS.get(map_name, "?")
        print(f"  {clr(NAMES[i], B)} plays {clr(char, C)} "
              f"starts at {starts}  "
              f"({len(hands[i])} cards): {', '.join(hands[i])}")
    print()
    print(clr("  MOVEMENT: players roll 2d6 each turn and can only enter reachable rooms.", D))
    print(clr("  Secret passages (Study↔Kitchen, Lounge↔Conservatory) are always free.", D))
    print(clr("  Suggestions can only be made from inside a room.", D))
    print()
    print(clr(f"  Controls: Enter=next  1–{n_players}=grid  i{{n}}=inference  s{{n}}=scoresheet  m=map  a=auto  q=quit", D))
    print()
    input(clr("  Press Enter to begin...", D))

    players   = [build_player(NAMES[i], hands[i], hand_sizes) for i in range(n_players)]
    movers    = {NAMES[i]: Mover(NAMES[i], char_map[NAMES[i]]) for i in range(n_players)}
    movers_ref = movers

    autorun  = False
    turn_num = 0
    winner   = None

    while turn_num < 80 and not winner:
        for pi in range(n_players):
            player = players[pi]
            name   = NAMES[pi]
            mover  = movers[name]

            # ── Accusation check ──────────────────────────────────────────────
            gs, gw, gr, ov = best_guess(player)
            if ov >= 0.99:
                clear()
                print(clr(f"═══ {name.upper()} IS READY TO ACCUSE ══════════════════════════════", G, B))
                print()
                print(f"  {clr(name, B)} ({clr(mover.character, C)}) accuses:")
                print(f"    {clr(gs, B)} / {clr(gw, B)} / {clr(gr, B)}")
                print()
                correct = (gs == envelope["suspect"] and
                           gw == envelope["weapon"]  and
                           gr == envelope["room"])
                if correct:
                    print(clr(f"  ✓  CORRECT!  {name} wins!", G, B))
                else:
                    print(clr(f"  ✗  WRONG! Actual: {envelope['suspect']} / {envelope['weapon']} / {envelope['room']}", R, B))
                print()
                print(clr(f"  Game over after {turn_num} full round(s).", D))
                winner = name

                print()
                raw = input(clr("  View boards? (1–n / i1–in / s1–sn / m=map or Enter to skip) >", D)).strip().lower()
                while handle_view(raw, players) or (raw and (raw == "m" or raw.isdigit() or raw[0] in ("i","s"))):
                    raw = input(clr("  View another? (or Enter to exit) > ", D)).strip().lower()
                break

            # ── Roll dice ─────────────────────────────────────────────────────
            d1, d2, roll = roll_dice()

            # ── Decide movement ───────────────────────────────────────────────
            was_at       = mover.location_str()
            target_room, entered_new, reachable = pick_move(player, mover, roll)
            active_player_name = name
            active_target_room = target_room or ""

            # ── Display turn header ───────────────────────────────────────────
            clear()
            print(clr(f"═══ ROUND {turn_num+1}  —  {name.upper()} ({mover.character}) ══════════════════════", C, B))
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
                print(clr(f"  → Still in corridor at {mover.pos}", D))
                print(clr("  No suggestion this turn.", R))
                player.trail.next_turn()
                print()
                _print_standings(players, envelope)
                if not autorun:
                    hint = f"  Enter=next  1–{n_players}=grid  i{{n}}=inference  s{{n}}=scoresheet  m=map  a=auto  q=quit  > "
                    while True:
                        raw = input(clr(hint, D)).strip().lower()
                        if handle_view(raw, players):
                            continue
                        if raw == "a":
                            autorun = True
                        elif raw == "q":
                            print(clr("\nSimulation ended.\n", D))
                            return
                        break
                else:
                    time.sleep(0.3)
                continue

            # ── Build suggestion ──────────────────────────────────────────────
            print()
            conf     = player._confidence()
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

            # ── Response ──────────────────────────────────────────────────────
            can_show = [c for c in [suspect, weapon, room] if c in resp.hand]

            if can_show:
                already_known = [c for c in can_show if player.grid[c][ask_target] == HAS]
                shown = already_known[0] if already_known else can_show[0]

                print(f"  {clr(ask_target, B)}: shows a card")
                print(clr(f"  → {name} sees: {clr(shown, G, B)}", G))

                t_before = len(player.trail.all_entries())
                player._set_with_trail(shown, ask_target, HAS,
                    f"{ask_target} showed it when asked {suspect}/{weapon}/{room}")
                player._infer()
                new_for_suggester = new_entries(player, t_before)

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
                    if new_for_third:
                        print(clr(f"    {NAMES[k]} deduces from notation:", D))
                        for e in new_for_third[:3]:
                            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                            print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                if new_for_suggester:
                    print(clr(f"    {name} deduces:", D))
                    for e in new_for_suggester[:4]:
                        sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                        print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                for c in [suspect, weapon, room]:
                    player.ask_counts[ask_target][c] += 1

                showed_by = ask_target
                print()

            else:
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
                    if chain:
                        print(clr(f"    {NAMES[k]} deduces:", D))
                        for e in chain[:3]:
                            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
                            print(clr(f"      {sym} {e['player']:10} {e['card']}  ← {e['reason']}", D))

                for c in [suspect, weapon, room]:
                    player.ask_counts[ask_target][c] += 1

                showed_by = None

                for card, cat in [(suspect, "suspect"), (weapon, "weapon"), (room, "room")]:
                    if card not in player.hand and player.solution[cat] is None:
                        if all(player.grid[card][n] == HASNT for n in NAMES):
                            player.solution[cat] = card
                            print(clr(f"  → {name} concludes {card} is in the envelope!", G, B))
                player._infer()

            player.log.append({
                "turn": turn_num, "suggester": name,
                "suspect": suspect, "weapon": weapon, "room": room,
                "asked": ask_target, "showed": showed_by is not None,
            })
            player.trail.next_turn()

            # ── Standings ─────────────────────────────────────────────────────
            print()
            _print_standings(players, envelope)

            # ── Controls ──────────────────────────────────────────────────────
            if not autorun:
                hint = f"  Enter=next  1–{n_players}=grid  i{{n}}=inference  s{{n}}=scoresheet  m=map  a=auto  q=quit  > "
                while True:
                    raw = input(clr(hint, D)).strip().lower()
                    if handle_view(raw, players):
                        continue
                    if raw == "a":
                        autorun = True
                    elif raw == "q":
                        print(clr("\nSimulation ended.\n", D))
                        return
                    break
            else:
                time.sleep(0.3)

            if winner:
                break

        if not winner:
            turn_num += 1

    if not winner:
        print(clr(f"\n  No winner in 80 rounds.", R))
        print(clr(f"  Actual: {envelope['suspect']} / {envelope['weapon']} / {envelope['room']}", C))
    print()
    input(clr("  Press Enter to exit...", D))


if __name__ == "__main__":
    run()
