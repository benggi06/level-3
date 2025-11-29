import sys
import os
import random
import json
import socket
from collections import Counter
from datetime import datetime, timedelta

# [필수] PyQt5 플러그인 경로 설정
import PyQt5
plugin_path = os.path.join(os.path.dirname(PyQt5.__file__), 'Qt5', 'plugins')
os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = plugin_path

from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, 
                             QHBoxLayout, QLabel, QPushButton, QMessageBox, 
                             QProgressBar, QSlider, QFrame, QSizePolicy, QCheckBox,
                             QStackedWidget, QGraphicsDropShadowEffect, QTabWidget,
                             QTableWidget, QTableWidgetItem, QHeaderView, QAbstractItemView,
                             QLineEdit, QScrollArea, QTextEdit, QInputDialog)
from PyQt5.QtGui import QPixmap, QFont, QColor, QPainter, QBrush, QRadialGradient
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer, QPropertyAnimation, QEasingCurve, QPoint

# ---------------------------------------------------------
# 1. 게임 로직 (Backend - Shared)
# ---------------------------------------------------------

SUITS = ['clubs', 'diamonds', 'hearts', 'spades']
RANKS = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14] 
RANK_NAMES = {11: 'jack', 12: 'queen', 13: 'king', 14: 'ace'}
HAND_RANKS_MAP = {
    8: "Straight Flush", 7: "4 of a Kind", 6: "Full House", 5: "Flush",
    4: "Straight", 3: "3 of a Kind", 2: "Two Pair", 1: "One Pair", 0: "High Card"
}

class Card:
    def __init__(self, rank, suit):
        self.rank = rank
        self.suit = suit

    def __str__(self):
        r = RANK_NAMES.get(self.rank, str(self.rank))
        return f"{r}_of_{self.suit}"

    def get_image_path(self):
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

# ---------------------------------------------------------
# 네트워크 클라이언트 스레드
# ---------------------------------------------------------
class NetworkThread(QThread):
    msg_received = pyqtSignal(dict)

    def __init__(self, host='127.0.0.1', port=9999):
        super().__init__()
        self.host = host
        self.port = port
        self.socket = None
        self.running = False

    def connect_server(self, username):
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((self.host, self.port))
            self.socket.sendall(username.encode('utf-8'))
            self.running = True
            self.start()
            return True
        except Exception as e:
            print(f"Connection Error: {e}")
            return False

    def send_action(self, action_type, amount=0):
        if self.socket:
            msg = {"action": action_type, "amount": amount}
            try:
                self.socket.sendall((json.dumps(msg) + "\n").encode('utf-8'))
            except:
                pass

    def run(self):
        buffer = ""
        while self.running:
            try:
                data = self.socket.recv(4096).decode('utf-8')
                if not data: break
                buffer += data
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    if line:
                        try:
                            self.msg_received.emit(json.loads(line))
                        except json.JSONDecodeError:
                            pass
            except:
                break

# ---------------------------------------------------------
# 2. GUI 커스텀 위젯
# ---------------------------------------------------------

