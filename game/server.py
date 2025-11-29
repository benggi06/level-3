# server.py
import socket
import threading
import json
import time
import random
import sys
from collections import Counter

# ---------------------------------------------------------
# 서버용 게임 로직 (변경 없음)
# ---------------------------------------------------------
SUITS = ['clubs', 'diamonds', 'hearts', 'spades']
RANKS = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14]

class Card:
    def __init__(self, rank, suit):
        self.rank = rank
        self.suit = suit

    def to_dict(self):
        return {"rank": self.rank, "suit": self.suit}

    def __str__(self):
        return f"{self.rank} of {self.suit}"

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

        if is_flush and straight_high != -1: return (8, [straight_high]) 
        
        count_4 = [r for r, c in rank_counts.items() if c == 4]
        if count_4: return (7, count_4 + [r for r in ranks if r not in count_4][:1])
        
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

# ---------------------------------------------------------
# 서버 네트워크 및 게임 룸 관리
# ---------------------------------------------------------

class GameRoom(threading.Thread):
    def __init__(self, p1_socket, p1_addr, p1_name, p2_socket, p2_addr, p2_name):
        super().__init__()
        self.players = [
            {"socket": p1_socket, "addr": p1_addr, "name": p1_name, "chips": 50000, "hand": [], "bet": 0},
            {"socket": p2_socket, "addr": p2_addr, "name": p2_name, "chips": 50000, "hand": [], "bet": 0}
        ]
        self.running = True
        self.deck = None
        self.community_cards = []
        self.pot = 0
        self.stage = 0 
        self.daemon = True 

    def send_json(self, player_idx, data):
        try:
            msg = json.dumps(data) + "\n"
            self.players[player_idx]["socket"].sendall(msg.encode('utf-8'))
        except:
            print(f"Error sending to {self.players[player_idx]['name']}")
            self.running = False

    def broadcast(self, data):
        for i in range(2):
            self.send_json(i, data)

    def receive_action(self, player_idx):
        try:
            sock = self.players[player_idx]["socket"]
            data = sock.recv(4096).decode('utf-8')
            if not data: return None
            line = data.strip().split("\n")[0]
            return json.loads(line)
        except:
            return None

    def reset_round(self):
        self.deck = Deck()
        self.community_cards = []
        self.pot = 0
        self.stage = 0
        self.players[0]["hand"] = [self.deck.draw(), self.deck.draw()]
        self.players[1]["hand"] = [self.deck.draw(), self.deck.draw()]
        self.players[0]["bet"] = 0
        self.players[1]["bet"] = 0
        
        blind = 100
        for p in self.players:
            p["chips"] -= blind
            p["bet"] = blind
            self.pot += blind

    def run(self):
        print(f"Game Started: {self.players[0]['name']} vs {self.players[1]['name']}")
        
        while self.running:
            self.reset_round()
            
            for i in range(2):
                opp_idx = 1 - i
                self.send_json(i, {
                    "type": "GAME_START",
                    "opponent_name": self.players[opp_idx]["name"],
                    "opponent_chips": self.players[opp_idx]["chips"], # 상대 칩 정보 전송
                    "my_hand": [c.to_dict() for c in self.players[i]["hand"]],
                    "my_chips": self.players[i]["chips"],
                    "pot": self.pot
                })

            winner_idx = -1
            
            while self.stage <= 4:
                if not self.betting_round():
                    winner_idx = 1 - self.current_turn
                    break
                
                self.stage += 1
                if self.stage == 1:
                    self.community_cards.extend([self.deck.draw() for _ in range(3)])
                    new_cards = self.community_cards[-3:]
                elif self.stage == 2:
                    c = self.deck.draw()
                    self.community_cards.append(c)
                    new_cards = [c]
                elif self.stage == 3:
                    c = self.deck.draw()
                    self.community_cards.append(c)
                    new_cards = [c]
                else:
                    new_cards = []

                if self.stage <= 3:
                    self.broadcast({
                        "type": "NEXT_STAGE",
                        "board": [c.to_dict() for c in self.community_cards],
                        "new_cards": [c.to_dict() for c in new_cards],
                        "pot": self.pot
                    })
                else:
                    break

            if winner_idx == -1:
                p0_score = HandEvaluator.evaluate(self.players[0]["hand"] + self.community_cards)
                p1_score = HandEvaluator.evaluate(self.players[1]["hand"] + self.community_cards)
                
                winner_name = "Draw"
                if p0_score > p1_score:
                    winner_idx = 0
                    winner_name = self.players[0]["name"]
                elif p1_score > p0_score:
                    winner_idx = 1
                    winner_name = self.players[1]["name"]
                
                self.broadcast({
                    "type": "SHOWDOWN_RESULT",
                    "p0_hand": [c.to_dict() for c in self.players[0]["hand"]],
                    "p1_hand": [c.to_dict() for c in self.players[1]["hand"]],
                    "winner": winner_name
                })
            else:
                winner_name = self.players[winner_idx]["name"]
                self.broadcast({
                    "type": "GAME_OVER_FOLD",
                    "winner": winner_name
                })
            
            if winner_idx != -1:
                self.players[winner_idx]["chips"] += self.pot
            else:
                self.players[0]["chips"] += self.pot // 2
                self.players[1]["chips"] += self.pot // 2
            
            time.sleep(5) 

    def betting_round(self):
        self.players[0]["bet"] = 0
        self.players[1]["bet"] = 0
        actor_idx = 0
        last_action = None
        self.current_turn = 0 
        
        while True:
            self.current_turn = actor_idx 
            opp_idx = 1 - actor_idx
            
            # [수정] 턴 알림 시 현재 칩 정보 동기화
            self.send_json(actor_idx, {
                "type": "YOUR_TURN", 
                "pot": self.pot,
                "my_chips": self.players[actor_idx]["chips"],
                "opponent_chips": self.players[opp_idx]["chips"]
            })
            self.send_json(opp_idx, {"type": "WAIT_OPPONENT"})
            
            msg = self.receive_action(actor_idx)
            if not msg: return False

            action = msg.get("action")
            amount = int(msg.get("amount", 0))
            
            # [수정] 로직 처리 후 칩 변동
            if action == "call":
                diff = self.players[opp_idx]["bet"] - self.players[actor_idx]["bet"]
                call_amt = min(diff, self.players[actor_idx]["chips"])
                self.players[actor_idx]["chips"] -= call_amt
                self.players[actor_idx]["bet"] += call_amt
                self.pot += call_amt
            elif action == "raise":
                raise_amt = amount
                self.players[actor_idx]["chips"] -= raise_amt
                self.players[actor_idx]["bet"] += raise_amt
                self.pot += raise_amt
            elif action == "allin":
                allin_amt = self.players[actor_idx]["chips"]
                self.players[actor_idx]["chips"] = 0
                self.players[actor_idx]["bet"] += allin_amt
                self.pot += allin_amt
            
            # [수정] 상대방에게 액션 알림 시, 액션을 취한 사람의 남은 칩 정보 전송
            self.send_json(opp_idx, {
                "type": "OPPONENT_ACTION",
                "action": action,
                "amount": amount,
                "opponent_chips": self.players[actor_idx]["chips"] # 액션 취한 사람(상대)의 남은 칩
            })
            
            if action == "fold":
                return False
            
            if action == "call":
                if self.players[0]["bet"] == self.players[1]["bet"]:
                    return True
            elif action == "check":
                if self.players[0]["bet"] == self.players[1]["bet"]:
                    if last_action == "check": 
                        return True
            
            last_action = action
            actor_idx = 1 - actor_idx
            
            if self.players[0]["bet"] == self.players[1]["bet"] and action != "raise":
                return True

