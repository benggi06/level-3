# constants.py

SUITS = ['clubs', 'diamonds', 'hearts', 'spades']
RANKS = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]
RANK_NAMES = {11: 'jack', 12: 'queen', 13: 'king', 14: 'ace'}
HAND_RANKS_MAP = {
    8: "Straight Flush", 7: "4 of a Kind", 6: "Full House", 5: "Flush",
    4: "Straight", 3: "3 of a Kind", 2: "Two Pair", 1: "One Pair", 0: "High Card"
}