#!/usr/bin/env python3
"""Clue Player Engine"""

MODEL_VERSION = "1.0"

import os
from collections import defaultdict
from clue_board import (
    CLUE_CARDS, get_clue_card_advice, SECRET_PASSAGES,
)
from cluedo_map import (
    show_map_highlighted,
    get_room_display_tile,
    get_room_all_tiles,
    bfs_reachable,
    STARTING_POSITIONS as MAP_STARTING_POSITIONS,
    ROOMS as _MAP_ROOMS_DATA,
    is_void,
    get_room_at,
)

# Maps clue_player character names to cluedo_map suspect names
_CHAR_NAME_TO_MAP: dict = {
    "Miss Scarlett": "Miss Scarlett",
    "Col. Mustard":  "Colonel Mustard",
    "Mrs. White":    "Mrs. White",
    "Mr. Green":     "Reverend Green",
    "Mrs. Peacock":  "Mrs. Peacock",
    "Prof. Plum":    "Professor Plum",
    "Dr. Orchid":    None,
}

SUSPECTS = ["Miss Scarlett", "Col. Mustard", "Mrs. White",
            "Mr. Green", "Mrs. Peacock", "Prof. Plum"]
WEAPONS  = ["Candlestick", "Knife", "Lead Pipe", "Revolver", "Rope", "Wrench"]
ROOMS    = ["Kitchen", "Ballroom", "Conservatory", "Billiard Room",
            "Library", "Study", "Hall", "Lounge", "Dining Room"]
ALL_CARDS = SUSPECTS + WEAPONS + ROOMS

# Two-letter shortcuts for fast card entry — shown to user at start and on suggestion screens
SHORTCUTS = {
    "sc": "Miss Scarlett", "mu": "Col. Mustard", "wh": "Mrs. White",
    "gr": "Mr. Green",     "pe": "Mrs. Peacock", "pl": "Prof. Plum",
    "ca": "Candlestick",   "kn": "Knife",        "le": "Lead Pipe",
    "re": "Revolver",      "ro": "Rope",          "wr": "Wrench",
    "ki": "Kitchen",       "ba": "Ballroom",      "co": "Conservatory",
    "bi": "Billiard Room", "li": "Library",       "st": "Study",
    "ha": "Hall",          "lo": "Lounge",        "di": "Dining Room",
}

HAS   = "HAS"
HASNT = "HASNT"
UNK   = "UNK"

G = "\033[92m"; R = "\033[91m"; Y = "\033[0m"
C = "\033[96m"; B = "\033[1m";  D = "\033[2m"; X = "\033[0m"

def clr(t, *codes): return "".join(codes) + str(t) + X
def clear(): os.system('cls' if os.name == 'nt' else 'clear')

def pct_bar(p, width=10):
    filled = round(p * width)
    bar = "█" * filled + "░" * (width - filled)
    color = G if p >= 0.75 else (B if p >= 0.45 else R)
    return clr(bar, color)


# ─────────────────────────────────────────────────────────────────────────────
# INFERENCE TRAIL
# ─────────────────────────────────────────────────────────────────────────────
class InferenceTrail:
    def __init__(self):
        self.entries = []
        self.turn    = 0

    def add(self, card, player, result, reason):
        self.entries.append({
            "turn": self.turn, "card": card,
            "player": player, "result": result, "reason": reason,
        })

    def next_turn(self):
        self.turn += 1

    def for_card(self, card):
        return [e for e in self.entries if e["card"] == card]

    def for_player(self, player):
        return [e for e in self.entries if e["player"] == player]

    def all_entries(self):
        return list(self.entries)


