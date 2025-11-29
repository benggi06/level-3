# network.py
import socket
import json
from PyQt5.QtCore import QThread, pyqtSignal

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