HOST = '0.0.0.0'
PORT = 9999

def start_server():
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    
    try:
        server.bind((HOST, PORT))
    except OSError as e:
        print(f"Error binding port: {e}")
        return

    server.listen(5)
    print(f"Texas Hold'em Server running on {HOST}:{PORT} (Press Ctrl+C to quit)")

    waiting_client = None
    waiting_addr = None
    waiting_name = None

    try:
        while True:
            server.settimeout(0.5) 
            try:
                client, addr = server.accept()
            except socket.timeout:
                continue 

            client.settimeout(None)

            try:
                name = client.recv(1024).decode('utf-8')
                print(f"Client connected: {addr} ({name})")
                
                if waiting_client is None:
                    waiting_client = client
                    waiting_addr = addr
                    waiting_name = name
                    client.sendall((json.dumps({"type": "WAIT_MSG", "msg": "Waiting for opponent..."}) + "\n").encode('utf-8'))
                else:
                    room = GameRoom(waiting_client, waiting_addr, waiting_name, client, addr, name)
                    room.daemon = True 
                    room.start()
                    waiting_client = None
                    waiting_addr = None
                    waiting_name = None
            except Exception as e:
                print(f"Error handling client: {e}")
                
    except KeyboardInterrupt:
        print("\n\n[!] Server stopping by user request (Ctrl+C)...")
    finally:
        server.close()
        print("[!] Server Socket Closed.")
        sys.exit(0)

if __name__ == "__main__":
    start_server()