# ─────────────────────────────────────────────────────────────────────────────
class CluePlayer:
    def __init__(self):
        self.my_name           = "You"
        self.players           = []
        self.hand              = []
        self.hand_sizes        = {}
        self.grid              = {}
        self.notes             = {}
        self.solution          = {"suspect": None, "weapon": None, "room": None}
        self.log               = []
        self.shown_to_table    = []
        self.turn_idx          = 0
        self.eliminated        = set()
        self.current_room      = None
        self.my_character      = None
        self.trail             = InferenceTrail()
        self.ask_counts        = defaultdict(lambda: defaultdict(int))
        self.player_rooms      = {}
        self.played_clue_cards = []

    # ─────────────────────────────────────────────────────────────────────────
    # SETUP — one-time, speed not critical
    # ─────────────────────────────────────────────────────────────────────────
    def setup(self):
        clear()
        print(clr("╔══════════════════════════════════════╗", C, B))
        print(clr("║         CLUE  PLAYER  ENGINE         ║", C, B))
        print(clr("╚══════════════════════════════════════╝", C, B))
        print()

        n = self._input_int("How many players (3-6)? ", 3, 6)
        print()

        print(clr("Enter all player names in turn order:", B))
        self.players = []
        for i in range(n):
            raw = input(f"  Player {i+1}: ").strip()
            self.players.append(raw if raw else f"Player {i+1}")
        print()

        print(clr("Which one are you?", B))
        for i, p in enumerate(self.players):
            print(f"  {clr(i+1, B)}  {p}")
        while True:
            try:
                me_idx = int(input("  → ").strip()) - 1
                if 0 <= me_idx < n: break
                print(clr(f"  Pick 1–{n}.", R))
            except ValueError:
                print(clr("  Enter a number.", R))
        self.my_name = self.players[me_idx]
        self.turn_idx = 0
        print(clr(f"  Got it — you are {self.my_name}.", G))
        print()

        for card in ALL_CARDS:
            self.grid[card]  = {p: UNK for p in self.players}
            self.notes[card] = {p: []   for p in self.players}
        for p in self.players:
            self.player_rooms[p] = None

        remainder  = 18 % n
        cards_each = 18 // n
        for p in self.players:
            self.hand_sizes[p] = cards_each

        if remainder == 0:
            print(clr(f"Each player gets {cards_each} cards.", G))
        else:
            shown_count = remainder
            print(clr(f"18 doesn't divide evenly — {shown_count} card(s) shown face-up.", B))
            print(clr(f"Each player gets {cards_each} cards.", D))
            print()
            print(clr(f"Enter the {shown_count} face-up card(s):", B))
            self._show_all_cards()
            print()
            while len(self.shown_to_table) < shown_count:
                card = self._pick_card(f"  Face-up card {len(self.shown_to_table)+1}: ")
                if card in self.shown_to_table:
                    print(clr("  Already entered.", R)); continue
                self.shown_to_table.append(card)
                for p in self.players:
                    self.grid[card][p] = HASNT
                self.trail.add(card, "ALL", HASNT, "Shown face-up to table at game start")
                print(clr(f"  ✓ {card}", G))
        print()

        print(clr("Enter YOUR cards:", B))
        self._show_all_cards()
        print()
        hand_size = self.hand_sizes[self.my_name]
        print(clr(f"You have {hand_size} cards:", D))
        while len(self.hand) < hand_size:
            card = self._pick_card(f"  Card {len(self.hand)+1}: ")
            if card in self.hand:
                print(clr("  Already added.", R)); continue
            self.hand.append(card)
            self.grid[card][self.my_name] = HAS
            self.trail.add(card, self.my_name, HAS, "In your hand at deal")
            for p in self.players:
                if p != self.my_name:
                    self.grid[card][p] = HASNT
                    self.trail.add(card, p, HASNT, f"You hold {card} — others can't")
            print(clr(f"  ✓ {card}", G))

        self._infer()
        print()
        print(clr(f"Hand: {', '.join(self.hand)}", G, B))
        print()

        CHARACTER_STARTS = {
            "Miss Scarlett": None, "Col. Mustard": None, "Mrs. White": None,
            "Mr. Green": None,     "Mrs. Peacock": None, "Prof. Plum": None,
            "Dr. Orchid": None,
        }
        CHARACTER_NEAREST = {
            "Miss Scarlett": "Lounge",       "Col. Mustard":  "Lounge",
            "Mrs. White":    "Ballroom",     "Mr. Green":     "Ballroom",
            "Mrs. Peacock":  "Conservatory", "Prof. Plum":    "Study",
            "Dr. Orchid":    "Kitchen",
        }

        clear()
        print(clr("Which character are you playing?", B))
        characters = list(CHARACTER_STARTS.keys())
        for i, ch in enumerate(characters):
            nearest = CHARACTER_NEAREST[ch]
            print(f"  {clr(i+1, B)}  {ch:<20} {clr(f'nearest: {nearest}', D)}")
        print()
        chosen_char = None
        while chosen_char is None:
            raw = input("  → ").strip()
            try:
                chosen_char = characters[int(raw)-1]
            except (ValueError, IndexError):
                raw_l = raw.lower()
                matches = [c for c in characters if raw_l in c.lower()]
                if len(matches) == 1:
                    chosen_char = matches[0]
                else:
                    print(clr("  Invalid.", R))

        self.current_room = CHARACTER_STARTS[chosen_char]
        self.my_character = chosen_char
        _map_char = _CHAR_NAME_TO_MAP.get(chosen_char)
        self.my_tile = MAP_STARTING_POSITIONS.get(_map_char) if _map_char else None
        self.player_rooms[self.my_name] = self.current_room
        nearest = CHARACTER_NEAREST[chosen_char]
        print(clr(f"  {chosen_char} — starting in corridor, nearest room: {nearest}", G))
        print()

        print(clr("── SHORTCUTS (memorize these for fast play) ────────────", C))
        self._print_shortcut_ref()
        print()
        input(clr("Press Enter to start...", D))

    # ─────────────────────────────────────────────────────────────────────────
    # MAIN LOOP
    # ─────────────────────────────────────────────────────────────────────────
    def play(self):
        while True:
            current    = self.players[self.turn_idx]
            is_my_turn = (current == self.my_name)

            if is_my_turn:
                self.my_turn_full()
            else:
                clear()
                self._print_solution_line()
                self._print_turn_order()
                print()
                print(clr(f"  {current}'s turn", B))
                # One-liner menu — Enter = log their question (most common action)
                print(clr("  Enter=log  c=clue card  e=eliminate  v=board  m=map  t=trail  s=skip  q=quit", D))
                raw = input("  ").strip().lower()
                if raw in ("", "l"):
                    self.log_other_suggestion(current)
                elif raw == "c":
                    self.log_clue_card()
                    self._advance_turn()
                elif raw == "e":
                    self.eliminate_player()
                elif raw == "v":
                    self.view_board()
                elif raw == "m":
                    self._show_map_view()
                elif raw == "t":
                    self.view_inference_trail()
                elif raw == "g":
                    self.view_log()
                elif raw == "s":
                    self._advance_turn()
                elif raw == "q":
                    print(clr("\nGood detecting!\n", G)); break

    def _advance_turn(self):
        self.trail.next_turn()
        n = len(self.players)
        for _ in range(n):
            self.turn_idx = (self.turn_idx + 1) % n
            if self.players[self.turn_idx] not in self.eliminated:
                break

    def _print_turn_order(self):
        order_str = "  "
        for i, p in enumerate(self.players):
            if i == self.turn_idx:
                order_str += clr(f"[{p}]", G, B)
            elif p in self.eliminated:
                order_str += clr(p, D)
            else:
                order_str += p
            if i < len(self.players) - 1:
                order_str += " → "
        print(clr(order_str, D))

    # ─────────────────────────────────────────────────────────────────────────
    # MY TURN — single screen, no gates
    # ─────────────────────────────────────────────────────────────────────────
    def my_turn_full(self):
        clear()
        self._print_board()
        self._print_solution_line()
        print()
        if self.shown_to_table:
            print(clr(f"  Face-up: {', '.join(self.shown_to_table)}", D))

        # Pre-compute advice before showing roll prompt
        conf       = self._confidence()
        best_s, ps = self._best_in("suspect", SUSPECTS, conf)
        best_w, pw = self._best_in("weapon",  WEAPONS,  conf)

        print(clr("\n─── YOUR TURN ──────────────────────────────────────────", C, B))
        print()

        # ── Roll ─────────────────────────────────────────────────────────────
        while True:
            raw = input(clr("  Roll (2-12  or  m=🔍 magnifying glass): ", B)).strip().lower()
            if raw == "m":
                self.log_clue_card(my_turn=True)
                self._advance_turn()
                return
            try:
                rc = int(raw)
                if 2 <= rc <= 12:
                    break
            except ValueError:
                pass
            print(clr("  Enter 2-12 or m.", R))

        roll = rc

        # ── Room selection — BFS from actual tile position ────────────────────
        print()
        r_tiles, reachable = bfs_reachable(
            start_tile=self.my_tile if not self.current_room else None,
            start_room=self.current_room,
            steps=roll,
        )

        # Suggested room: best unknown reachable room by engine confidence
        _conf    = self._confidence()
        _unknown = [r for r in ROOMS
                    if not any(self.grid[r][p] == HAS for p in self.players)
                    and r not in self.shown_to_table]
        _sol_room = self.solution.get("room")
        if _sol_room and any(r == _sol_room for r, _ in reachable):
            best_room = _sol_room
        else:
            _unk_r = [(r, d) for r, d in reachable if r in _unknown]
            if _unk_r:
                best_room = max(_unk_r, key=lambda x: _conf.get(x[0], 0))[0]
            elif reachable:
                best_room = reachable[0][0]
            else:
                best_room = (_sol_room or
                             (max(_unknown, key=lambda r: _conf.get(r, 0)) if _unknown else None))

        self._show_movement_map(r_tiles, reachable, best_room)

        if self.current_room:
            stay_adv = self._stay_room_advice(self.current_room)
            print(clr(f"  Roll: {roll}  |  From: {self.current_room}", B))
            if stay_adv:
                print(clr(f"  ★ STAY: {stay_adv}", G, B))
            if not reachable:
                print(clr("  No rooms reachable — staying put.", R))
                self._advance_turn()
                return
            print(clr("  [0/Enter] STAY in " + self.current_room, G))
        else:
            import math as _math
            print(clr(f"  Roll: {roll}  |  In corridor.", B))
            if not reachable:
                # Task 5 / 4E — concrete corridor tile suggestion
                _conf2  = self._confidence()
                _unk2   = [r for r in ROOMS
                           if not any(self.grid[r][p] == HAS for p in self.players)
                           and r not in self.shown_to_table]
                _head   = (self.solution.get("room") or
                           (max(_unk2, key=lambda r: _conf2.get(r, 0)) if _unk2 else None))
                if _head and self.my_tile:
                    _best_tile, _rem = self._best_corridor_tile(self.my_tile, roll, _head)
                    _est = _math.ceil(_rem / 7) if _rem < 9999 else "?"
                    col, row = _best_tile
                    print(clr("  No rooms reachable this roll.", R))
                    print(clr(f"  ★ MOVE TO: tile ({col}, {row})  ← {roll} step(s) toward {_head}", G, B))
                    print(clr(f"  (Estimated {_est} turn(s) to reach {_head})", D))
                    input(clr("  Confirm you moved there (Enter): ", D))
                    self.my_tile = _best_tile
                else:
                    print(clr("  No rooms reachable this roll.", R))
                self._advance_turn()
                return

        if best_room and not any(r == best_room for r, _ in reachable):
            print(clr(f"  ★ HEAD TO:  {best_room}  (not reachable yet — keep moving)", G, B))

        for i, (r, d) in enumerate(reachable):
            passage_str = clr("  (secret passage)", C) if d == roll else f"  {d} steps"
            marker = clr("  ← GO HERE", G, B) if r == best_room else ""
            print(f"  [{i+1}] {r}{passage_str}{marker}")
        print()

        if self.current_room:
            raw = input(clr("  Room (0/Enter=stay, number, or shortcut): ", B)).strip()
        else:
            raw = input(clr("  Room (number/shortcut, or Enter=stay in corridor): ", B)).strip()

        if raw and raw != "0":
            try:
                chosen = reachable[int(raw)-1][0]
            except (ValueError, IndexError):
                resolved = self._resolve(raw, ROOMS)
                chosen = resolved if resolved and any(r == resolved for r, _ in reachable) else None
            if chosen:
                self.current_room = chosen
                self.my_tile      = get_room_display_tile(chosen) or self.my_tile
                self.player_rooms[self.my_name] = chosen
                print(clr(f"  → {chosen}", G))
            else:
                print(clr(f"  Not found among reachable rooms.", R))
                if not self.current_room:
                    self._advance_turn()
                    return
        else:
            if self.current_room:
                print(clr(f"  Staying in {self.current_room}.", G))
            else:
                print(clr("  In corridor — no suggestion this turn.", D))
                self._advance_turn()
                return

        if not self.current_room:
            self._advance_turn()
            return

        # ── Advice — compact one-liner ────────────────────────────────────────
        best_target = self._best_target(best_s, best_w, self.current_room)
        pr = conf.get(self.current_room, 0.5)
        sol = self.solution

        print()
        if sol["suspect"] and sol["weapon"] and sol["room"]:
            print(clr(f"  ★ ACCUSE: {sol['suspect']} | {sol['weapon']} | {sol['room']}", G, B))
        else:
            s_str = (clr(best_s, B) + clr(f" {ps*100:.0f}%", D)) if best_s else clr("?", D)
            w_str = (clr(best_w, B) + clr(f" {pw*100:.0f}%", D)) if best_w else clr("?", D)
            r_str  = clr(self.current_room, B) + clr(f" {pr*100:.0f}%", D)
            t_str  = clr(best_target, G, B) if best_target else clr("anyone", D)
            print(clr("  ASK ", C) + f"{s_str} / {w_str} / {r_str}  → {t_str}")
            held = [c for c in [best_s, best_w] if c and c in self.hand]
            if held:
                print(clr(f"  (You hold {', '.join(held)} — they must show the other)", D))

        # ── Log the suggestion ────────────────────────────────────────────────
        suspect = best_s
        weapon  = best_w
        room    = self.current_room
        asked   = best_target

        print()
        print(clr(f"  Pre-fill: {suspect} / {weapon} / {room}  → ask {asked}", D))
        raw = input(clr("  Did they show? (y/n / c=change / ?=expand): ", B)).strip().lower()

        if raw == "?":
            # Inline expand — no clear
            print()
            self._print_full_confidence(conf, sol)
            print()
            raw = input(clr("  Did they show? (y/n/c=change): ", B)).strip().lower()

        if raw == "c":
            # Manual override — stays on same screen
            print()
            self._print_shortcut_ref()
            print()
            suspect = self._prompt_card(clr("  Suspect → ", B), SUSPECTS)
            weapon  = self._prompt_card(clr("  Weapon  → ", B), WEAPONS)
            # room stays locked to current room
            candidates = [p for p in self.players
                          if p != self.my_name and p not in self.eliminated]
            for i, p in enumerate(candidates):
                print(f"  {clr(i+1, D)} {p}")
            asked = None
            while asked is None:
                raw2 = input(clr("  Who did you ask → ", B)).strip()
                asked = self._resolve_player(raw2, candidates)
                if not asked: print(clr("  Not found.", R))
            print(clr(f"  → asking {asked}: {suspect} / {weapon} / {room}", G))
            raw = input(clr("  Did they show? (y/n): ", B)).strip().lower()

        showed = raw in ("y", "yes")

        for card in [suspect, weapon, room]:
            if asked:
                self.ask_counts[asked][card] += 1

        if asked:
            if not showed:
                for card in [suspect, weapon, room]:
                    self._set_with_trail(card, asked, HASNT,
                        f"Passed on Q#{len(self.log)+1} ({suspect}/{weapon}/{room})")
                print(clr(f"  {asked} passed.", D))
            else:
                while True:
                    try:
                        shown_card = [suspect, weapon, room][
                            int(input(clr(
                                f"  Which? 1={suspect}  2={weapon}  3={room}  → ", B
                            )).strip()) - 1
                        ]
                        break
                    except (ValueError, IndexError):
                        pass
                self._set_with_trail(shown_card, asked, HAS,
                    f"{asked} showed it when asked {suspect}/{weapon}/{room}")
                print(clr(f"  ✓ {asked} has {shown_card}.", G))

        self.log.append({
            "turn": self.trail.turn, "suggester": self.my_name,
            "suspect": suspect, "weapon": weapon, "room": room,
            "asked": asked, "showed": showed
        })
        self._infer()
        self._print_solution_inline()
        self._advance_turn()

    def _print_full_confidence(self, conf, sol):
        """Inline confidence breakdown — called when user types ? during their turn."""
        print(clr("  ── ENVELOPE CONFIDENCE ────────────────────────────────", C))
        for cat_label, cat_key, cards in [
            ("SUSPECTS", "suspect", SUSPECTS),
            ("WEAPONS",  "weapon",  WEAPONS),
            ("ROOMS",    "room",    ROOMS),
        ]:
            solved = sol[cat_key]
            if solved:
                print(clr(f"  {cat_label}: {solved} ✓", G, B)); continue
            unknowns = [c for c in cards
                        if c not in self.shown_to_table
                        and not any(self.grid[c][p] == HAS for p in self.players)]
            if not unknowns:
                print(clr(f"  {cat_label}: all accounted for", D)); continue
            print(clr(f"  {cat_label}:", B))
            for card in sorted(unknowns, key=lambda c: conf[c], reverse=True):
                p = conf[card]
                pct = "100%" if p >= 1.0 else f"{p*100:.0f}%"
                cross = self._cross_suggestion_flag(card)
                flag = clr(f" ⚑{cross}x", R) if cross >= 2 else ""
                print(f"    {card:<22} {pct_bar(p, 8)}  {clr(pct, G if p>=1.0 else B)}{flag}")

    # ─────────────────────────────────────────────────────────────────────────
    # LOG OTHER PLAYER'S QUESTION — single screen, no intermediate clears
    # ─────────────────────────────────────────────────────────────────────────
    def log_other_suggestion(self, suggester):
        clear()
        print(clr(f"─── {suggester.upper()}'S TURN ─────────────────────────────────────", C, B))
        print()
        self._print_shortcut_ref()
        print()

        candidates = [p for p in self.players if p != suggester]
        plist = "  Players: " + "  ".join(
            clr(f"{i+1}", D) + f"={p[:10]}" + (clr("(out)", D) if p in self.eliminated else "")
            for i, p in enumerate(candidates)
        )
        print(plist)
        print()

        # ── Who did they ask? — supports fast entry ───────────────────────────
        asked = suspect = weapon = room = None

        while asked is None:
            raw = input(clr(
                f"  Who did {suggester} ask?  (or full line: player suspect weapon room y/n) → ", B
            )).strip()

            parts = raw.split()
            if len(parts) >= 4:
                # Fast-entry attempt: parse all fields at once
                _asked   = self._resolve_player(parts[0], candidates)
                _suspect = self._resolve(parts[1], SUSPECTS)
                _weapon  = self._resolve(parts[2], WEAPONS)
                _room    = self._resolve(parts[3], ROOMS)
                failed   = []
                if not _asked:   failed.append(f"player '{parts[0]}'")
                if not _suspect: failed.append(f"suspect '{parts[1]}'")
                if not _weapon:  failed.append(f"weapon '{parts[2]}'")
                if not _room:    failed.append(f"room '{parts[3]}'")

                if not failed:
                    asked, suspect, weapon, room = _asked, _suspect, _weapon, _room
                    self.player_rooms[suggester] = room
                    print(clr(f"  → {asked}  |  {suspect} / {weapon} / {room}", G))
                    # showed token might be in parts[4]
                    showed_token = parts[4].lower() if len(parts) > 4 else None
                    if showed_token in ("y", "yes", "n", "no"):
                        showed_raw = showed_token
                    else:
                        showed_raw = input(clr(f"  Did {asked} show? (y/n) → ", B)).strip().lower()
                    showed = showed_raw in ("y", "yes")
                    for card in [suspect, weapon, room]:
                        if asked != self.my_name:
                            self.ask_counts[asked][card] += 1
                    self._apply_showed(asked, suspect, weapon, room, showed, suggester)
                    self.log.append({
                        "turn": self.trail.turn, "suggester": suggester,
                        "suspect": suspect, "weapon": weapon, "room": room,
                        "asked": asked, "showed": showed
                    })
                    self._infer()
                    self._print_solution_inline()
                    self._advance_turn()
                    return
                else:
                    print(clr(f"  Couldn't parse: {', '.join(failed)}", R))
                    # Fall through — try treating first token as player name only
                    parts = [parts[0]]

            # Single token — treat as player name
            token = parts[0] if parts else ""
            asked = self._resolve_player(token, candidates)
            if not asked:
                print(clr("  Not found. Enter number or name.", R))

        # ── Sequential prompts on same screen (no clear) ──────────────────────
        suspect = self._prompt_card(clr("  Suspect → ", B), SUSPECTS)
        weapon  = self._prompt_card(clr("  Weapon  → ", B), WEAPONS)
        room    = self._prompt_card(clr("  Room    → ", B), ROOMS)
        self.player_rooms[suggester] = room

        for card in [suspect, weapon, room]:
            if asked != self.my_name:
                self.ask_counts[asked][card] += 1

        showed = input(clr(f"  Did {asked} show? (y/n) → ", B)).strip().lower() in ("y", "yes")

        self._apply_showed(asked, suspect, weapon, room, showed, suggester)
        self.log.append({
            "turn": self.trail.turn, "suggester": suggester,
            "suspect": suspect, "weapon": weapon, "room": room,
            "asked": asked, "showed": showed
        })
        self._infer()
        self._print_solution_inline()
        self._advance_turn()

    def _apply_showed(self, asked, suspect, weapon, room, showed, suggester):
        """Apply the show/pass result — shared by fast and sequential entry."""
        if not showed:
            if asked != self.my_name:
                for card in [suspect, weapon, room]:
                    self._set_with_trail(card, asked, HASNT,
                        f"Passed when {suggester} asked {suspect}/{weapon}/{room}")
            print(clr(f"  {asked} passed.", D))
        else:
            if asked == self.my_name:
                print(clr("  (You showed — no new info.)", D))
            else:
                group = frozenset([suspect, weapon, room])
                for card in [suspect, weapon, room]:
                    if self.grid[card][asked] != HASNT:
                        self.notes[card][asked].append(group)
                unknowns = [c for c in [suspect, weapon, room]
                            if self.grid[c][asked] == UNK]
                if len(unknowns) == 1:
                    print(clr(f"  → Must be {unknowns[0]}.", G))
                else:
                    print(clr(f"  Noted: {asked} has one of {suspect} / {weapon} / {room}.", D))

    # ─────────────────────────────────────────────────────────────────────────
    # CLUE CARD — compact list, no description wall
    # ─────────────────────────────────────────────────────────────────────────
    def log_clue_card(self, my_turn=False):
        clear()
        print(clr("─── CLUE CARD ──────────────────────────────────────────", C, B))
        print()

        # Compact 2-column list — names only
        for i, card in enumerate(CLUE_CARDS):
            played = clr("* ", R) if card["name"] in self.played_clue_cards else "  "
            num    = clr(f"{i+1:>2}", B)
            name   = card["name"]
            entry  = f"  {played}{num} {name:<26}"
            print(entry, end="\n" if (i % 2 == 1) else "")
        if len(CLUE_CARDS) % 2 != 0:
            print()
        print()
        if self.played_clue_cards:
            print(clr("  (* = played this game)", D))
            print()

        while True:
            try:
                card = CLUE_CARDS[int(input("  → ").strip())-1]; break
            except (ValueError, IndexError):
                print(clr("  Invalid.", R))

        self.played_clue_cards.append(card["name"])
        print()
        print(clr(f"  {card['name']}", B, G))
        print(clr(f"  {card['desc']}", D))
        print()
        advice = get_clue_card_advice(card["name"], self)
        print(clr("  → ", C) + advice)
        print()

        if input(clr("  Log revealed cards? (y/n) → ", B)).strip().lower() in ("y", "yes"):
            cands = self._list_players_inline()
            print()
            while True:
                card_raw = input("  Card (blank to stop): ").strip()
                if not card_raw: break
                matched = self._pick_card_silent(card_raw)
                if not matched:
                    print(clr("  Not found.", R)); continue
                try:
                    holder = cands[int(input(clr(f"  Who showed {matched}? → ", B)).strip())-1]
                    self._set_with_trail(matched, holder, HAS,
                        f"Revealed by clue card '{card['name']}'")
                    for p in self.players:
                        if p != holder:
                            self._set_with_trail(matched, p, HASNT,
                                f"Only {holder} revealed {matched} via clue card")
                    print(clr(f"  ✓ {holder} has {matched}.", G))
                except (ValueError, IndexError):
                    print(clr("  Invalid.", R))
            self._infer()
            self._print_solution_inline()

    # ─────────────────────────────────────────────────────────────────────────
    # INFERENCE TRAIL VIEWER
    # ─────────────────────────────────────────────────────────────────────────
    def view_inference_trail(self):
        while True:
            clear()
            print(clr("─── INFERENCE TRAIL ───────────────────────────────────", C, B))
            print()
            print(f"  {clr('1', B)} By card  "
                  f"{clr('2', B)} By player  "
                  f"{clr('3', B)} All  "
                  f"{clr('4', B)} Cross-suggest  "
                  f"{clr('5', B)} Back")
            print()
            c = input("  → ").strip()
            if c == "1":   self._trail_by_card()
            elif c == "2": self._trail_by_player()
            elif c == "3": self._trail_all()
            elif c == "4": self._trail_cross_suggestion()
            elif c == "5": break

    def _trail_all(self):
        clear()
        print(clr("─── ALL INFERENCES (newest first) ─────────────────────", C, B))
        print()
        entries = list(reversed(self.trail.all_entries()))
        if not entries:
            print(clr("  No inferences yet.", D))
        for e in entries:
            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
            print(f"  T{e['turn']}  {sym}  {e['player']:12} {e['card']:22}")
            print(clr(f"        → {e['reason']}", D))
        print()
        input(clr("Press Enter...", D))

    def _trail_by_card(self):
        clear()
        print(clr("Which card?", B))
        for i, card in enumerate(ALL_CARDS):
            count = len(self.trail.for_card(card))
            if count:
                print(f"  {clr(i+1, B)}  {card}  {clr(f'({count})', D)}")
            else:
                print(clr(f"  {i+1}  {card}", D))
        print()
        raw = input("  → ").strip()
        try:
            card = ALL_CARDS[int(raw)-1]
        except (ValueError, IndexError):
            return
        clear()
        print(clr(f"─── INFERENCES: {card} ─────────────────────────────────", C, B))
        print()
        entries = self.trail.for_card(card)
        if not entries:
            print(clr("  No inferences for this card yet.", D))
        for e in entries:
            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
            print(f"  T{e['turn']}  {sym}  {e['player']:12}")
            print(clr(f"        → {e['reason']}", D))
        print()
        input(clr("Press Enter...", D))

    def _trail_by_player(self):
        clear()
        print(clr("Which player?", B))
        candidates = self._list_players_inline()
        raw = input("  → ").strip()
        try:
            player = candidates[int(raw)-1]
        except (ValueError, IndexError):
            return
        clear()
        print(clr(f"─── INFERENCES: {player} ──────────────────────────────────", C, B))
        print()
        entries = self.trail.for_player(player)
        if not entries:
            print(clr("  No inferences for this player yet.", D))
        for e in entries:
            sym = clr("✓ HAS  ", G) if e["result"] == HAS else clr("✗ HASNT", D)
            print(f"  T{e['turn']}  {sym}  {e['card']:22}")
            print(clr(f"        → {e['reason']}", D))
        print()
        input(clr("Press Enter...", D))

    def _trail_cross_suggestion(self):
        clear()
        print(clr("─── CROSS-SUGGESTION FLAGS ────────────────────────────", C, B))
        print()
        found = False
        for player, card_counts in self.ask_counts.items():
            for card, count in card_counts.items():
                if count >= 2 and self.grid[card][player] == UNK:
                    found = True
                    print(f"  {clr(player, B)} asked about {clr(card, B)} {clr(str(count)+'x', R)}")
                    print(clr(f"    → Likely does NOT hold {card}", D))
        if not found:
            print(clr("  No cross-suggestion flags yet.", D))
        print()
        input(clr("Press Enter...", D))

    # ─────────────────────────────────────────────────────────────────────────
    # ELIMINATE PLAYER
    # ─────────────────────────────────────────────────────────────────────────
    def eliminate_player(self):
        clear()
        print(clr("─── ELIMINATE PLAYER ──────────────────────────────────", C, B))
        print()
        print(clr("Who made a false accusation and is out?", B))
        active = [p for p in self.players if p != self.my_name and p not in self.eliminated]
        for i, p in enumerate(active):
            print(f"  {clr(i+1, B)}  {p}")
        raw = input("  → ").strip()
        try:
            loser = active[int(raw)-1]
            for card in ALL_CARDS:
                if self.grid[card][loser] == UNK:
                    self._set_with_trail(card, loser, HASNT,
                        f"{loser} made a false accusation and is eliminated")
            self.eliminated.add(loser)
            self._infer()
            print(clr(f"  {loser} eliminated.", D))
            self._print_solution_inline()
            if self.players[self.turn_idx] == loser:
                self._advance_turn()
        except (ValueError, IndexError):
            print(clr("  Invalid.", R))

    # ─────────────────────────────────────────────────────────────────────────
    # INFERENCE ENGINE — unchanged
    # ─────────────────────────────────────────────────────────────────────────
    def _set_with_trail(self, card, player, status, reason):
        if player == "ALL":
            for p in self.players:
                if self.grid[card][p] not in (HAS, HASNT):
                    self.grid[card][p] = status
                    self.trail.add(card, p, status, reason)
            return
        if self.grid[card][player] in (HAS, HASNT):
            return
        self.grid[card][player] = status
        self.trail.add(card, player, status, reason)

    def _set(self, card, player, status):
        self._set_with_trail(card, player, status, "Direct observation")

    def _infer(self):
        changed = True
        while changed:
            changed  = self._infer_one_holder()
            changed |= self._infer_full_hand()
            changed |= self._infer_notation_groups()
            changed |= self._infer_notation_intersection()
            changed |= self._infer_solution()

    # Lookup: card → category key ("suspect"/"weapon"/"room")
    _CARD_CAT = {c: k for k, cards in [
        ("suspect", SUSPECTS), ("weapon", WEAPONS), ("room", ROOMS)
    ] for c in cards}

    def _infer_one_holder(self):
        changed = False
        solution_cards = set(v for v in self.solution.values() if v)
        for card in ALL_CARDS:
            if card in self.shown_to_table: continue
            if card in solution_cards: continue
            holders = [p for p in self.players if self.grid[card][p] == HAS]
            if holders:
                for p in self.players:
                    if p not in holders and self.grid[card][p] == UNK:
                        self._set_with_trail(card, p, HASNT,
                            f"{holders[0]} confirmed has {card}")
                        changed = True
            else:
                possible = [p for p in self.players if self.grid[card][p] != HASNT]
                if len(possible) == 1:
                    # Only conclude this player HAS the card if we already know what the
                    # envelope card is for this category (and it's a different card).
                    # Otherwise the card could be in the envelope — not in anyone's hand.
                    cat = self._CARD_CAT.get(card)
                    envelope_solved = cat and self.solution.get(cat) is not None
                    if envelope_solved and card not in solution_cards:
                        self._set_with_trail(card, possible[0], HAS,
                            f"Only possible holder of {card} after elimination")
                        changed = True
        return changed

    def _infer_full_hand(self):
        changed = False
        for p in self.players:
            size      = self.hand_sizes.get(p, 0)
            confirmed = [c for c in ALL_CARDS if self.grid[c][p] == HAS]
            if size > 0 and len(confirmed) >= size:
                for card in ALL_CARDS:
                    if self.grid[card][p] == UNK:
                        self._set_with_trail(card, p, HASNT,
                            f"{p}'s hand is full ({size} confirmed cards)")
                        changed = True
        return changed

    def _infer_notation_groups(self):
        changed = False
        for card in ALL_CARDS:
            for p in self.players:
                new_notes = []
                for group in self.notes[card][p]:
                    remaining = [c for c in group if self.grid[c][p] != HASNT]
                    if len(remaining) == 1 and self.grid[remaining[0]][p] == UNK:
                        sol_cards = set(v for v in self.solution.values() if v)
                        if remaining[0] not in sol_cards:
                            others = [c for c in group if c != remaining[0]]
                            reason = (f"Notation group: {p} has one of "
                                      f"{'/'.join(group)}, and "
                                      f"{'/'.join(others)} are eliminated → must have {remaining[0]}")
                            self._set_with_trail(remaining[0], p, HAS, reason)
                            changed = True
                    elif len(remaining) > 1:
                        new_notes.append(group)
                self.notes[card][p] = new_notes
        return changed

    def _infer_notation_intersection(self):
        changed = False
        for p in self.players:
            seen = set()
            all_groups = []
            for card in ALL_CARDS:
                for group in self.notes[card][p]:
                    if group not in seen:
                        seen.add(group)
                        all_groups.append(group)
            for i in range(len(all_groups)):
                for j in range(i+1, len(all_groups)):
                    g1, g2 = all_groups[i], all_groups[j]
                    shared = g1 & g2
                    if len(shared) == 1:
                        shared_card = list(shared)[0]
                        g1_others = [c for c in g1 if c != shared_card and self.grid[c][p] != HASNT]
                        g2_others = [c for c in g2 if c != shared_card and self.grid[c][p] != HASNT]
                        sol_cards = set(v for v in self.solution.values() if v)
                        if not g1_others and not g2_others and self.grid[shared_card][p] == UNK:
                            if shared_card not in sol_cards:
                                reason = (f"Notation intersection: {p} has one of {set(g1)} "
                                          f"AND one of {set(g2)} — only {shared_card} satisfies both")
                                self._set_with_trail(shared_card, p, HAS, reason)
                                changed = True
        return changed

    def _infer_cross_suggestion(self):
        changed = False
        for player, card_counts in self.ask_counts.items():
            for card, count in card_counts.items():
                if count >= 2 and self.grid[card][player] == UNK:
                    reason = (f"Cross-suggestion: {player} was asked about {card} "
                              f"{count} times without confirming — almost certainly doesn't hold it")
                    self._set_with_trail(card, player, HASNT, reason)
                    changed = True
        return changed

    def _infer_solution(self):
        changed = False
        for cat_key, cards in [("suspect", SUSPECTS), ("weapon", WEAPONS), ("room", ROOMS)]:
            if self.solution[cat_key]: continue
            for card in cards:
                if card in self.shown_to_table: continue
                if all(self.grid[card][p] == HASNT for p in self.players):
                    self.solution[cat_key] = card
                    self.trail.add(card, "ENVELOPE", HAS,
                        f"All players confirmed as not holding {card} → must be in envelope")
                    changed = True
        return changed

    # ─────────────────────────────────────────────────────────────────────────
    # CONFIDENCE — unchanged
    # ─────────────────────────────────────────────────────────────────────────
    def _confidence(self):
        conf = {}
        for cat_key, cards in [("suspect", SUSPECTS), ("weapon", WEAPONS), ("room", ROOMS)]:
            solved = self.solution[cat_key]
            if solved:
                for card in cards:
                    conf[card] = 1.0 if card == solved else 0.0
                continue

            impossible = set(self.shown_to_table)
            impossible |= {c for c in cards if any(self.grid[c][p] == HAS for p in self.players)}
            possible = [c for c in cards if c not in impossible]

            if not possible:
                for card in cards: conf[card] = 0.0
                continue

            weights = {}
            for card in possible:
                unk_holders = sum(1 for p in self.players if self.grid[card][p] == UNK)
                cross_count = max(self.ask_counts[p][card]
                                  for p in self.players if p != self.my_name) \
                              if any(self.ask_counts[p][card] for p in self.players) else 0
                cross_boost = 1.0 + (cross_count * 0.15)
                if unk_holders == 0:
                    weights[card] = float('inf')
                else:
                    weights[card] = (1.0 / unk_holders) * cross_boost

            inf_cards    = [c for c, w in weights.items() if w == float('inf')]
            finite_w     = {c: w for c, w in weights.items() if w != float('inf')}
            total_finite = sum(finite_w.values())

            for card in cards:
                if card in impossible:
                    conf[card] = 0.0
                elif card in inf_cards:
                    conf[card] = 1.0
                elif total_finite == 0:
                    conf[card] = 1.0 / len(possible)
                else:
                    conf[card] = weights[card] / (total_finite + len(inf_cards))

        return conf

    def _cross_suggestion_flag(self, card):
        counts = [self.ask_counts[p][card]
                  for p in self.players if p != self.my_name]
        return max(counts) if counts else 0

    def _best_in(self, category, cards, conf):
        sol = self.solution[category]
        if sol: return sol, 1.0
        candidates = [(c, conf[c]) for c in cards
                      if c not in self.shown_to_table
                      and not any(self.grid[c][p] == HAS for p in self.players)]
        if not candidates: return None, 0.0
        return max(candidates, key=lambda x: x[1])

    def _best_target(self, card_s, card_w, card_r):
        cards = [c for c in [card_s, card_w, card_r] if c]
        if not cards: return None
        opponents = [p for p in self.players
                     if p != self.my_name and p not in self.eliminated]
        if not opponents: return None

        def score(p):
            unk_score       = sum(1 for c in cards if self.grid[c][p] == UNK)
            already_shown   = any(self.grid[c][p] == HAS and c in cards for c in cards)
            already_penalty = -2 if already_shown else 0
            recent_asks     = sum(1 for e in self.log[-6:] if e.get("suggester") == p)
            close_penalty   = -1 if recent_asks <= 1 else 0
            return unk_score + already_penalty + close_penalty

        return max(opponents, key=score)

    def _stay_room_advice(self, room):
        conf = self._confidence()
        if self.solution.get("room") == room:
            return f"{room} is the solution room — stay!"
        room_prob = conf.get(room, 0.0)
        if room_prob >= 0.5:
            return f"{room_prob*100:.0f}% envelope chance — worth staying."
        unknown_rooms = [r for r in ROOMS
                         if r != room
                         and not any(self.grid[r][p] == HAS for p in self.players)
                         and r not in self.shown_to_table
                         and self.solution.get("room") != r]
        if not unknown_rooms:
            return "All other rooms accounted for — stay."
        return None

    # ─────────────────────────────────────────────────────────────────────────
    # DISPLAY
    # ─────────────────────────────────────────────────────────────────────────
    def _print_board(self):
        conf = self._confidence()
        pw   = max(max(len(p) for p in self.players) + 1, 6)
        row  = f"  {'':22}"
        for p in self.players:
            label = p[:pw-1]
            if p == self.players[self.turn_idx]:
                row += clr(f"{label:<{pw}}", G, B)
            elif p in self.eliminated:
                row += clr(f"{label:<{pw}}", D)
            else:
                row += f"{label:<{pw}}"
        print(clr(row, B))
        print(clr("  " + "─" * (22 + pw * len(self.players) + 16), D))

        for cat, cards in [("SUSPECTS", SUSPECTS), ("WEAPONS", WEAPONS), ("ROOMS", ROOMS)]:
            print(clr(f"  {cat}", C, D))
            for card in cards:
                is_sol   = card in self.solution.values()
                is_shown = card in self.shown_to_table
                row = f"  {card:<22}"
                for p in self.players:
                    status = self.grid[card][p]
                    cell = (clr(" ✓ ", G) if status == HAS
                            else clr(" ✗ ", D) if status == HASNT
                            else clr(" ~ ", B) if self.notes[card][p]
                            else " ? ")
                    row += f"{cell:<{pw}}"
                if is_sol:
                    row += clr("  ◄ SOLUTION", R, B)
                elif is_shown:
                    row += clr("  ◄ TABLE", C, D)
                else:
                    p_val = conf.get(card, 0.0)
                    if p_val > 0.01:
                        cross = self._cross_suggestion_flag(card)
                        flag  = clr(" ⚑", R) if cross >= 2 else ""
                        row  += f"  {pct_bar(p_val, 6)} {clr(f'{p_val*100:.0f}%', B)}{flag}"
                print(row)
            print()

    def _print_solution_line(self):
        sol = self.solution
        parts = []
        for key in ("suspect", "weapon", "room"):
            val = sol[key]
            parts.append(clr(val, G, B) if val else clr("?", D))
        print(clr("  ENVELOPE: ", B) + " | ".join(parts))

    def _print_solution_inline(self):
        sol = self.solution
        if any(sol.values()):
            parts = []
            for key in ("suspect", "weapon", "room"):
                val = sol[key]
                parts.append(clr(val, G) if val else clr("?", D))
            print(clr("  SOLVED: ", B) + " | ".join(parts))

    def view_board(self):
        clear()
        self._print_board()
        self._print_solution_line()
        print()
        input(clr("Press Enter...", D))

    def _show_movement_map(self, reachable_tiles: set, reachable_rooms: list, best_room=None) -> None:
        """Show the board: all reachable squares blue, suggested destination green."""
        # Blue = every reachable corridor/door tile + interior tiles of every reachable room
        blue_tiles: set = set(reachable_tiles)
        for room_name, _ in reachable_rooms:
            blue_tiles |= get_room_all_tiles(room_name)
        # Also colour the player's current room blue (they're already there)
        if self.current_room:
            blue_tiles |= get_room_all_tiles(self.current_room)

        green_tiles = get_room_all_tiles(best_room) if best_room else set()
        # Green overrides blue for the target room — remove target tiles from blue
        blue_tiles -= green_tiles

        map_name = _CHAR_NAME_TO_MAP.get(self.my_character) if self.my_character else None
        char_positions: dict = {}
        if map_name:
            anchor = (get_room_display_tile(self.current_room)
                      if self.current_room else self.my_tile)
            if anchor:
                char_positions[map_name] = anchor

        show_map_highlighted(char_positions, blue_tiles, green_tiles)
        loc = self.current_room or "corridor"
        print(clr(f"  You are in:  {loc}", B))
        if best_room:
            print(clr(f"  → Go to:     {best_room}", G, B))
        print()

    def _show_map_view(self) -> None:
        """Show the physical board map; press Enter to return."""
        clear()
        conf = self._confidence()
        sol  = self.solution

        blue_tiles  = get_room_all_tiles(self.current_room) if self.current_room else set()

        unknown = [r for r in ROOMS
                   if not any(self.grid[r][p] == HAS for p in self.players)
                   and r not in self.shown_to_table]
        if sol.get("room"):
            best_room = sol["room"]
        elif unknown:
            best_room = max(unknown, key=lambda r: conf.get(r, 0))
        else:
            best_room = None
        green_tiles = get_room_all_tiles(best_room) if best_room else set()

        char_positions: dict = {}
        if self.current_room and self.my_character:
            map_name = _CHAR_NAME_TO_MAP.get(self.my_character)
            if map_name:
                tile = get_room_display_tile(self.current_room)
                if tile:
                    char_positions[map_name] = tile

        show_map_highlighted(char_positions, blue_tiles, green_tiles)
        if self.current_room:
            print(clr(f"  You are in:  {self.current_room}", B))
        else:
            print(clr("  You are in:  corridor", D))
        if best_room:
            print(clr(f"  → Go to:     {best_room}", G, B))
        print()
        input(clr("  Press Enter...", D))

    def view_log(self):
        clear()
        print(clr("─── GAME LOG ───────────────────────────────────────────", C, B))
        print()
        if not self.log:
            print(clr("  No entries yet.", D))
        for entry in self.log:
            showed_str = clr("showed", G) if entry["showed"] else clr("passed", D)
            print(f"  T{entry['turn']}  {entry['suggester']:12} asked "
                  f"{entry['asked'] or '?':12} → {showed_str}")
            print(clr(f"       {entry['suspect']} / {entry['weapon']} / {entry['room']}", D))
        print()
        input(clr("Press Enter...", D))

    # ─────────────────────────────────────────────────────────────────────────
    # HELPERS
    # ─────────────────────────────────────────────────────────────────────────
    def _resolve(self, raw, options):
        """Resolve raw input to one of options via shortcuts, numbers, or partial match."""
        raw_s = raw.strip().lower()
        if not raw_s: return None
        if raw_s in SHORTCUTS:
            full = SHORTCUTS[raw_s]
            if full in options: return full
        for opt in options:
            if opt.lower() == raw_s: return opt
        try:
            idx = int(raw_s) - 1
            if 0 <= idx < len(options): return options[idx]
        except ValueError:
            pass
        matches = [o for o in options if raw_s in o.lower()]
        if len(matches) == 1: return matches[0]
        return None

    def _resolve_player(self, raw, players):
        """Resolve raw input to a player by number, partial name, or first letters."""
        raw_s = raw.strip().lower()
        if not raw_s: return None
        try:
            idx = int(raw_s) - 1
            if 0 <= idx < len(players): return players[idx]
        except ValueError:
            pass
        for p in players:
            if p.lower() == raw_s: return p
        matches = [p for p in players if raw_s in p.lower()]
        if len(matches) == 1: return matches[0]
        matches = [p for p in players if p.lower().startswith(raw_s)]
        if len(matches) == 1: return matches[0]
        return None

    def _prompt_card(self, prompt, options):
        """Inline card prompt with shortcut/number/partial support."""
        while True:
            raw = input(prompt).strip()
            result = self._resolve(raw, options)
            if result: return result
            print(clr(f"  Not found: '{raw}'. Use shortcut (sc/mu/etc) or number.", R))

    def _print_shortcut_ref(self):
        print(clr("  sc=Scarlett  mu=Mustard  wh=White   gr=Green   pe=Peacock  pl=Plum", D))
        print(clr("  ca=Candlstk  kn=Knife    le=LeadP   re=Revolvr  ro=Rope    wr=Wrench", D))
        print(clr("  ki=Kitchen   ba=Ballroom  co=Conserv  bi=Billiard  li=Library", D))
        print(clr("  st=Study     ha=Hall      lo=Lounge   di=Dining", D))

    def _input_int(self, prompt, lo, hi):
        while True:
            try:
                v = int(input(prompt).strip())
                if lo <= v <= hi: return v
                print(clr(f"  Pick {lo}–{hi}.", R))
            except ValueError:
                print(clr("  Enter a number.", R))

    def _show_all_cards(self):
        for cat, cards in [("Suspects", SUSPECTS), ("Weapons", WEAPONS), ("Rooms", ROOMS)]:
            print(clr(f"  {cat}:", C))
            for i, card in enumerate(cards):
                print(f"    {clr(i+1, D)}  {card}")

    def _pick_card(self, prompt):
        while True:
            raw = input(prompt).strip()
            matched = self._pick_card_silent(raw)
            if matched: return matched
            print(clr("  Not found. Try again.", R))

    def _pick_card_silent(self, raw):
        return self._resolve(raw, ALL_CARDS)

    def _pick_from(self, prompt, options):
        print(clr(f"{prompt}", B))
        for i, opt in enumerate(options):
            print(f"  {clr(i+1, B)}  {opt}")
        while True:
            raw = input("  → ").strip()
            result = self._resolve(raw, options)
            if result: return result
            print(clr("  Invalid.", R))

    def _list_players(self, exclude=None):
        players = [p for p in self.players if p != exclude]
        for i, p in enumerate(players):
            tag = clr(" (eliminated)", D) if p in self.eliminated else ""
            print(f"  {clr(i+1, B)}  {p}{tag}")
        return players

    def _list_players_inline(self, exclude=None):
        players = [p for p in self.players if p != exclude]
        for i, p in enumerate(players):
            tag = clr(" (out)", D) if p in self.eliminated else ""
            print(f"  {clr(i+1, B)}  {p}{tag}")
        return players

    # ─────────────────────────────────────────────────────────────────────────
    # CORRIDOR PATHFINDING (Task 5 / 4E)
    # ─────────────────────────────────────────────────────────────────────────
    def _best_corridor_tile(self, current_tile: tuple, roll: int,
                            target_room: str) -> tuple:
        """
        Return (best_tile, remaining_dist_from_best_tile).
        Uses bfs_reachable to enumerate tiles reachable in `roll` steps, then
        picks the corridor tile that minimises remaining distance to target_room.
        """
        from collections import deque as _deque

        if target_room not in _MAP_ROOMS_DATA:
            return current_tile, 999

        doors = {d.tile for d in _MAP_ROOMS_DATA[target_room].doors}

        # All corridor/door tiles reachable within `roll` steps from current_tile
        r_tiles, _ = bfs_reachable(start_tile=current_tile, steps=roll)

        if not r_tiles:
            return current_tile, 999

        def _corridor_dist(start: tuple) -> int:
            """BFS distance from start to nearest door of target_room."""
            if start in doors:
                return 0
            visited = {start}
            q: _deque = _deque([(start, 0)])
            while q:
                tile, d = q.popleft()
                if tile in doors:
                    return d
                col, row = tile
                for dc, dr in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                    nb = (col + dc, row + dr)
                    if not is_void(nb) and get_room_at(nb) is None and nb not in visited:
                        visited.add(nb)
                        q.append((nb, d + 1))
            return 9999

        # Among all reachable corridor tiles, pick the one closest to target room
        best_tile = current_tile
        best_dist = _corridor_dist(current_tile)
        for tile in r_tiles:
            if get_room_at(tile) is not None:
                continue  # skip room tiles
            d = _corridor_dist(tile)
            if d < best_dist:
                best_dist = d
                best_tile = tile

        return best_tile, best_dist


# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    game = CluePlayer()
    game.setup()
    game.play()
