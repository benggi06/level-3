# ai.py
import random
from PyQt5.QtCore import QThread, pyqtSignal
from constants import SUITS, RANKS
from core import Card, HandEvaluator

class MonteCarloSimulator(QThread):
    result_ready = pyqtSignal(float)

    def __init__(self, my_hand, community_cards):
        super().__init__()
        self.my_hand = my_hand
        self.community_cards = community_cards

    def run(self):
        if not self.my_hand: return
        simulation_count = 800 
        wins = 0
        known_cards = self.my_hand + self.community_cards
        deck_remains = [Card(r, s) for s in SUITS for r in RANKS]
        deck_remains = [c for c in deck_remains if not any(k.rank == c.rank and k.suit == c.suit for k in known_cards)]

        for _ in range(simulation_count):
            random.shuffle(deck_remains)
            temp_deck = deck_remains.copy()
            needed_comm = 5 - len(self.community_cards)
            
            sim_comm = self.community_cards + [temp_deck.pop() for _ in range(needed_comm)]
            sim_opp = [temp_deck.pop(), temp_deck.pop()]
            
            my_score = HandEvaluator.evaluate(self.my_hand + sim_comm)
            opp_score = HandEvaluator.evaluate(sim_opp + sim_comm)
            
            if my_score > opp_score: wins += 1
            elif my_score == opp_score: wins += 0.5
        
        self.result_ready.emit((wins / simulation_count) * 100)