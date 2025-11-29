# core.py
import os
import random
from collections import Counter
from constants import SUITS, RANKS, RANK_NAMES

class Card:
    def __init__(self, rank, suit):
        self.rank = rank
        self.suit = suit

    def __str__(self):
        r = RANK_NAMES.get(self.rank, str(self.rank))
        return f"{r}_of_{self.suit}"

    def get_image_path(self):
        # 현재 파일(core.py) 위치 기준으로 cards 폴더 찾기
        script_dir = os.path.dirname(os.path.abspath(__file__))
        return os.path.join(script_dir, "cards", f"{str(self)}.png")
    
    @staticmethod
    def from_dict(data):
        return Card(data['rank'], data['suit'])

class Deck:
    def __init__(self):
        self.cards = [Card(r, s) for s in SUITS for r in RANKS]
        self.shuffle()

    def shuffle(self):
        random.shuffle(self.cards)

    def draw(self):
        return self.cards.pop() if self.cards else None

class HandEvaluator:
    @staticmethod
    def evaluate(cards):
        if not cards: return (-1, [])
        ranks = sorted([c.rank for c in cards], reverse=True)
        suits = [c.suit for c in cards]
        rank_counts = Counter(ranks)
        is_flush = False
        flush_suit = None
        
        suit_counts = Counter(suits)
        for s, count in suit_counts.items():
            if count >= 5:
                is_flush = True
                flush_suit = s
                break
        
        unique_ranks = sorted(list(set(ranks)), reverse=True)
        straight_high = -1
        for i in range(len(unique_ranks) - 4):
            if unique_ranks[i] - unique_ranks[i+4] == 4:
                straight_high = unique_ranks[i]
                break
        if straight_high == -1 and set([14, 2, 3, 4, 5]).issubset(set(ranks)):
            straight_high = 5

        if is_flush and straight_high != -1:
            return (8, [straight_high]) 

        count_4 = [r for r, c in rank_counts.items() if c == 4]
        if count_4:
            return (7, count_4 + [r for r in ranks if r not in count_4][:1])
        
        count_3 = [r for r, c in rank_counts.items() if c == 3]
        count_2 = [r for r, c in rank_counts.items() if c == 2]
        
        if count_3 and count_2: return (6, count_3[:1] + count_2[:1])
        if len(count_3) >= 2: return (6, count_3[:1] + count_3[1:2])

        if is_flush:
            flush_ranks = sorted([c.rank for c in cards if c.suit == flush_suit], reverse=True)
            return (5, flush_ranks[:5])
        
        if straight_high != -1: return (4, [straight_high])
        if count_3: return (3, count_3 + [r for r in ranks if r not in count_3][:2])
        if len(count_2) >= 2: return (2, count_2[:2] + [r for r in ranks if r not in count_2][:1])
        if count_2: return (1, count_2 + [r for r in ranks if r not in count_2][:3])
        
        return (0, ranks[:5])