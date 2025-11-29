# main.py
import sys
import os
import random
import json
from datetime import datetime

# [필수] PyQt5 플러그인 경로 설정
import PyQt5
plugin_path = os.path.join(os.path.dirname(PyQt5.__file__), 'Qt5', 'plugins')
os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = plugin_path

# [수정] QProgressBar, QInputDialog 추가
from PyQt5.QtWidgets import (QApplication, QMainWindow, QStackedWidget, QMessageBox, 
                             QLabel, QHBoxLayout, QVBoxLayout, QPushButton, QSlider, 
                             QCheckBox, QFrame, QProgressBar, QInputDialog)
from PyQt5.QtGui import QPixmap
from PyQt5.QtCore import Qt, QTimer, QPropertyAnimation, QEasingCurve, QPoint

# Import Modules
from constants import HAND_RANKS_MAP
from core import Card, Deck, HandEvaluator
from ai import MonteCarloSimulator
from network import NetworkThread
from gui import (LoginWidget, MainMenuWidget, PokerTableWidget, 
                 StatsWidget, RulesWidget, ResizableCard)

class PokerGame(QMainWindow):
    def __init__(self):
        super().__init__()
        self.current_user = None 
        self.data = {}
        
        self.player_bet_total = 0
        self.com_bet_total = 0
        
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
        self.game_table.leave_game_signal.connect(self.leave_game)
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
            opp_name = msg.get('opponent_name')
            opp_chips = msg.get('opponent_chips', 50000)
            
            self.data['com_chips'] = opp_chips 

            if opp_chips < 100:
                 QMessageBox.information(self, "Game Over", f"상대방({opp_name})이 파산하여 게임이 종료됩니다.")
                 self.network.running = False
                 self.network.terminate()
                 self.go_to_main_menu()
                 return

            self.com_info.setText(f"{opp_name}: {opp_chips:,} 칩")
            
            self.reset_game(initial=True)
            
            my_hand_data = msg.get('my_hand')
            self.player_hand = [Card.from_dict(c) for c in my_hand_data]
            
            server_my_chips = msg.get('my_chips')
            if server_my_chips is not None:
                self.data['player_chips'] = server_my_chips
            
            self.save_game_data()
            self.update_labels_only()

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
            
            self.data['player_chips'] = msg.get('my_chips', self.data['player_chips'])
            self.data['com_chips'] = msg.get('opponent_chips', self.data['com_chips'])
            self.update_labels_only() 

            self.disable_buttons(False)
            self.turn_status_label.setText("YOUR TURN")
            self.turn_status_label.setStyleSheet("color: #00ff00; font-size: 28px; font-weight: bold;")
            
            call_amt = msg.get('call_amount', 0)
            if call_amt > 0:
                self.btn_check.setText(f"CALL {call_amt:,}")
                self.btn_check.setStyleSheet("""
                    QPushButton { border-radius: 15px; font-size: 18px; font-weight: bold; padding: 10px; color: white; background-color: #5bc0de; }
                    QPushButton:hover { background-color: #31b0d5; }
                """)
            else:
                self.btn_check.setText("CHECK")
                self.btn_check.setStyleSheet("""
                    QPushButton { border-radius: 15px; font-size: 18px; font-weight: bold; padding: 10px; color: white; background-color: #5bc0de; }
                    QPushButton:hover { background-color: #31b0d5; }
                """)
            
            self.bet_slider.setMaximum(self.data['player_chips'])

        elif msg_type == "WAIT_OPPONENT":
            self.disable_buttons(True)
            self.turn_status_label.setText("Opponent's Turn")
            self.turn_status_label.setStyleSheet("color: #ff9999; font-size: 24px; font-weight: bold;")
            self.btn_check.setText("CHECK") 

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
            
            opp_chips_left = msg.get('opponent_chips')
            if opp_chips_left is not None:
                self.data['com_chips'] = opp_chips_left
                self.update_labels_only()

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
            
            self.update_labels_only()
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
            
            self.update_labels_only()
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
        # [수정] 게임 초기화 시, 모드와 상관없이 베팅 금액 변수 초기화
        self.player_bet_total = 0
        self.com_bet_total = 0

        # [요구사항] 초기화: 카드 및 테이블 UI 완전 삭제
        for w in self.game_table.player_card_widgets + self.game_table.comm_card_widgets + self.game_table.com_card_widgets:
            w.clear()
            w.setPixmap(QPixmap()) 
            w.setText("")
            w.setStyleSheet("background: transparent;")
            
        # [요구사항] 족보 텍스트 숨김
        self.hand_status_label.setText("")
        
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
            
            # 싱글 블라인드 처리 (변수에 값 할당)
            self.player_bet_total = 100
            self.com_bet_total = 100

            blind = 100
            self.data['player_chips'] -= blind
            self.data['com_chips'] -= blind
            self.pot += blind * 2
            self.save_game_data() # 저장

            self.pot_label.setText(f"POT: {self.pot:,}")
            # 싱글은 시작하자마자 카드 받으므로 바로 표시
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
        if not self.player_hand:
            self.hand_status_label.setText("")
            return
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