class ResizableCard(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.original_pixmap = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("background-color: transparent;") 
        self.setMinimumSize(60, 90) 

    def set_card_image(self, card_or_path):
        path = ""
        if isinstance(card_or_path, Card):
            path = card_or_path.get_image_path()
        elif isinstance(card_or_path, str):
            script_dir = os.path.dirname(os.path.abspath(__file__))
            if "back" in card_or_path.lower():
                path = os.path.join(script_dir, "cards", "back.png")
            else:
                path = card_or_path

        if os.path.exists(path):
            self.original_pixmap = QPixmap(path)
            self.update_pixmap()
        else:
            self.clear() 
            self.setText("") 
            self.original_pixmap = None
            if "back" in str(card_or_path).lower():
                 self.setStyleSheet("background-color: #8b0000; border-radius: 5px; border: 2px solid white;")
            else:
                 self.setStyleSheet("border: 1px dashed #555; border-radius: 5px;")

    def resizeEvent(self, event):
        self.update_pixmap()
        super().resizeEvent(event)

    def update_pixmap(self):
        if self.original_pixmap and self.width() > 0 and self.height() > 0:
            w = self.width()
            h = self.height()
            if w * 1.5 > h: 
                target_h = h
                target_w = int(h / 1.5)
            else:
                target_w = w
                target_h = int(w * 1.5)
            scaled = self.original_pixmap.scaled(target_w, target_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            super().setPixmap(scaled)

# ---------------------------------------------------------
# 3. 화면 UI 클래스들
# ---------------------------------------------------------

class LoginWidget(QWidget):
    login_success_signal = pyqtSignal(str) 

    def __init__(self):
        super().__init__()
        self.initUI()
        self.load_users()

    def initUI(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        
        center_widget = QWidget()
        center_layout = QVBoxLayout(center_widget)
        center_layout.setContentsMargins(60, 60, 60, 60)
        center_layout.setSpacing(30)
        center_widget.setFixedSize(500, 700)
        center_widget.setStyleSheet("""
            QWidget {
                background-color: rgba(0, 0, 0, 0.8);
                border: 3px solid #FFD700;
                border-radius: 25px;
            }
            QLabel { color: white; border: none; background: transparent; font-size: 18px; font-weight: bold; }
            QLineEdit { 
                padding: 15px; border: 1px solid #555; border-radius: 8px; 
                background-color: #222; color: white; font-size: 18px;
            }
            QLineEdit:focus { border: 1px solid #FFD700; }
        """)

        title = QLabel("CASINO ROYALE\nGATEWAY")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 32px; font-weight: bold; color: #FFD700; margin-bottom: 30px;")
        
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(5)
        shadow.setColor(QColor(0, 0, 0)) 
        shadow.setOffset(2, 2)
        title.setGraphicsEffect(shadow)
        
        center_layout.addWidget(title)

        self.input_id = QLineEdit()
        self.input_id.setPlaceholderText("Username")
        self.input_pw = QLineEdit()
        self.input_pw.setPlaceholderText("Password")
        self.input_pw.setEchoMode(QLineEdit.Password)

        center_layout.addWidget(QLabel("USERNAME"))
        center_layout.addWidget(self.input_id)
        center_layout.addWidget(QLabel("PASSWORD"))
        center_layout.addWidget(self.input_pw)
        center_layout.addSpacing(30)

        btn_style = """
            QPushButton {
                padding: 15px; border-radius: 10px; font-weight: bold; font-size: 20px;
            }
            QPushButton#Login {
                background-color: #FFD700; color: black; border: none;
            }
            QPushButton#Login:hover { background-color: #FFE033; }
            
            QPushButton#Register {
                background-color: transparent; color: #FFD700; border: 2px solid #FFD700;
            }
            QPushButton#Register:hover { background-color: rgba(255, 215, 0, 0.1); }
        """
        
        self.btn_login = QPushButton("LOGIN")
        self.btn_login.setObjectName("Login")
        self.btn_login.setStyleSheet(btn_style)
        self.btn_login.setCursor(Qt.PointingHandCursor)
        self.btn_login.clicked.connect(self.try_login)

        self.btn_register = QPushButton("CREATE ACCOUNT")
        self.btn_register.setObjectName("Register")
        self.btn_register.setStyleSheet(btn_style)
        self.btn_register.setCursor(Qt.PointingHandCursor)
        self.btn_register.clicked.connect(self.try_register)

        center_layout.addWidget(self.btn_login)
        center_layout.addWidget(self.btn_register)
        center_layout.addStretch(1)

        wrapper_layout = QVBoxLayout()
        wrapper_layout.addStretch(1)
        wrapper_layout.addWidget(center_widget, 0, Qt.AlignCenter)
        wrapper_layout.addStretch(1)
        layout.addLayout(wrapper_layout)

    def load_users(self):
        try:
            with open("users.json", "r") as f:
                self.users = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError): 
            self.users = {}

    def save_users(self):
        with open("users.json", "w") as f:
            json.dump(self.users, f)

    def try_login(self):
        uid = self.input_id.text().strip()
        upw = self.input_pw.text().strip()

        if not uid or not upw:
            QMessageBox.warning(self, "Error", "아이디와 비밀번호를 입력해주세요.")
            return

        self.load_users()

        if uid in self.users and self.users[uid] == upw:
            self.login_success_signal.emit(uid)
            self.input_pw.clear()
        else:
            QMessageBox.critical(self, "Error", "아이디 또는 비밀번호가 일치하지 않습니다.")

    def try_register(self):
        uid = self.input_id.text().strip()
        upw = self.input_pw.text().strip()

        if not uid or not upw:
            QMessageBox.warning(self, "Error", "아이디와 비밀번호를 입력해주세요.")
            return
        
        self.load_users()
        
        if uid in self.users:
            QMessageBox.warning(self, "Error", "이미 존재하는 사용자명입니다.")
            return
        self.users[uid] = upw
        self.save_users()
        QMessageBox.information(self, "Success", f"환영합니다, {uid}님! 계정이 생성되었습니다.\n로그인 버튼을 눌러 접속하세요.")

class MainMenuWidget(QWidget):
    start_single_signal = pyqtSignal()
    start_online_signal = pyqtSignal()
    show_stats_signal = pyqtSignal()
    show_rules_signal = pyqtSignal() 
    logout_signal = pyqtSignal()
    exit_signal = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.initUI()

    def initUI(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(60, 60, 60, 60)
        layout.setSpacing(30)

        title = QLabel("Texas Hold'em\nCASINO ROYALE")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("""
            color: #FFD700;
            font-size: 90px; 
            font-weight: bold;
            font-family: 'Georgia';
            margin-bottom: 30px;
        """)
        shadow = QGraphicsDropShadowEffect()
        shadow.setBlurRadius(5)
        shadow.setColor(QColor(0, 0, 0))
        shadow.setOffset(4, 4)
        title.setGraphicsEffect(shadow)
        layout.addWidget(title)

        self.info_label = QLabel("Welcome, Guest! | Balance: 0 칩")
        self.info_label.setAlignment(Qt.AlignCenter)
        self.info_label.setStyleSheet("""
            color: #ffffff;
            font-size: 26px;
            background-color: rgba(0, 0, 0, 0.5);
            border-radius: 12px;
            padding: 15px;
            margin-bottom: 40px;
        """)
        self.info_label.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        
        info_layout = QHBoxLayout()
        info_layout.addStretch(1)
        info_layout.addWidget(self.info_label)
        info_layout.addStretch(1)
        layout.addLayout(info_layout)

        layout.addSpacing(40)

        btn_style = """
            QPushButton {
                background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #444, stop:1 #222);
                color: white;
                border: 3px solid #FFD700;
                border-radius: 20px;
                font-size: 28px;
                font-weight: bold;
                padding: 15px;
            }
            QPushButton:hover {
                background-color: #555;
                border: 3px solid #fff;
            }
            QPushButton:pressed {
                background-color: #FFD700;
                color: black;
            }
        """

        def create_btn(text, callback):
            btn = QPushButton(text)
            btn.setStyleSheet(btn_style)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setMaximumWidth(600) 
            btn.setMinimumHeight(80)
            btn.clicked.connect(callback)
            return btn

        self.btn_online = create_btn("♠ Online Match", self.start_online_signal.emit)
        self.btn_single = create_btn("♣ vs Computer", self.start_single_signal.emit)
        self.btn_rules = create_btn("🂠 Hand Rankings & Rules", self.show_rules_signal.emit) 
        self.btn_stats = create_btn("♦ My Records", self.show_stats_signal.emit)
        
        self.btn_logout = QPushButton("Logout")
        self.btn_logout.setCursor(Qt.PointingHandCursor)
        self.btn_logout.setStyleSheet("""
            QPushButton { background-color: transparent; color: #aaa; border: 2px solid #555; border-radius: 12px; font-size: 20px; padding: 12px; max-width: 250px; }
            QPushButton:hover { background-color: #333; color: white; }
        """)
        self.btn_logout.clicked.connect(self.logout_signal.emit)

        self.btn_exit = create_btn("♥ Exit Game", self.exit_signal.emit)

        layout.addWidget(self.btn_online, 0, Qt.AlignHCenter)
        layout.addWidget(self.btn_single, 0, Qt.AlignHCenter)
        layout.addWidget(self.btn_rules, 0, Qt.AlignHCenter) 
        layout.addWidget(self.btn_stats, 0, Qt.AlignHCenter)
        layout.addSpacing(15)
        layout.addWidget(self.btn_logout, 0, Qt.AlignHCenter)
        layout.addSpacing(15)
        layout.addWidget(self.btn_exit, 0, Qt.AlignHCenter)
        layout.addStretch(1) 

    def update_info(self, username, chip_count):
        self.info_label.setText(f"Welcome, {username}! | Balance: {chip_count:,} 칩")

class RulesWidget(QWidget):
    back_signal = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.initUI()

    def initUI(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(60, 50, 60, 50)

        header_layout = QHBoxLayout()
        title = QLabel("GAME RULES & HAND RANKINGS")
        title.setStyleSheet("color: #FFD700; font-size: 48px; font-weight: bold;")
        
        btn_back = QPushButton("◀ Back to Menu")
        btn_back.setCursor(Qt.PointingHandCursor)
        btn_back.setFixedSize(200, 50)
        btn_back.setStyleSheet("""
            QPushButton { background-color: #444; color: white; border: 2px solid #aaa; border-radius: 10px; font-weight: bold; font-size: 18px;}
            QPushButton:hover { background-color: #666; }
        """)
        btn_back.clicked.connect(self.back_signal.emit)

        header_layout.addWidget(title)
        header_layout.addStretch(1)
        header_layout.addWidget(btn_back)
        layout.addLayout(header_layout)
        layout.addSpacing(30)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane { border: 2px solid #444; background: #222; }
            QTabBar::tab { background: #333; color: #aaa; padding: 12px 30px; border-top-left-radius: 10px; border-top-right-radius: 10px; font-weight: bold; font-size: 15px;}
            QTabBar::tab:selected { background: #FFD700; color: black; }
        """)

        self.tab_rankings = QWidget()
        self.setup_rankings_tab()
        self.tabs.addTab(self.tab_rankings, "🂠 Hand Rankings")

        self.tab_rules = QWidget()
        self.setup_rules_tab()
        self.tabs.addTab(self.tab_rules, "📜 Game Rules")

        layout.addWidget(self.tabs)

    def setup_rankings_tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background-color: #222; border: none;")
        
        content_widget = QWidget()
        content_layout = QVBoxLayout(content_widget)
        content_layout.setSpacing(20)
        content_layout.setContentsMargins(30, 30, 30, 30)

        rankings_data = [
            ("Royal Flush", "같은 무늬의 10, J, Q, K, A.", [Card(14, 'spades'), Card(13, 'spades'), Card(12, 'spades'), Card(11, 'spades'), Card(10, 'spades')]),
            ("Straight Flush", "같은 무늬의 연속된 숫자 5개.", [Card(9, 'hearts'), Card(8, 'hearts'), Card(7, 'hearts'), Card(6, 'hearts'), Card(5, 'hearts')]),
            ("Four of a Kind", "같은 숫자의 카드 4장.", [Card(14, 'diamonds'), Card(14, 'clubs'), Card(14, 'hearts'), Card(14, 'spades'), Card(13, 'diamonds')]),
            ("Full House", "같은 숫자 3장 + 같은 숫자 2장.", [Card(13, 'clubs'), Card(13, 'diamonds'), Card(13, 'spades'), Card(9, 'hearts'), Card(9, 'clubs')]),
            ("Flush", "무늬가 같은 카드 5장 (순서 상관없음).", [Card(13, 'diamonds'), Card(11, 'diamonds'), Card(9, 'diamonds'), Card(6, 'diamonds'), Card(4, 'diamonds')]),
            ("Straight", "무늬 상관없이 연속된 숫자 5개.", [Card(11, 'clubs'), Card(10, 'diamonds'), Card(9, 'hearts'), Card(8, 'spades'), Card(7, 'clubs')]),
            ("Three of a Kind", "같은 숫자의 카드 3장.", [Card(12, 'clubs'), Card(12, 'hearts'), Card(12, 'diamonds'), Card(7, 'spades'), Card(2, 'clubs')]),
            ("Two Pair", "같은 숫자의 쌍이 2개.", [Card(11, 'diamonds'), Card(11, 'spades'), Card(8, 'clubs'), Card(8, 'hearts'), Card(4, 'spades')]),
            ("One Pair", "같은 숫자의 쌍이 1개.", [Card(10, 'hearts'), Card(10, 'clubs'), Card(13, 'spades'), Card(4, 'diamonds'), Card(2, 'hearts')]),
            ("High Card", "위의 족보에 해당하지 않는 경우.", [Card(14, 'clubs'), Card(11, 'diamonds'), Card(8, 'spades'), Card(5, 'hearts'), Card(2, 'clubs')])
        ]

        for rank_name, desc, cards in rankings_data:
            row_frame = QFrame()
            row_frame.setStyleSheet("background-color: rgba(255, 255, 255, 0.05); border-radius: 15px; border: 1px solid #444;")
            row_layout = QHBoxLayout(row_frame)
            
            text_layout = QVBoxLayout()
            lbl_name = QLabel(rank_name)
            lbl_name.setStyleSheet("color: #FFD700; font-size: 26px; font-weight: bold;")
            lbl_desc = QLabel(desc)
            lbl_desc.setStyleSheet("color: #ccc; font-size: 18px;")
            text_layout.addWidget(lbl_name)
            text_layout.addWidget(lbl_desc)
            row_layout.addLayout(text_layout, 1) 

            card_layout = QHBoxLayout()
            card_layout.setSpacing(8)
            for card in cards:
                c_widget = ResizableCard()
                c_widget.setFixedSize(80, 120) 
                c_widget.set_card_image(card)
                card_layout.addWidget(c_widget)
            
            row_layout.addLayout(card_layout)
            content_layout.addWidget(row_frame)

        content_layout.addStretch(1)
        scroll.setWidget(content_widget)
        
        layout = QVBoxLayout(self.tab_rankings)
        layout.addWidget(scroll)

    def setup_rules_tab(self):
        text_edit = QTextEdit()
        text_edit.setReadOnly(True)
        text_edit.setStyleSheet("""
            QTextEdit { background-color: #222; color: #ddd; font-size: 20px; border: none; padding: 30px; line-height: 150%; }
        """)
        
        html_content = """
        <h1 style='color: #FFD700; font-size: 36px;'>Texas Hold'em Rules</h1>
        <p>텍사스 홀덤은 플레이어 각각이 갖는 2장의 핸드 카드(Pocket Cards)와 바닥에 공유되는 5장의 커뮤니티 카드(Community Cards)를 조합하여 <b>가장 높은 5장의 족보</b>를 만드는 게임입니다.</p>
        
        <hr>
        <h2 style='color: #FFD700;'>게임 진행 순서 (Game Stages)</h2>
        <ol>
            <li><b>Pre-Flop (프리플랍):</b> 각 플레이어는 2장의 카드를 받습니다. 아직 커뮤니티 카드는 오픈되지 않습니다.</li>
            <li><b>Flop (플랍):</b> 바닥에 3장의 커뮤니티 카드가 오픈됩니다.</li>
            <li><b>Turn (턴):</b> 4번째 커뮤니티 카드가 오픈됩니다.</li>
            <li><b>River (리버):</b> 마지막 5번째 커뮤니티 카드가 오픈됩니다.</li>
            <li><b>Showdown (쇼다운):</b> 끝까지 남은 플레이어들이 카드를 공개하고 승자를 가립니다.</li>
        </ol>

        <hr>
        <h2 style='color: #FFD700;'>베팅 액션 (Betting Actions)</h2>
        <ul>
            <li><b>Check:</b> 칩을 걸지 않고 순서를 넘깁니다. (이전 사람이 베팅하지 않았을 때 가능)</li>
            <li><b>Bet:</b> 칩을 베팅하여 판돈을 키웁니다.</li>
            <li><b>Call:</b> 앞사람이 베팅한 금액만큼 칩을 내고 따라갑니다.</li>
            <li><b>Raise:</b> 앞사람의 베팅 금액보다 더 많은 칩을 걸어 판돈을 키웁니다.</li>
            <li><b>Fold:</b> 게임을 포기하고 카드를 덮습니다.</li>
            <li><b>All-In:</b> 가진 모든 칩을 겁니다.</li>
        </ul>
        """
        text_edit.setHtml(html_content)
        
        layout = QVBoxLayout(self.tab_rules)
        layout.addWidget(text_edit)

class StatsWidget(QWidget):
    back_signal = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.initUI()

    def initUI(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(60, 50, 60, 50)
        
        header_layout = QHBoxLayout()
        title = QLabel("PLAYER STATISTICS")
        title.setStyleSheet("color: #FFD700; font-size: 48px; font-weight: bold;")
        
        btn_back = QPushButton("◀ Back to Menu")
        btn_back.setCursor(Qt.PointingHandCursor)
        btn_back.setFixedSize(200, 50)
        btn_back.setStyleSheet("""
            QPushButton { background-color: #444; color: white; border: 2px solid #aaa; border-radius: 10px; font-weight: bold; font-size: 18px;}
            QPushButton:hover { background-color: #666; }
        """)
        btn_back.clicked.connect(self.back_signal.emit)

        header_layout.addWidget(title)
        header_layout.addStretch(1)
        header_layout.addWidget(btn_back)
        layout.addLayout(header_layout)
        layout.addSpacing(30)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("""
            QTabWidget::pane { border: 2px solid #444; background: #222; }
            QTabBar::tab { background: #333; color: #aaa; padding: 12px 30px; border-top-left-radius: 10px; border-top-right-radius: 10px; font-weight: bold; font-size: 15px;}
            QTabBar::tab:selected { background: #FFD700; color: black; }
        """)

        self.tab_overview = QWidget()
        self.setup_overview_tab()
        self.tabs.addTab(self.tab_overview, "📊 Dashboard")

        self.tab_hands = QWidget()
        self.setup_hand_tab()
        self.tabs.addTab(self.tab_hands, "🃏 Hand Analysis")

        self.tab_history = QWidget()
        self.setup_history_tab()
        self.tabs.addTab(self.tab_history, "📅 History Log")

        layout.addWidget(self.tabs)

    def setup_overview_tab(self):
        layout = QVBoxLayout(self.tab_overview)
        layout.setSpacing(40)
        layout.setContentsMargins(60, 60, 60, 60)

        card_style = """
            QFrame { background-color: rgba(255, 255, 255, 0.05); border: 2px solid #444; border-radius: 20px; }
            QLabel { color: white; border: none; background: transparent; }
            QLabel#Value { font-size: 42px; font-weight: bold; color: #FFD700; }
            QLabel#Label { font-size: 22px; color: #bbb; }
        """

        def create_card(label_text, value_id):
            frame = QFrame()
            frame.setStyleSheet(card_style)
            fl = QVBoxLayout(frame)
            lbl = QLabel(label_text)
            lbl.setObjectName("Label")
            lbl.setAlignment(Qt.AlignCenter)
            val = QLabel("0")
            val.setObjectName("Value")
            val.setAlignment(Qt.AlignCenter)
            self.__setattr__(value_id, val)
            fl.addWidget(lbl)
            fl.addWidget(val)
            return frame

        row1 = QHBoxLayout()
        row1.addWidget(create_card("Total Chips", "ov_chips"))
        row1.addWidget(create_card("Total Games", "ov_games"))
        row1.addWidget(create_card("Win Rate", "ov_winrate"))
        layout.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(create_card("Today's Profit", "ov_daily"))
        row2.addWidget(create_card("This Week's Profit", "ov_weekly"))
        layout.addLayout(row2)
        
        layout.addStretch(1)

    def setup_hand_tab(self):
        layout = QVBoxLayout(self.tab_hands)
        layout.setContentsMargins(30, 30, 30, 30)
        
        self.hand_table = QTableWidget()
        self.hand_table.setColumnCount(4)
        self.hand_table.setHorizontalHeaderLabels(["Hand Type", "Count", "Wins", "Win Rate (%)"])
        self.hand_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hand_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hand_table.setSelectionMode(QAbstractItemView.NoSelection)
        self.hand_table.setStyleSheet("""
            QTableWidget { background-color: #222; color: white; gridline-color: #444; border: none; font-size: 18px; }
            QHeaderView::section { background-color: #333; color: #FFD700; padding: 10px; border: 1px solid #444; font-weight: bold; font-size: 15px;}
            QTableCornerButton::section { background-color: #333; }
        """)
        
        self.hand_order = [
            "Straight Flush", "4 of a Kind", "Full House", "Flush", 
            "Straight", "3 of a Kind", "Two Pair", "One Pair", "High Card"
        ]
        self.hand_table.setRowCount(len(self.hand_order))
        self.hand_table.verticalHeader().setDefaultSectionSize(50) 
        
        layout.addWidget(self.hand_table)

    def setup_history_tab(self):
        layout = QVBoxLayout(self.tab_history)
        layout.setContentsMargins(30, 30, 30, 30)

        self.hist_table = QTableWidget()
        self.hist_table.setColumnCount(4)
        self.hist_table.setHorizontalHeaderLabels(["Date/Time", "Result", "Hand", "Change (Chips)"])
        self.hist_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.hist_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.hist_table.setStyleSheet("""
            QTableWidget { background-color: #222; color: white; gridline-color: #444; border: none; font-size: 16px; }
            QHeaderView::section { background-color: #333; color: #FFD700; padding: 10px; border: 1px solid #444; font-weight: bold; font-size: 15px;}
        """)
        self.hist_table.verticalHeader().setDefaultSectionSize(40)
        layout.addWidget(self.hist_table)

    def update_stats(self, data):
        wins = data.get('wins', 0)
        losses = data.get('losses', 0)
        total = wins + losses
        win_rate = (wins / total * 100) if total > 0 else 0.0
        
        self.ov_chips.setText(f"{data.get('player_chips', 0):,}")
        self.ov_games.setText(f"{total} (W:{wins} L:{losses})")
        self.ov_winrate.setText(f"{win_rate:.1f}%")

        history = data.get('history', [])
        today_profit = 0
        week_profit = 0
        now = datetime.now()
        
        for record in history:
            try:
                rec_date = datetime.strptime(record['date'], "%Y-%m-%d %H:%M")
                amount = record['amount']
                if rec_date.date() == now.date():
                    today_profit += amount
                start_of_week = now - timedelta(days=now.weekday())
                if rec_date.date() >= start_of_week.date():
                    week_profit += amount
            except:
                continue

        def color_text(val):
            color = "#00ff00" if val >= 0 else "#ff4444"
            sign = "+" if val > 0 else ""
            return f"<span style='color:{color}'>{sign}{val:,}</span>"

        self.ov_daily.setText(color_text(today_profit))
        self.ov_weekly.setText(color_text(week_profit))

        hand_stats = data.get('hand_stats', {})
        for row, hand_name in enumerate(self.hand_order):
            stat = hand_stats.get(hand_name, {"count": 0, "wins": 0})
            count = stat['count']
            wins = stat['wins']
            rate = (wins / count * 100) if count > 0 else 0.0
            
            self.hand_table.setItem(row, 0, QTableWidgetItem(hand_name))
            self.hand_table.setItem(row, 1, QTableWidgetItem(str(count)))
            self.hand_table.setItem(row, 2, QTableWidgetItem(str(wins)))
            self.hand_table.setItem(row, 3, QTableWidgetItem(f"{rate:.1f}%"))
            for col in range(4):
                self.hand_table.item(row, col).setTextAlignment(Qt.AlignCenter)

        recent_history = history[-50:][::-1]
        self.hist_table.setRowCount(len(recent_history))
        for row, item in enumerate(recent_history):
            self.hist_table.setItem(row, 0, QTableWidgetItem(item.get('date', '-')))
            
            res_item = QTableWidgetItem(item.get('result', '-'))
            if item.get('result') == 'Win': res_item.setForeground(QBrush(QColor("#00ff00")))
            elif item.get('result') == 'Lose': res_item.setForeground(QBrush(QColor("#ff4444")))
            self.hist_table.setItem(row, 1, res_item)
            
            self.hist_table.setItem(row, 2, QTableWidgetItem(item.get('hand', '-')))
            
            amt = item.get('amount', 0)
            amt_str = f"+{amt:,}" if amt > 0 else f"{amt:,}"
            self.hist_table.setItem(row, 3, QTableWidgetItem(amt_str))
            
            for col in range(4):
                self.hist_table.item(row, col).setTextAlignment(Qt.AlignCenter)

class PokerTableWidget(QWidget):
    back_to_menu_signal = pyqtSignal() 
    leave_game_signal = pyqtSignal() 

    def __init__(self, parent=None):
        super().__init__(parent)
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(10)
        
        self.com_card_widgets = []
        self.comm_card_widgets = []
        self.player_card_widgets = []

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()
        painter.fillRect(rect, QColor("#1a1a1a"))
        
        margin = 40
        table_rect = rect.adjusted(margin, margin, -margin, -margin)
        painter.setBrush(QBrush(QColor("#3e2723"))) 
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(table_rect, 100, 100)
        
        felt_margin = 20
        felt_rect = table_rect.adjusted(felt_margin, felt_margin, -felt_margin, -felt_margin)
        gradient = QRadialGradient(felt_rect.center(), felt_rect.width() / 1.5)
        gradient.setColorAt(0, QColor("#006400"))   
        gradient.setColorAt(1, QColor("#004d00"))   
        painter.setBrush(QBrush(gradient))
        painter.drawRoundedRect(felt_rect, 90, 90)

        deck_x = self.width() - 220 
        deck_y = self.height() // 2 - 120 
        
        script_dir = os.path.dirname(os.path.abspath(__file__))
        back_path = os.path.join(script_dir, "cards", "back.png")

        if os.path.exists(back_path):
            pix = QPixmap(back_path).scaled(140, 210, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            painter.drawPixmap(deck_x, deck_y + 4, pix)
            painter.drawPixmap(deck_x - 4, deck_y + 2, pix)
            painter.drawPixmap(deck_x - 8, deck_y, pix)
        else:
            painter.setBrush(QBrush(QColor("darkred")))
            painter.setPen(QColor("white"))
            painter.drawRect(deck_x - 8, deck_y, 140, 210)
            painter.drawText(deck_x + 50, deck_y + 100, "DECK")

class PokerGame(QMainWindow):
    def __init__(self):
        super().__init__()
        self.current_user = None 
        self.data = {}
        self.network = NetworkThread()
        self.network.msg_received.connect(self.on_network_message)
        self.is_online_mode = False
        self.initUI()
        
    def initUI(self):
        self.setWindowTitle('Texas Holdem Pro: Casino Royale')
        self.setGeometry(100, 100, 1600, 900)
        self.setStyleSheet("QMainWindow { background-color: #1a1a1a; }")

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.login_widget = LoginWidget()
        self.stack.addWidget(self.login_widget)

        self.main_menu = MainMenuWidget()
        self.stack.addWidget(self.main_menu)

        self.game_table = PokerTableWidget()
        self.setup_game_ui() 
        self.stack.addWidget(self.game_table)

        self.stats_screen = StatsWidget()
        self.stack.addWidget(self.stats_screen)

        self.rules_screen = RulesWidget()
        self.stack.addWidget(self.rules_screen)

        self.login_widget.login_success_signal.connect(self.on_login_success)

        self.main_menu.start_single_signal.connect(self.start_single_game)
        self.main_menu.start_online_signal.connect(self.start_online_game)
        self.main_menu.show_stats_signal.connect(self.show_stats_page)
        self.main_menu.show_rules_signal.connect(self.show_rules_page) 
        self.main_menu.logout_signal.connect(self.logout)
        self.main_menu.exit_signal.connect(self.close)

        self.game_table.back_to_menu_signal.connect(self.go_to_main_menu)
        self.game_table.leave_game_signal.connect(self.leave_game) # 연결
        self.stats_screen.back_signal.connect(self.go_to_main_menu)
        self.rules_screen.back_signal.connect(self.go_to_main_menu) 

        self.stack.setCurrentIndex(0) 

    def on_login_success(self, username):
        self.current_user = username
        self.load_game_data()
        self.main_menu.update_info(self.current_user, self.data['player_chips'])
        self.stack.setCurrentIndex(1)

    def logout(self):
        self.current_user = None
        self.data = {}
        if self.network.running:
            self.network.running = False
            self.network.terminate()
        self.stack.setCurrentIndex(0)

    # ------------------ 게임 시작 분기 ------------------
    def start_single_game(self):
        self.is_online_mode = False
        self.stack.setCurrentIndex(2)
        self.com_info.setText("COM: 50,000 칩")
        self.debug_checkbox.setVisible(True)
        self.reset_game(initial=True)

    def start_online_game(self):
        host, ok = QInputDialog.getText(self, 'Connect Server', 'Enter Server IP (Default: 127.0.0.1):')
        if not ok: return
        if not host: host = '127.0.0.1'
        
        if self.network.connect_server(self.current_user):
            self.is_online_mode = True
            self.stack.setCurrentIndex(2) 
            self.com_info.setText("Waiting for opponent...")
            self.disable_buttons(True)
            self.debug_checkbox.setVisible(False)
            
            self.reset_game(initial=True)
        else:
            QMessageBox.critical(self, "Connection Error", "서버에 연결할 수 없습니다.\nserver.py가 실행 중인지 확인하세요.")

    def leave_game(self):
        if self.is_online_mode:
            reply = QMessageBox.question(self, 'Surrender?', '정말 게임을 포기하고 나가시겠습니까?\n현재 판돈을 모두 잃게 됩니다.', 
                                         QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if reply == QMessageBox.Yes:
                self.network.send_action("fold") 
                self.network.running = False
                self.network.socket.close() 
                self.go_to_main_menu()
        else:
            self.go_to_main_menu()

    def on_network_message(self, msg):
        msg_type = msg.get('type')
        
        if msg_type == "GAME_START":
            # [NEW] 상대방 파산 체크 (100칩 미만 시 게임 종료)
            opp_chips = msg.get('opponent_chips', 50000)
            if opp_chips < 100:
                QMessageBox.information(self, "Game Over", f"상대방({msg.get('opponent_name')})이 파산하여 게임이 종료됩니다.")
                self.network.running = False
                self.network.terminate()
                self.go_to_main_menu()
                return

            self.com_info.setText(f"{msg.get('opponent_name')}: {opp_chips:,} 칩")
            
            self.reset_game(initial=True)
            
            my_hand_data = msg.get('my_hand')
            self.player_hand = [Card.from_dict(c) for c in my_hand_data]
            
            self.data['player_chips'] = msg.get('my_chips', self.data['player_chips'])
            self.save_game_data()
            self.player_chip_label.setText(f"ME: {self.data['player_chips']:,}")
            
            for i, card in enumerate(self.player_hand):
                self.animate_deal(self.game_table.player_card_widgets[i], card, delay=i*600)
                
            for i in range(2):
                self.animate_deal(self.game_table.com_card_widgets[i], "back", delay=1200 + i*600, is_back=True)
                
            self.pot = msg.get('pot', 0)
            self.pot_label.setText(f"POT: {self.pot:,}")
            self.disable_buttons(True)

        elif msg_type == "YOUR_TURN":
            self.pot = msg.get('pot') 
            self.pot_label.setText(f"POT: {self.pot:,}")
            self.disable_buttons(False)
            self.turn_status_label.setText("YOUR TURN")
            self.turn_status_label.setStyleSheet("color: #00ff00; font-size: 28px; font-weight: bold;")
            
            self.bet_slider.setMaximum(self.data['player_chips'])

        elif msg_type == "WAIT_OPPONENT":
            self.disable_buttons(True)
            self.turn_status_label.setText("Opponent's Turn")
            self.turn_status_label.setStyleSheet("color: #ff9999; font-size: 24px; font-weight: bold;")

        elif msg_type == "NEXT_STAGE":
            board_data = msg.get('board')
            new_cards = msg.get('new_cards', [])
            self.community_cards = [Card.from_dict(c) for c in board_data]
            
            self.pot = msg.get('pot') 
            self.pot_label.setText(f"POT: {self.pot:,}")

            start_idx = len(self.community_cards) - len(new_cards)
            for i, c_data in enumerate(new_cards):
                card_obj = Card.from_dict(c_data)
                target_widget = self.game_table.comm_card_widgets[start_idx + i]
                self.animate_deal(target_widget, card_obj, delay=i*600)
            
            self.update_hand_status()
            self.calc_win_rate()

        elif msg_type == "OPPONENT_ACTION":
            act = msg.get('action')
            amt = msg.get('amount')
            if act == 'fold':
                pass 
            elif act in ['call', 'raise', 'allin']:
                pass
                
            self.pot += amt
            self.pot_label.setText(f"POT: {self.pot:,}")

        elif msg_type == "SHOWDOWN_RESULT":
            p0 = [Card.from_dict(c) for c in msg.get('p0_hand')]
            p1 = [Card.from_dict(c) for c in msg.get('p1_hand')]
            winner = msg.get('winner')
            
            my_card_str = str(self.player_hand[0])
            opponent_hand = []
            if str(p0[0]) == my_card_str: opponent_hand = p1
            else: opponent_hand = p0

            for i, card in enumerate(opponent_hand):
                 self.game_table.com_card_widgets[i].set_card_image(card)
            
            if winner == self.current_user:
                self.data['player_chips'] += self.pot
            elif winner == "Draw":
                self.data['player_chips'] += self.pot // 2
            
            self.save_game_data()
            
            if self.is_online_mode:
                self.show_auto_close_message("Result", f"Winner is {winner}!\n(Next game in 3s)", 
                                             callback=lambda: self.check_bankruptcy_and_reset())
            else:
                QMessageBox.information(self, "Result", f"Winner is {winner}!")
                self.check_bankruptcy()
                self.reset_game(initial=True) 

        elif msg_type == "GAME_OVER_FOLD":
            winner = msg.get('winner')
            if winner == self.current_user:
                self.data['player_chips'] += self.pot
            
            self.save_game_data()
            self.check_bankruptcy()

            if self.is_online_mode:
                self.show_auto_close_message("Game Over", f"Winner is {winner}!\n(Next game in 3s)",
                                             callback=lambda: self.check_bankruptcy_and_reset())
            else:
                QMessageBox.information(self, "Game Over", f"Winner is {winner}!")
                self.check_bankruptcy()
                self.reset_game(initial=True) 

    def show_auto_close_message(self, title, text, callback=None):
        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(title)
        msg_box.setText(text)
        msg_box.setStandardButtons(QMessageBox.NoButton)
        msg_box.show()

        def close_and_continue():
            msg_box.accept()
            if callback:
                callback()

        QTimer.singleShot(3000, close_and_continue)

    def check_bankruptcy(self):
        if self.data['player_chips'] < 100:
            QMessageBox.critical(self, "Bankruptcy", "칩이 부족하여 게임을 더 이상 진행할 수 없습니다.\n(메뉴로 이동)")
            if self.is_online_mode:
                self.network.running = False
                self.network.terminate()
            self.data['player_chips'] = 50000 
            self.save_game_data()
            self.go_to_main_menu()
            return True 
        return False 

    def check_bankruptcy_and_reset(self):
        if not self.check_bankruptcy():
            self.reset_game(initial=True)
            self.com_info.setText("Waiting for next hand...")

    # ------------------ UI 구성 (게임 화면) ------------------
    def setup_game_ui(self):
        layout = self.game_table.main_layout

        top_bar = QFrame()
        top_bar.setStyleSheet("background-color: rgba(0, 0, 0, 150); border-bottom: 2px solid #444;")
        top_bar.setFixedHeight(80) 
        top_layout = QHBoxLayout(top_bar)
        
        self.btn_quit = QPushButton("Menu")
        self.btn_quit.setStyleSheet("color: white; font-weight: bold; background: #d9534f; border: 2px solid #c9302c; padding: 10px 20px; border-radius: 8px; font-size: 16px;")
        self.btn_quit.clicked.connect(self.game_table.leave_game_signal.emit)
        top_layout.addWidget(self.btn_quit)

        self.stats_label = QLabel("Record: 0W 0L")
        self.stats_label.setStyleSheet("color: white; font-size: 20px; font-weight: bold; margin-left: 30px;")
        top_layout.addWidget(self.stats_label)

        self.pl_label = QLabel("P/L: 0")
        self.pl_label.setStyleSheet("font-size: 20px; font-weight: bold; margin-left: 20px;")
        top_layout.addWidget(self.pl_label)

        top_layout.addStretch(1)

        self.debug_checkbox = QCheckBox("Show COM Cards")
        self.debug_checkbox.setStyleSheet("color: #bbb; font-weight: bold; font-size: 16px;")
        self.debug_checkbox.stateChanged.connect(self.update_gui)
        top_layout.addWidget(self.debug_checkbox)
        
        top_layout.addSpacing(30)

        self.com_pl_label = QLabel("P/L: 0")
        self.com_pl_label.setStyleSheet("font-size: 20px; font-weight: bold; margin-right: 20px;")
        top_layout.addWidget(self.com_pl_label)

        self.com_info = QLabel("COM: 0 칩")
        self.com_info.setStyleSheet("color: #FFD700; font-size: 24px; font-weight: bold; margin-right: 30px;")
        top_layout.addWidget(self.com_info)
        
        layout.addWidget(top_bar)

        game_area = QVBoxLayout()
        game_area.setContentsMargins(60, 30, 60, 30)

        # COM Cards
        com_layout = QHBoxLayout()
        com_layout.addStretch(1)
        self.com_bet_label = QLabel("Bet: 0")
        self.com_bet_label.setStyleSheet("color: #ff9999; font-size: 20px; font-weight: bold; padding: 5px;")
        self.com_bet_label.setFixedWidth(150)
        self.com_bet_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        com_layout.addWidget(self.com_bet_label)
        com_layout.addSpacing(15)

        self.game_table.com_card_widgets = [ResizableCard() for _ in range(2)]
        for w in self.game_table.com_card_widgets:
            w.setFixedSize(120, 180)
            com_layout.addWidget(w)
            com_layout.addSpacing(15)
        com_layout.addStretch(1)
        game_area.addLayout(com_layout)
        game_area.addStretch(1)

        # Center
        center_layout = QVBoxLayout()
        self.pot_label = QLabel("POT: 0")
        self.pot_label.setStyleSheet("""
            color: #FFD700; font-size: 36px; font-weight: bold; 
            background-color: rgba(0,0,0,100); border-radius: 20px; padding: 15px 40px;
        """)
        self.pot_label.setAlignment(Qt.AlignCenter)
        pot_wrapper = QHBoxLayout()
        pot_wrapper.addStretch(1)
        pot_wrapper.addWidget(self.pot_label)
        pot_wrapper.addStretch(1)
        center_layout.addLayout(pot_wrapper)
        center_layout.addSpacing(30)

        comm_card_layout = QHBoxLayout()
        comm_card_layout.addStretch(1)
        self.game_table.comm_card_widgets = [ResizableCard() for _ in range(5)]
        for w in self.game_table.comm_card_widgets:
            w.setFixedSize(130, 195)
            comm_card_layout.addWidget(w)
            comm_card_layout.addSpacing(15)
        comm_card_layout.addStretch(1)
        center_layout.addLayout(comm_card_layout)
        game_area.addLayout(center_layout)
        game_area.addStretch(1)

        # Player Cards
        player_area_layout = QVBoxLayout()
        
        self.hand_status_label = QLabel("High Card")
        self.hand_status_label.setStyleSheet("color: #aaa; font-size: 20px; font-weight: bold; text-transform: uppercase;")
        self.hand_status_label.setAlignment(Qt.AlignCenter)
        player_area_layout.addWidget(self.hand_status_label)
        
        p_card_layout = QHBoxLayout()
        p_card_layout.addStretch(1)
        self.game_table.player_card_widgets = [ResizableCard() for _ in range(2)]
        for w in self.game_table.player_card_widgets:
            w.setFixedSize(140, 210)
            w.setStyleSheet("border: 3px solid #00ffff; border-radius: 12px;") 
            p_card_layout.addWidget(w)
            p_card_layout.addSpacing(20)
            
        p_card_layout.addSpacing(15)
        
        self.player_bet_label = QLabel("Bet: 0")
        self.player_bet_label.setStyleSheet("color: #99ccff; font-size: 20px; font-weight: bold; padding: 5px;")
        self.player_bet_label.setFixedWidth(150)
        self.player_bet_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        p_card_layout.addWidget(self.player_bet_label)

        p_card_layout.addStretch(1)
        player_area_layout.addLayout(p_card_layout)
        game_area.addLayout(player_area_layout)
        layout.addLayout(game_area)

        # Bottom Control
        control_panel = QFrame()
        control_panel.setFixedHeight(160)
        control_panel.setStyleSheet("""
            QFrame { background-color: #222; border-top: 4px solid #FFD700; }
            QLabel { color: white; font-weight: bold; }
        """)
        cp_layout = QVBoxLayout(control_panel)
        cp_layout.setContentsMargins(40, 20, 40, 20)

        self.win_rate_bar = QProgressBar()
        self.win_rate_bar.setFixedHeight(20) 
        self.win_rate_bar.setStyleSheet("""
            QProgressBar { background-color: #444; border-radius: 10px; font-weight: bold; }
            QProgressBar::chunk { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #00b09b, stop:1 #96c93d); border-radius: 10px; }
        """)
        self.win_rate_bar.setFormat(" Win Rate %p% ")
        self.win_rate_bar.setAlignment(Qt.AlignCenter)
        cp_layout.addWidget(self.win_rate_bar)

        btn_layout = QHBoxLayout()
        
        left_info_layout = QVBoxLayout()
        self.turn_status_label = QLabel("WAITING")
        self.turn_status_label.setStyleSheet("color: #888; font-size: 24px; font-weight: bold;")
        
        self.player_chip_label = QLabel("ME: 0")
        self.player_chip_label.setStyleSheet("font-size: 28px; color: #00ffff;")
        
        left_info_layout.addWidget(self.turn_status_label)
        left_info_layout.addWidget(self.player_chip_label)
        
        btn_layout.addLayout(left_info_layout)
        btn_layout.addStretch(1)

        self.bet_slider = QSlider(Qt.Horizontal)
        self.bet_slider.setFixedWidth(300) 
        self.bet_slider.setMinimum(100)
        self.bet_slider.setMaximum(1000)
        self.bet_slider.setValue(1000)
        self.bet_slider.valueChanged.connect(self.update_bet_btn_text)
        self.bet_slider.setStyleSheet("""
            QSlider::groove:horizontal { height: 12px; background: #555; border-radius: 6px; }
            QSlider::handle:horizontal { background: #ffd700; width: 30px; margin: -9px 0; border-radius: 15px; }
        """)
        btn_layout.addWidget(self.bet_slider)
        btn_layout.addSpacing(30)

        self.btn_fold = QPushButton("FOLD")
        self.btn_check = QPushButton("CHECK")
        self.btn_raise = QPushButton("RAISE")
        self.btn_allin = QPushButton("ALL-IN")
        
        btn_style = """
            QPushButton { border-radius: 15px; font-size: 18px; font-weight: bold; padding: 10px; color: white; }
            QPushButton:disabled { background-color: #555; color: #888; }
        """
        self.btn_fold.setStyleSheet(btn_style + "background-color: #d9534f;")
        self.btn_check.setStyleSheet(btn_style + "background-color: #5bc0de;")
        self.btn_raise.setStyleSheet(btn_style + "background-color: #5cb85c;")
        self.btn_allin.setStyleSheet(btn_style + "background-color: #f0ad4e; color: black;")
        
        self.btn_fold.setFixedSize(130, 60)
        self.btn_check.setFixedSize(130, 60)
        self.btn_raise.setFixedSize(160, 60)
        self.btn_allin.setFixedSize(130, 60)

        self.btn_fold.clicked.connect(self.action_fold)
        self.btn_check.clicked.connect(self.action_check)
        self.btn_raise.clicked.connect(self.action_raise)
        self.btn_allin.clicked.connect(self.action_allin)

        btn_layout.addWidget(self.btn_fold)
        btn_layout.addWidget(self.btn_check)
        btn_layout.addWidget(self.btn_raise)
        btn_layout.addWidget(self.btn_allin)

        btn_layout.addSpacing(30)

        self.player_pl_label = QLabel("P/L: 0")
        self.player_pl_label.setStyleSheet("font-size: 20px; font-weight: bold; margin-left: 5px;")
        btn_layout.addWidget(self.player_pl_label)

        cp_layout.addLayout(btn_layout)
        layout.addWidget(control_panel)

    def start_single_game(self):
        self.stack.setCurrentIndex(2)
        self.reset_game(initial=True)

    def show_stats_page(self):
        self.load_game_data()
        self.stats_screen.update_stats(self.data)
        self.stack.setCurrentIndex(3)

    def show_rules_page(self): 
        self.stack.setCurrentIndex(4)

    def go_to_main_menu(self):
        self.load_game_data()
        self.main_menu.update_info(self.current_user, self.data['player_chips'])
        self.stack.setCurrentIndex(1)

    # ------------------ 데이터 관리 ------------------

    def get_data_filename(self):
        if not self.current_user: return "stats.json"
        return f"data_{self.current_user}.json"

    def load_game_data(self):
        filename = self.get_data_filename()
        try:
            with open(filename, "r") as f:
                self.data = json.load(f)
            if 'history' not in self.data: self.data['history'] = []
            if 'hand_stats' not in self.data: self.data['hand_stats'] = {}
            if 'player_chips' not in self.data: self.data['player_chips'] = 50000
        except FileNotFoundError:
            self.data = {
                "player_chips": 50000, 
                "com_chips": 50000, 
                "wins": 0, 
                "losses": 0,
                "history": [], 
                "hand_stats": {} 
            }
            self.save_game_data()

    def save_game_data(self):
        if not self.data: return
        filename = self.get_data_filename()
        with open(filename, "w") as f:
            json.dump(self.data, f)
            
        self.stats_label.setText(f"🏆 Record: {self.data['wins']}W {self.data['losses']}L")
        self.player_chip_label.setText(f"ME: {self.data['player_chips']:,}")
        # 싱글 모드일 때만 저장된 com_chips 사용, 온라인은 서버값 사용
        if not self.is_online_mode:
            self.com_info.setText(f"COM: {self.data['com_chips']:,} 칩")

    def reset_game(self, initial=False):
        # 초기화: 카드 및 테이블 UI 완전 삭제
        for w in self.game_table.player_card_widgets + self.game_table.comm_card_widgets + self.game_table.com_card_widgets:
            w.clear()
            w.setPixmap(QPixmap()) 
            w.setText("")
            w.setStyleSheet("background: transparent;")
        
        # 게임 시작 전 파산 체크 (칩 < 100이면 진행 불가)
        if self.data['player_chips'] < 100:
            if self.check_bankruptcy(): return

        if self.is_online_mode:
            # 온라인은 서버 신호 대기 (여기서 로직 끝)
            if not initial: return
        
        # === 이하 싱글 플레이 전용 로직 ===
        if not self.is_online_mode:
            if self.data['com_chips'] <= 0: # COM 파산 체크
                self.data['com_chips'] = 50000
                QMessageBox.information(self, "Info", "COM이 파산하여 칩을 충전했습니다.")

            self.deck = Deck()
            self.player_hand = [self.deck.draw(), self.deck.draw()]
            self.com_hand = [self.deck.draw(), self.deck.draw()]
            self.community_cards = []
            self.pot = 0
            self.stage = 0 
            self.player_bet_round = 0
            self.com_bet_round = 0
            self.player_bet_total = 100
            self.com_bet_total = 100

            # 싱글 블라인드 처리
            blind = 100
            self.data['player_chips'] -= blind
            self.data['com_chips'] -= blind
            self.pot += blind * 2
            self.save_game_data() # 저장

            self.pot_label.setText(f"POT: {self.pot:,}")
            self.update_hand_status()
            self.bet_slider.setMaximum(self.data['player_chips'])
            self.update_labels_only()
            
            self.player_bet_label.setText("Bet: 100")
            self.com_bet_label.setText("Bet: 100")
            self.turn_status_label.setText("YOUR TURN") # 싱글은 플레이어 선

            if not initial:
                self.animate_deal(self.game_table.player_card_widgets[0], self.player_hand[0], delay=0)
                self.animate_deal(self.game_table.player_card_widgets[1], self.player_hand[1], delay=600)
                self.animate_deal(self.game_table.com_card_widgets[0], self.com_hand[0], delay=1200, is_back=True)
                self.animate_deal(self.game_table.com_card_widgets[1], self.com_hand[1], delay=1800, is_back=True)
            else:
                self.update_gui() 

            self.calc_win_rate()

    def update_labels_only(self):
        self.player_bet_label.setText(f"Bet: {self.player_bet_total:,}")
        self.com_bet_label.setText(f"Bet: {self.com_bet_total:,}")
        self.player_chip_label.setText(f"ME: {self.data['player_chips']:,}")
        if not self.is_online_mode:
            self.com_info.setText(f"COM: {self.data['com_chips']:,} 칩")
        
        initial_chips = 50000
        p_pl = self.data['player_chips'] - initial_chips
        p_color = "#00ff00" if p_pl >= 0 else "#ff4444"
        p_sign = "+" if p_pl > 0 else ""
        self.player_pl_label.setText(f"P/L: <span style='color:{p_color}'>{p_sign}{p_pl:,}</span>")

        c_pl = self.data['com_chips'] - initial_chips
        c_color = "#00ff00" if c_pl >= 0 else "#ff4444"
        c_sign = "+" if c_pl > 0 else ""
        self.com_pl_label.setText(f"P/L: <span style='color:{c_color}'>{c_sign}{c_pl:,}</span>")

    def update_gui(self):
        for i, card in enumerate(self.player_hand):
            if i < len(self.game_table.player_card_widgets):
                self.game_table.player_card_widgets[i].set_card_image(card)

        for i in range(5):
            if i < len(self.community_cards):
                self.game_table.comm_card_widgets[i].set_card_image(self.community_cards[i])
            else:
                self.game_table.comm_card_widgets[i].clear()
                self.game_table.comm_card_widgets[i].setText("")
                self.game_table.comm_card_widgets[i].setStyleSheet("background: transparent;")

        is_debug = self.debug_checkbox.isChecked()
        for i, card in enumerate(self.com_hand):
            if i < len(self.game_table.com_card_widgets):
                if self.stage == 4 or is_debug:
                    self.game_table.com_card_widgets[i].set_card_image(card)
                else:
                    script_dir = os.path.dirname(os.path.abspath(__file__))
                    back_path = os.path.join(script_dir, "cards", "back.png")
                    if os.path.exists(back_path):
                        self.game_table.com_card_widgets[i].set_card_image(back_path)
                    else:
                        self.game_table.com_card_widgets[i].set_card_image("back")

        self.pot_label.setText(f"POT: {self.pot:,}")
        self.update_hand_status()
        self.bet_slider.setMaximum(self.data['player_chips'])
        self.update_labels_only()

    def update_hand_status(self):
        current = self.player_hand + self.community_cards
        rank, _ = HandEvaluator.evaluate(current)
        self.hand_status_label.setText(HAND_RANKS_MAP.get(rank, 'High Card'))

    def update_bet_btn_text(self):
        val = self.bet_slider.value()
        self.btn_raise.setText(f"Raise {val:,}")

    def animate_deal(self, target_widget, card_obj, delay=0, is_back=False):
        flyer = QLabel(self.game_table) 
        
        script_dir = os.path.dirname(os.path.abspath(__file__))
        back_path = os.path.join(script_dir, "cards", "back.png")
        
        if is_back or not card_obj:
            if os.path.exists(back_path):
                pixmap = QPixmap(back_path)
                flyer.setPixmap(pixmap.scaled(target_widget.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                flyer.setStyleSheet("background-color: darkred; border: 2px solid white; border-radius: 5px;")
        else:
            path = card_obj.get_image_path()
            if os.path.exists(path):
                pixmap = QPixmap(path)
                flyer.setPixmap(pixmap.scaled(target_widget.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            else:
                flyer.setStyleSheet("border: 1px dashed white;")
        
        flyer.resize(target_widget.size())
        start_pos = QPoint(self.game_table.width() - 220, self.game_table.height() // 2 - 120)
        end_pos = target_widget.mapTo(self.game_table, QPoint(0, 0))

        flyer.move(start_pos)
        flyer.show()

        anim = QPropertyAnimation(flyer, b"pos", self.game_table)
        anim.setDuration(600) 
        anim.setStartValue(start_pos)
        anim.setEndValue(end_pos)
        anim.setEasingCurve(QEasingCurve.OutCubic)

        def on_finished():
            flyer.deleteLater()
            is_debug = self.debug_checkbox.isChecked()
            if is_back and not is_debug:
                if os.path.exists(back_path):
                    target_widget.set_card_image(back_path)
                else:
                    target_widget.set_card_image("back")
            else:
                target_widget.set_card_image(card_obj)
        
        anim.finished.connect(on_finished)
        QTimer.singleShot(delay, anim.start)

    def calc_win_rate(self):
        self.sim_thread = MonteCarloSimulator(self.player_hand, self.community_cards)
        self.sim_thread.result_ready.connect(lambda r: self.win_rate_bar.setValue(int(r)))
        self.sim_thread.start()

    def next_stage(self):
        self.stage += 1
        self.player_bet_round = 0
        self.com_bet_round = 0
        
        if self.stage == 1:
            new_cards = [self.deck.draw() for _ in range(3)]
            self.community_cards.extend(new_cards)
            self.animate_deal(self.game_table.comm_card_widgets[0], self.community_cards[0], delay=0)
            self.animate_deal(self.game_table.comm_card_widgets[1], self.community_cards[1], delay=600)
            self.animate_deal(self.game_table.comm_card_widgets[2], self.community_cards[2], delay=1200)
        
        elif self.stage == 2:
            card = self.deck.draw()
            self.community_cards.append(card)
            self.animate_deal(self.game_table.comm_card_widgets[3], card, delay=0)
            
        elif self.stage == 3:
            card = self.deck.draw()
            self.community_cards.append(card)
            self.animate_deal(self.game_table.comm_card_widgets[4], card, delay=0)
            
        elif self.stage == 4: 
            self.showdown()
            return

        self.pot_label.setText(f"POT: {self.pot:,}")
        self.update_hand_status()
        self.calc_win_rate()
        
        self.com_info.setText("COM is thinking...")
        self.disable_buttons(True)
        QTimer.singleShot(2000, self.ai_turn)

    def ai_turn(self):
        if self.is_online_mode: return

        sim = MonteCarloSimulator(self.com_hand, self.community_cards)
        com_rank, _ = HandEvaluator.evaluate(self.com_hand + self.community_cards)
        aggression = random.randint(0, 100)
        action = "check"

        if com_rank >= 2: 
            if aggression > 30: action = "raise"
        elif com_rank == 1: 
            if aggression > 60: action = "raise"
            else: action = "call"
        else: 
            if aggression > 90: action = "raise"
            elif aggression > 40: action = "check"
            else: action = "fold"

        diff = self.player_bet_round - self.com_bet_round
        
        if diff > 0:
            if action == "fold":
                self.end_hand("Player", "COM Folded")
                self.disable_buttons(False)
                return
            elif action == "raise" or action == "call":
                call_amt = min(diff, self.data['com_chips'])
                self.data['com_chips'] -= call_amt
                self.pot += call_amt
                self.com_bet_round += call_amt
                self.com_bet_total += call_amt
                self.com_info.setText("COM Called")
        else:
            if action == "raise":
                bet = min(1000, self.data['com_chips'])
                self.data['com_chips'] -= bet
                self.pot += bet
                self.com_bet_round += bet
                self.com_bet_total += bet
                self.com_info.setText("COM Raised 1000")
            else:
                self.com_info.setText("COM Checked")

        self.save_game_data()
        self.pot_label.setText(f"POT: {self.pot:,}") 
        self.disable_buttons(False)
        self.update_gui() 

    def action_check(self):
        if self.is_online_mode:
            self.network.send_action("call", 0) 
            self.disable_buttons(True)
            return

        diff = self.com_bet_round - self.player_bet_round
        if diff > 0:
            if self.data['player_chips'] >= diff:
                self.data['player_chips'] -= diff
                self.pot += diff
                self.player_bet_round += diff
                self.player_bet_total += diff
                self.next_stage()
            else:
                self.action_allin()
        else:
            self.next_stage()
        self.save_game_data()

    def action_raise(self):
        bet = self.bet_slider.value()
        current_chips = self.data['player_chips']
        if bet > current_chips:
            bet = current_chips 

        if self.is_online_mode:
            self.network.send_action("raise", bet)
            self.data['player_chips'] -= bet 
            self.player_chip_label.setText(f"ME: {self.data['player_chips']:,}")
            self.disable_buttons(True)
            return

        diff = self.com_bet_round - self.player_bet_round
        total_needed = diff + bet
        
        if self.data['player_chips'] >= total_needed:
            self.data['player_chips'] -= total_needed
            self.pot += total_needed
            self.player_bet_round += total_needed
            self.player_bet_total += total_needed
            self.save_game_data()
            self.next_stage()
        else:
            QMessageBox.warning(self, "Warning", "칩이 부족합니다.")

    def action_allin(self):
        amt = self.data['player_chips']
        if self.is_online_mode:
            self.network.send_action("allin", amt)
            self.data['player_chips'] = 0 
            self.player_chip_label.setText(f"ME: 0")
            self.disable_buttons(True)
            return

        self.data['player_chips'] = 0
        self.pot += amt
        self.player_bet_round += amt
        self.player_bet_total += amt
        self.save_game_data()
        self.next_stage()

    def action_fold(self):
        if self.is_online_mode:
            self.network.send_action("fold")
            self.disable_buttons(True)
            return

        self.data['com_chips'] += self.pot
        self.end_hand("COM", "You Folded")

    def showdown(self):
        self.update_gui()
        p_rank, _ = HandEvaluator.evaluate(self.player_hand + self.community_cards)
        c_rank, _ = HandEvaluator.evaluate(self.com_hand + self.community_cards)
        
        winner = "Draw"
        if p_rank > c_rank: winner = "Player"
        elif c_rank > p_rank: winner = "COM"
        
        if winner == "Player":
            self.data['player_chips'] += self.pot
            self.data['wins'] += 1
            msg = "You Win!"
        elif winner == "COM":
            self.data['com_chips'] += self.pot
            self.data['losses'] += 1
            msg = "You Lose!"
        else:
            self.data['player_chips'] += self.pot // 2
            self.data['com_chips'] += self.pot // 2
            msg = "Draw!"
            
        self.end_hand(winner, msg)

    def end_hand(self, winner, msg):
        current_date = datetime.now().strftime("%Y-%m-%d %H:%M")
        hand_rank, _ = HandEvaluator.evaluate(self.player_hand + self.community_cards)
        hand_name = HAND_RANKS_MAP.get(hand_rank, "High Card")

        amount_change = 0
        result_str = "Draw"
        
        if winner == "Player":
            amount_change = self.pot - self.player_bet_total
            result_str = "Win"
        elif winner == "COM":
            amount_change = -self.player_bet_total
            result_str = "Lose"
        else:
            amount_change = (self.pot // 2) - self.player_bet_total
        
        history_entry = {
            "date": current_date,
            "result": result_str,
            "hand": hand_name,
            "amount": amount_change
        }
        self.data['history'].append(history_entry)

        if hand_name not in self.data['hand_stats']:
            self.data['hand_stats'][hand_name] = {"count": 0, "wins": 0}
        
        self.data['hand_stats'][hand_name]['count'] += 1
        if winner == "Player":
            self.data['hand_stats'][hand_name]['wins'] += 1

        self.save_game_data()
        
        for i, card in enumerate(self.com_hand):
             self.game_table.com_card_widgets[i].set_card_image(card)
        
        QMessageBox.information(self, "Result", f"{msg}\nWinner: {winner}")
        self.reset_game()

    def disable_buttons(self, disabled):
        self.btn_check.setDisabled(disabled)
        self.btn_fold.setDisabled(disabled)
        self.btn_raise.setDisabled(disabled)
        self.btn_allin.setDisabled(disabled)

if __name__ == '__main__':
    app = QApplication(sys.argv)
    game = PokerGame()
    game.show()
    sys.exit(app.exec_())