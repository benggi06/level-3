# gui.py
import os
import json
from datetime import datetime, timedelta

from PyQt5.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, 
                             QMessageBox, QProgressBar, QSlider, QFrame, QSizePolicy, QCheckBox,
                             QGraphicsDropShadowEffect, QTabWidget, QTableWidget, QTableWidgetItem, 
                             QHeaderView, QAbstractItemView, QLineEdit, QScrollArea, QTextEdit)
from PyQt5.QtGui import QPixmap, QColor, QPainter, QBrush, QRadialGradient
from PyQt5.QtCore import Qt, pyqtSignal

from core import Card
from constants import HAND_RANKS_MAP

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
            btn.setFixedSize(500, 80)
            btn.clicked.connect(callback)
            return btn

        self.btn_online = create_btn("♠ Online Match", self.start_online_signal.emit)
        self.btn_single = create_btn("♣ vs Computer", self.start_single_signal.emit)
        self.btn_rules = create_btn("🂠 Game Rules", self.show_rules_signal.emit) 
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