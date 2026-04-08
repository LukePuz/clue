#!/usr/bin/env python3
"""
Clue Player Engine — v2.0

Subclasses CluePlayer from clue_player.py and overrides specific methods:
  - _confidence       : Hand-size-weighted probability (3A)
  - _infer            : + pigeonhole (3B) + global set completion (3C)
  - _best_target      : Information-gain estimate with anti-redundancy (3D/3E)

All UI, trail, logging, display, and board code is inherited unchanged.
"""

MODEL_VERSION = "2.0"

import math
from collections import deque, defaultdict

from clue_player import (
    CluePlayer,
    SUSPECTS, WEAPONS, ROOMS, ALL_CARDS,
    HAS, HASNT, UNK,
)


class CluePlayerV2(CluePlayer):
    """Improved inference + strategy engine (v2.0)."""

    def __init__(self):
        super().__init__()
        # 3E — Anti-redundancy: track (asked_player, card) pairs from recent asks
        self.ask_history: deque = deque(maxlen=20)

    # ─────────────────────────────────────────────────────────────────────────
    # 3A — Hand-size-weighted probability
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
                for card in cards:
                    conf[card] = 0.0
                continue

            # For each possible card, compute P(card in envelope)
            # proportional to 1 / (sum_of_player_pulls + 1)
            # where pull(p) = max(0, hand_size(p) - confirmed_has(p))
            # and envelope gets pull = 1
            hand_rem = {
                p: max(0, self.hand_sizes.get(p, 0) -
                       sum(1 for c in ALL_CARDS if self.grid[c][p] == HAS))
                for p in self.players
            }
            weights = {}
            for card in possible:
                player_pulls = sum(
                    hand_rem[p]
                    for p in self.players
                    if self.grid[card][p] != HASNT
                )
                # envelope gets pull 1 (it holds exactly 1 per category)
                total_pull = player_pulls + 1
                base = 1.0 / total_pull if total_pull > 0 else 0.0

                # Cross-suggestion boost: if opponents have been asked about this
                # card many times without confirming, it's probably not in their hand
                # → higher envelope probability.  Matches v1 signal (cross_boost).
                cross_count = max(
                    (self.ask_counts[p][card] for p in self.players if p != self.my_name),
                    default=0,
                )
                cross_boost = 1.0 + cross_count * 0.15
                weights[card] = base * cross_boost

            total_w = sum(weights.values())
            for card in cards:
                if card in impossible:
                    conf[card] = 0.0
                elif total_w == 0:
                    conf[card] = 1.0 / len(possible) if possible else 0.0
                else:
                    conf[card] = weights.get(card, 0.0) / total_w

        return conf

    # ─────────────────────────────────────────────────────────────────────────
    # 3B + 3C — Extended inference
    # ─────────────────────────────────────────────────────────────────────────
    def _infer(self):
        changed = True
        while changed:
            changed  = self._infer_one_holder()
            changed |= self._infer_full_hand()
            changed |= self._infer_notation_groups()
            changed |= self._infer_notation_intersection()
            changed |= self._infer_solution()
            changed |= self._infer_pigeonhole()     # 3B
            changed |= self._infer_global_completion()  # 3C

    def _infer_pigeonhole(self):
        """
        3B — Pigeonhole deduction.

        Forward: if player p has exactly (hand_size - confirmed) remaining capacity,
        and there are exactly that many UNK cards left for p across ALL categories,
        then all of those UNK cards must be HAS for p.

        Reverse is handled by _infer_full_hand (already present in parent).
        """
        changed = False
        for p in self.players:
            size      = self.hand_sizes.get(p, 0)
            confirmed = [c for c in ALL_CARDS if self.grid[c][p] == HAS]
            remaining_capacity = size - len(confirmed)
            if remaining_capacity <= 0:
                continue
            unk_cards = [c for c in ALL_CARDS if self.grid[c][p] == UNK]
            if len(unk_cards) == remaining_capacity:
                # Safe without any envelope check: if p has exactly N remaining slots
                # and exactly N unknown cards, p must hold all of them.  If any were in
                # the envelope instead, p would have fewer cards than slots — impossible.
                for card in unk_cards:
                    self._set_with_trail(
                        card, p, HAS,
                        f"Pigeonhole: {p} has {remaining_capacity} slot(s) left "
                        f"and exactly {len(unk_cards)} unknown card(s) → must hold all"
                    )
                    changed = True
        return changed

    def _infer_global_completion(self):
        """
        3C — Global set completion.

        Total cards = 21: 18 in hands + 3 envelope = 21.
        If exactly 1 unknown card exists in a category (no confirmed holder, not shown),
        it must be the envelope card for that category.
        """
        changed = False
        for cat_key, cards in [("suspect", SUSPECTS), ("weapon", WEAPONS), ("room", ROOMS)]:
            if self.solution[cat_key]:
                continue
            unknowns = [
                c for c in cards
                if c not in self.shown_to_table
                and not any(self.grid[c][p] == HAS for p in self.players)
                and not all(self.grid[c][p] == HASNT for p in self.players)
            ]
            if len(unknowns) == 1:
                card = unknowns[0]
                self.solution[cat_key] = card
                self.trail.add(
                    card, "ENVELOPE", HAS,
                    f"Global completion: only 1 unknown {cat_key} card remaining → envelope"
                )
                changed = True
        return changed

    # ─────────────────────────────────────────────────────────────────────────
    # 3D + 3E — Information-gain target selection
    # ─────────────────────────────────────────────────────────────────────────
    def _best_target(self, card_s, card_w, card_r):
        cards = [c for c in [card_s, card_w, card_r] if c]
        if not cards:
            return None
        opponents = [p for p in self.players
                     if p != self.my_name and p not in self.eliminated]
        if not opponents:
            return None

        def hand_remaining(p):
            size      = self.hand_sizes.get(p, 0)
            confirmed = sum(1 for c in ALL_CARDS if self.grid[c][p] == HAS)
            return max(1, size - confirmed)

        def info_gain(p):
            unk_cards = [c for c in cards if self.grid[c][p] == UNK]
            k = len(unk_cards)
            if k == 0:
                return 0.0

            hr = hand_remaining(p)
            # P(p shows) = 1 - (1 - 1/hr)^k  (rough)
            p_show = 1.0 - (1.0 - 1.0 / hr) ** k

            # How many unknowns collapse if p shows: 0 (we still don't know which)
            # but we reduce notation ambiguity; treat as 0.5 per unknown shown
            ig_if_show = 0.5 * k

            # If p passes, all k UNK → HASNT for p — direct entropy reduction
            ig_if_pass = float(k)

            ig = p_show * ig_if_show + (1.0 - p_show) * ig_if_pass

            # 3E — anti-redundancy penalty: count recent (player, card) pairs in ask_history
            # where the player passed on ALL three cards in the current suggestion
            recent_passes = sum(
                1 for (asked_p, asked_c, showed) in self.ask_history
                if asked_p == p and asked_c in cards and not showed
            )
            # If all three cards have been passed on recently, asking again is zero-gain
            passed_on_all = all(
                any(
                    asked_p == p and asked_c == c and not showed
                    for (asked_p, asked_c, showed) in self.ask_history
                )
                for c in cards
            )
            if passed_on_all:
                ig = 0.0
            else:
                ig -= recent_passes * 0.1

            return ig

        scored = [(p, info_gain(p)) for p in opponents]
        best_ig = max(ig for _, ig in scored)
        if best_ig <= 0.0:
            # All opponents have zero info-gain (anti-redundancy fired for all).
            # Fall back to raw unknown-card count so we still pick the most useful target.
            return max(opponents, key=lambda p: sum(1 for c in cards if self.grid[c][p] == UNK))
        return max(scored, key=lambda x: x[1])[0]

    # ─────────────────────────────────────────────────────────────────────────
    # Ask history tracking — called by sim and interactive mode when logging
    # ─────────────────────────────────────────────────────────────────────────
    def record_ask(self, asked_player: str, cards: list, showed: bool):
        """Record an ask event in ask_history for anti-redundancy scoring."""
        for card in cards:
            self.ask_history.append((asked_player, card, showed))
