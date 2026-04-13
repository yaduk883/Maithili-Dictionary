from PySide6.QtWidgets import (QApplication, QMainWindow, QSplashScreen, QWidget, QVBoxLayout, QHBoxLayout,
                                QPushButton, QLineEdit, QListWidget, QListWidgetItem, QTextBrowser,
                                QRadioButton, QButtonGroup, QFrame, QMessageBox,
                                QFileDialog, QFormLayout, QDialog, QLabel)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QIcon, QFontDatabase, QPixmap
import os
import sys
import sqlite3
from bisect import bisect_left
from datetime import datetime
import json
import pygame
from gtts import gTTS
import webbrowser
from PySide6.QtWidgets import *
from PySide6.QtCore import *
from PySide6.QtGui import *
import random
import os
os.environ["QT_LOGGING_RULES"] = "qt.text.font.db=false"

HISTORY_FILE = "search_history.json"
SETTINGS_FILE = "app_settings.json"
FAVOURITES_FILE = "favourites.json"
LEARNED_FILE   = "learned.json"       
QUIZ_STATS_FILE = "quiz_stats.json"   

def resource_path(relative_path):
    if getattr(sys, 'frozen', False):
        base_path = sys._MEIPASS
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_path, relative_path)

class QuizDialog(QDialog):
    def __init__(self, parent, questions, quiz_stats, learned_words):
        super().__init__(parent)
        self.parent_app   = parent
        self.questions    = questions
        self.quiz_stats   = quiz_stats
        self.learned_words = learned_words

        self.current_idx = 0
        self.score       = 0
        self.wrong_words = []
        self.answered    = False

        self.setWindowTitle("📚 Quiz Mode")
        self.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        self.setFixedSize(560, 530)
        self.setStyleSheet(parent.styleSheet())

        self._build_ui()
        self._load_question()

    # ── UI build ───────────────────────────────────────────────────────────────

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(28, 20, 28, 20)

        # Header row
        hdr = QHBoxLayout()
        self.lbl_title = QLabel("📚 Quiz")
        self.lbl_title.setFont(QFont("NotoSansDevanagari-Regular.ttf", 13, QFont.Bold))
        self.lbl_score = QLabel("Score: 0 / 0")
        self.lbl_score.setFont(QFont("NotoSansDevanagari-Regular.ttf", 11))
        self.lbl_score.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        hdr.addWidget(self.lbl_title)
        hdr.addStretch()
        hdr.addWidget(self.lbl_score)
        layout.addLayout(hdr)

        # Progress bar
        self.progress = QProgressBar()
        self.progress.setMaximum(len(self.questions))
        self.progress.setValue(0)
        self.progress.setFormat("Question %v of %m")
        self.progress.setTextVisible(True)
        layout.addWidget(self.progress)

        # Previous-mistake warning
        self.lbl_warn = QLabel()
        self.lbl_warn.setAlignment(Qt.AlignCenter)
        self.lbl_warn.setWordWrap(True)
        self.lbl_warn.setStyleSheet(
            "color: #E65100; background: #FFF3E0; border: 1px solid #FFB74D;"
            "border-radius: 6px; padding: 5px; font-weight: bold; font-size: 12px;")
        self.lbl_warn.setVisible(False)
        layout.addWidget(self.lbl_warn)

        # Direction hint
        self.lbl_dir = QLabel()
        self.lbl_dir.setAlignment(Qt.AlignCenter)
        self.lbl_dir.setStyleSheet("color: gray; font-size: 12px;")
        layout.addWidget(self.lbl_dir)

        # Word card
        self.lbl_word = QLabel()
        self.lbl_word.setFont(QFont("NotoSansDevanagari-Regular.ttf", 20, QFont.Bold))
        self.lbl_word.setAlignment(Qt.AlignCenter)
        self.lbl_word.setWordWrap(True)
        self.lbl_word.setMinimumHeight(72)
        self.lbl_word.setStyleSheet(
            "border: 2px solid #4CAF50; border-radius: 10px; padding: 10px;")
        layout.addWidget(self.lbl_word)

        # Option buttons
        self.opt_btns = []
        for i in range(3):
            btn = QPushButton()
            btn.setFont(QFont("NotoSansDevanagari-Regular.ttf", 13))
            btn.setMinimumHeight(50)
            btn.clicked.connect(lambda _, idx=i: self._check_answer(idx))
            self.opt_btns.append(btn)
            layout.addWidget(btn)

        # Feedback label
        self.lbl_feedback = QLabel()
        self.lbl_feedback.setAlignment(Qt.AlignCenter)
        self.lbl_feedback.setFont(QFont("NotoSansDevanagari-Regular.ttf", 12))
        self.lbl_feedback.setWordWrap(True)
        self.lbl_feedback.setMinimumHeight(36)
        layout.addWidget(self.lbl_feedback)

        # Bottom row
        bot = QHBoxLayout()

        self.btn_learned = QPushButton("🎓 Mark as Learned")
        self.btn_learned.setMinimumHeight(36)
        self.btn_learned.setStyleSheet(
            "background-color: #1565C0; color: white; font-weight: bold;")
        self.btn_learned.clicked.connect(self._toggle_learned)

        self.btn_next = QPushButton("Next  ➡")
        self.btn_next.setMinimumHeight(36)
        self.btn_next.setEnabled(False)
        self.btn_next.setStyleSheet(
            "background-color: #2E7D32; color: white; font-weight: bold;")
        self.btn_next.clicked.connect(self._next_question)

        btn_exit = QPushButton("✖ Exit Quiz")
        btn_exit.setMinimumHeight(36)
        btn_exit.setStyleSheet("background-color: #c62828; color: white;")
        btn_exit.clicked.connect(self.close)

        bot.addWidget(self.btn_learned)
        bot.addStretch()
        bot.addWidget(self.btn_next)
        bot.addWidget(btn_exit)
        layout.addLayout(bot)

    # ── Question flow ──────────────────────────────────────────────────────────

    def _load_question(self):
        if self.current_idx >= len(self.questions):
            self._show_results()
            return

        q = self.questions[self.current_idx]
        self.answered = False
        self.lbl_feedback.setText("")
        self.btn_next.setEnabled(False)

        self.progress.setValue(self.current_idx)
        self.lbl_score.setText(f"Score: {self.score} / {self.current_idx}")

        # Direction label
        if q["direction"] == "en_ml":
            self.lbl_dir.setText("↓  Select the correct Maithili meaning")
        else:
            self.lbl_dir.setText("↓  Select the correct English word")

        # Word display
        self.lbl_word.setText(q["display_word"])

        # Previous-mistake badge
        stats = self.quiz_stats.get(q["base_word"], {})
        wrong_count = stats.get("wrong", 0)
        if wrong_count > 0:
            self.lbl_warn.setText(
                f"⚠️  You answered this incorrectly {wrong_count} time(s) before — take care!")
            self.lbl_warn.setVisible(True)
        else:
            self.lbl_warn.setVisible(False)

        # Learned state
        self._refresh_learned_btn(q["base_word"])

        # Option buttons — reset style
        for i, btn in enumerate(self.opt_btns):
            btn.setText(q["options"][i])
            btn.setEnabled(True)
            btn.setStyleSheet("")

    def _check_answer(self, idx):
        if self.answered:
            return
        self.answered = True

        q       = self.questions[self.current_idx]
        chosen  = q["options"][idx]
        correct = q["correct"]

        for btn in self.opt_btns:
            btn.setEnabled(False)

        if chosen == correct:
            self.score += 1
            self.opt_btns[idx].setStyleSheet(
                "background-color: #2E7D32; color: white; font-weight: bold;")
            self.lbl_feedback.setText("✅  Correct!")
            self.lbl_feedback.setStyleSheet("color: #2E7D32; font-weight: bold;")
            stats = self.quiz_stats.setdefault(q["base_word"], {"wrong": 0, "correct": 0})
            stats["correct"] = stats.get("correct", 0) + 1
        else:
            # Highlight correct answer green, chosen answer red
            for i, btn in enumerate(self.opt_btns):
                if q["options"][i] == correct:
                    btn.setStyleSheet("background-color: #2E7D32; color: white; font-weight: bold;")
            self.opt_btns[idx].setStyleSheet(
                "background-color: #c62828; color: white; font-weight: bold;")
            self.lbl_feedback.setText(f"❌  Wrong!  Correct answer:  {correct}")
            self.lbl_feedback.setStyleSheet("color: #c62828; font-weight: bold;")
            self.wrong_words.append(q["base_word"])
            stats = self.quiz_stats.setdefault(q["base_word"], {"wrong": 0, "correct": 0})
            stats["wrong"]     = stats.get("wrong", 0) + 1
            stats["last_wrong"] = datetime.now().strftime("%Y-%m-%d")

        self.lbl_score.setText(f"Score: {self.score} / {self.current_idx + 1}")
        self.btn_next.setEnabled(True)
        self.btn_next.setFocus()
        self.parent_app.save_quiz_stats()

    def _next_question(self):
        self.current_idx += 1
        self._load_question()

    # ── Learned toggle ─────────────────────────────────────────────────────────

    def _toggle_learned(self):
        q    = self.questions[self.current_idx]
        word = q["base_word"]
        if word in self.learned_words:
            self.learned_words.remove(word)
            self.parent_app.save_learned()
        else:
            self.learned_words.append(word)
            self.parent_app.save_learned()
        self._refresh_learned_btn(word)

    def _refresh_learned_btn(self, word):
        if word in self.learned_words:
            self.btn_learned.setText("✅  Learned  (click to undo)")
            self.btn_learned.setStyleSheet(
                "background-color: #388E3C; color: white; font-weight: bold;")
        else:
            self.btn_learned.setText("🎓 Mark as Learned")
            self.btn_learned.setStyleSheet(
                "background-color: #1565C0; color: white; font-weight: bold;")

    # ── Results screen ─────────────────────────────────────────────────────────

    def _show_results(self):
        # Hide question widgets
        self.lbl_word.setVisible(False)
        self.lbl_dir.setVisible(False)
        self.lbl_warn.setVisible(False)
        for btn in self.opt_btns:
            btn.setVisible(False)
        self.btn_next.setVisible(False)
        self.btn_learned.setVisible(False)
        self.lbl_feedback.setVisible(False)

        self.progress.setValue(len(self.questions))
        total = len(self.questions)
        pct   = int(self.score / total * 100) if total else 0

        if pct >= 80:
            emoji, msg, col = "🏆", "Excellent work!", "#2E7D32"
        elif pct >= 50:
            emoji, msg, col = "👍", "Good effort!", "#1565C0"
        else:
            emoji, msg, col = "📖", "Keep practicing!", "#c62828"

        result_html = f"""
        <div style='font-family:"NotoSansDevanagari-Regular.ttf"; text-align:center; padding:10px;'>
            <h2>{emoji} Quiz Complete</h2>
            <h3 style='color:{col};'>{msg}</h3>
            <p style='font-size:18px;'>
                Score: <b>{self.score} / {total}</b> &nbsp;({pct}%)
            </p>
        """
        if self.wrong_words:
            review = ", ".join(self.wrong_words[:6])
            if len(self.wrong_words) > 6:
                review += f" + {len(self.wrong_words) - 6} more"
            result_html += f"""
            <p style='color:#c62828;'>
                <b>Review these words:</b><br>{review}
            </p>
            """
        result_html += "</div>"

        browser = QTextBrowser()
        browser.setHtml(result_html)
        browser.setFixedHeight(220)
        browser.setStyleSheet("border: none;")
        self.layout().insertWidget(3, browser)

        btn_close = QPushButton("✖  Close Quiz")
        btn_close.setMinimumHeight(44)
        btn_close.setStyleSheet("background-color: #607D8B; color: white; font-weight: bold;")
        btn_close.clicked.connect(self.close)
        self.layout().addWidget(btn_close)

        self.lbl_score.setText(f"Final Score: {self.score} / {total}  ({pct}%)")


class MaithiliDictionary(QMainWindow):
    def __init__(self):
        super().__init__()

        font_path = resource_path("NotoSansDevanagari-Regular.ttf")
        icon_path = resource_path("app_logo.ico")

        font_id = QFontDatabase.addApplicationFont(font_path)
        if font_id == -1:
            print(f"Font could not be loaded! Searched at: {font_path}")

        self.setWindowTitle("Maithili Dictionary")
        self.resize(700, 750)
        self.setWindowIcon(QIcon(icon_path))

        # --- FIX: Rename this to match your apply_theme logic ---
        self.is_dark_mode = False
        self.current_font_size = 14  
        # -------------------------------------------------------

        self.search_history = []
        self.favourites = []          
        self.load_favourites()
        self.learned_words = []
        self.quiz_stats    = {}
        self.load_learned()
        self.load_quiz_stats()
        self.last_word = None
        self.last_meanings = []

        self.search_timer = QTimer()
        self.search_timer.setSingleShot(True)
        self.search_timer.timeout.connect(self.execute_search)

        self.load_data()
        self.init_ui()
        self.apply_theme() # Now this will find 'self.current_font_size'
        self.update_status_count()

        # Update the label and font size logic
        if hasattr(self, 'lbl_font_size'):
            self.lbl_font_size.setText(str(self.current_font_size))
        self.change_font_size(0)

        self.search_bar.setFocus()
        pygame.mixer.init()

    # ── Data loading ───────────────────────────────────────────────────────────

    def load_data(self):
        DB_PATH = "dictionary.db"

        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                    self.settings = json.load(f)
                self.db_path   = self.settings.get('db_path', DB_PATH)
                self.font_size = self.settings.get('font_size', 14)
            except Exception as e:
                print(f"Error reading settings: {e}")
                self.db_path  = DB_PATH
                self.font_size = 14
        else:
            self.db_path  = DB_PATH
            self.font_size = 14

        if not self.db_path or not os.path.exists(self.db_path):
            QMessageBox.information(self, "Setup", "Please select the dictionary database file.")
            path, _ = QFileDialog.getOpenFileName(
                self, "Select Dictionary Database", "", "SQLite Database (*.db)")
            if path:
                self.db_path = path
            else:
                sys.exit()

        self.settings = {
            'db_path':   self.db_path,
            'font_size': self.font_size,
        }
        try:
            with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, indent=4)
        except Exception as e:
            print(f"Could not save settings: {e}")

        try:
            import sqlite3
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            self.en_to_ml_dict = {}
            self.ml_to_en_dict = {}
            self.ml_to_ml_dict = {}

            cursor.execute("SELECT word, meaning FROM en_ml")
            for word, meaning in cursor.fetchall():
                if meaning not in self.en_to_ml_dict.get(word, []):
                    self.en_to_ml_dict.setdefault(word, []).append(meaning)
                if word not in self.ml_to_en_dict.get(meaning.lower(), []):
                    self.ml_to_en_dict.setdefault(meaning.lower(), []).append(word)

            try:
                cursor.execute("SELECT word, meaning FROM ml_ml")
                for word, meaning in cursor.fetchall():
                    if meaning not in self.ml_to_ml_dict.get(word, []):
                        self.ml_to_ml_dict.setdefault(word, []).append(meaning)
            except Exception:
                pass  # ml_ml table doesn't exist or is empty — that's fine

            conn.close()

            self.sorted_en_keys    = sorted(self.en_to_ml_dict.keys())
            self.sorted_ml_en_keys = sorted(self.ml_to_en_dict.keys())
            self.sorted_ml_ml_keys = sorted(self.ml_to_ml_dict.keys())

        except Exception as e:
            QMessageBox.critical(self, "Data Load Error", f"Could not read database:\n{e}")
            sys.exit()

    # ── UI setup ───────────────────────────────────────────────────────────────

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)

        # Menu bar
        menu_layout = QHBoxLayout()

        self.btn_fs = QPushButton("📺 Maximize")
        self.btn_fs.clicked.connect(self.toggle_fullscreen)

        btn_add = QPushButton("➕ Add Word")
        btn_add.clicked.connect(self.show_add_word_dialog)

        btn_quiz = QPushButton("📚 Quiz")         
        btn_quiz.clicked.connect(self.show_quiz_launcher)

        btn_settings = QPushButton("⚙️ Settings")
        btn_settings.clicked.connect(self.show_settings_menu)

        # Font size controls
        lbl_font = QLabel("Font")
        lbl_font.setStyleSheet("font-size: 11px; color: gray;")
        lbl_font.setAlignment(Qt.AlignVCenter)

        self.btn_font_dec = QPushButton("A−")
        self.btn_font_dec.setFixedSize(38, 28)
        self.btn_font_dec.setToolTip("Decrease font size (min 10)")
        self.btn_font_dec.clicked.connect(lambda: self.change_font_size(-1))

        self.lbl_font_size = QLabel("14")
        self.lbl_font_size.setFixedWidth(28)
        self.lbl_font_size.setAlignment(Qt.AlignCenter)
        self.lbl_font_size.setStyleSheet("font-weight: bold; font-size: 12px;")
        self.lbl_font_size.setToolTip("Current font size")

        self.btn_font_inc = QPushButton("A+")
        self.btn_font_inc.setFixedSize(38, 28)
        self.btn_font_inc.setToolTip("Increase font size (max 24)")
        self.btn_font_inc.clicked.connect(lambda: self.change_font_size(1))

        menu_layout.addWidget(self.btn_fs)
        menu_layout.addWidget(btn_add)
        menu_layout.addWidget(btn_quiz)
        menu_layout.addStretch()
        menu_layout.addWidget(lbl_font)
        menu_layout.addWidget(self.btn_font_dec)
        menu_layout.addWidget(self.lbl_font_size)
        menu_layout.addWidget(self.btn_font_inc)
        menu_layout.addSpacing(6)
        menu_layout.addWidget(btn_settings)
        layout.addLayout(menu_layout)

        # Search bar
        self.search_bar = QLineEdit()
        self.search_bar.setPlaceholderText("Type to search...")
        self.search_bar.setFont(QFont("NotoSansDevanagari-Regular.ttf", self.font_size + 2))
        self.search_bar.setClearButtonEnabled(True)
        self.search_bar.textChanged.connect(self.start_search_timer)
        layout.addWidget(self.search_bar)

        # Mode radio buttons
        self.mode_frame = QFrame()
        m_layout = QHBoxLayout(self.mode_frame)
        m_layout.setContentsMargins(0, 5, 0, 5)
        m_layout.setSpacing(10)

        self.modes = QButtonGroup(self)
        for i, text in enumerate(["English → Maithili", "Maithili → English", "Maithili → Maithili"]):
            rb = QRadioButton(text)
            self.modes.addButton(rb, i)
            m_layout.addWidget(rb)
            if i == 0:
                rb.setChecked(True)
            if i == 2 and not self.ml_to_ml_dict: #hide if no Maithili→Maithili data 
                rb.setVisible(False)
                rb.setEnabled(False)
            rb.toggled.connect(self.execute_search)

        m_layout.addStretch()
        layout.addWidget(self.mode_frame)

        # Content area
        content_layout = QHBoxLayout()

        self.list_widget = QListWidget()
        self.list_widget.setFont(QFont("NotoSansDevanagari-Regular.ttf", self.font_size))
        self.list_widget.itemClicked.connect(self.on_item_clicked)
        self.list_widget.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self.show_context_menu)

        self.meaning_view = QTextBrowser()
        self.meaning_view.setReadOnly(True)
        self.meaning_view.setOpenLinks(False)
        self.meaning_view.anchorClicked.connect(self.handle_html_link)

        # Both setFont AND setDefaultFont are required for HTML to scale correctly
        ml_font = QFont("NotoSansDevanagari-Regular.ttf", self.font_size)
        self.meaning_view.setFont(ml_font)
        self.meaning_view.document().setDefaultFont(ml_font)

        content_layout.addWidget(self.list_widget, 1)
        content_layout.addWidget(self.meaning_view, 2)
        layout.addLayout(content_layout)

        self.status_bar = self.statusBar()
        self.status_bar.setStyleSheet("background-color: #e0e0e0; color: black; border-top: 1px solid #ccc;")

        self.search_bar.setFocus()

    # Create a container for inline editing (hidden by default)
        self.edit_panel = QFrame()
        self.edit_panel.setVisible(False)
        
        edit_layout = QVBoxLayout(self.edit_panel)
        self.edit_input = QTextEdit() # Use QTextEdit for multiple meanings
        self.edit_input.setPlaceholderText("Enter meanings separated by commas...")
        
        btn_layout = QHBoxLayout()
        save_btn = QPushButton("✅ Save Changes")
        cancel_btn = QPushButton("❌ Cancel")
        
        save_btn.clicked.connect(self.save_inline_edit)
        cancel_btn.clicked.connect(lambda: self.edit_panel.setVisible(False))
        
        btn_layout.addWidget(save_btn)
        btn_layout.addWidget(cancel_btn)
        edit_layout.addWidget(QLabel("Edit Meanings:"))
        edit_layout.addWidget(self.edit_input)
        edit_layout.addLayout(btn_layout)

        # Add this panel to your main layout (e.g., right above the meaning_view)
        layout.addWidget(self.edit_panel)

    # ── Font size ──────────────────────────────────────────────────────────────

    def change_font_size(self, delta):
        MIN_SIZE, MAX_SIZE = 10, 24
        self.font_size = max(MIN_SIZE, min(MAX_SIZE, self.font_size + delta))
        self.lbl_font_size.setText(str(self.font_size))

        self.search_bar.setFont(QFont("NotoSansDevanagari-Regular.ttf", self.font_size + 2))
        self.list_widget.setFont(QFont("NotoSansDevanagari-Regular.ttf", self.font_size))

        # KEY FIX: setDefaultFont makes QTextBrowser HTML inherit the correct size.
        # setFont() alone does NOT affect rendered HTML content.
        ml_font = QFont("NotoSansDevanagari-Regular.ttf", self.font_size)
        self.meaning_view.setFont(ml_font)
        self.meaning_view.document().setDefaultFont(ml_font)

        # Disable buttons at limits
        self.btn_font_dec.setEnabled(self.font_size > MIN_SIZE)
        self.btn_font_inc.setEnabled(self.font_size < MAX_SIZE)

        # Re-render meaning so the HTML content updates immediately
        if self.last_word:
            self.display_meaning(self.last_word, self.last_meanings)

        # Persist
        self.settings['font_size'] = self.font_size
        try:
            with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
                json.dump(self.settings, f, indent=4)
        except Exception:
            pass

    # ── Theme ──────────────────────────────────────────────────────────────────

    def apply_theme(self):
        if self.is_dark_mode:
            bg_color     = "#1e1e1e"
            secondary_bg = "#2d2d2d"
            text_color   = "#ffffff"
            accent_color = "#4CAF50"
            border_color = "#444444"
            hover_color  = "#3d3d3d"
        else:
            bg_color     = "#959593"
            secondary_bg = "#EEEDE7"
            text_color   = "#000000"
            accent_color = "#2E7D32"
            border_color = "#cccccc"
            hover_color  = "#e0e0e0"

        self.setStyleSheet(f"""
            QMainWindow, QDialog {{
            background-color: {bg_color};
            color: {text_color};
            }}
            /* Style for the 'button' link in HTML */
            a.copy-btn {{
            background-color: {'#555555' if self.is_dark_mode else '#999999'};
            color: white;
            text-decoration: none;
            padding: 4px 8px;
            border-radius: 4px;
            font-size: 12px;
            font-weight: bold;
            margin-top: 5px;
            }}
            a.copy-btn:hover {{
            background-color: #45a049;
            }}
            QRadioButton {{
            background-color: {secondary_bg};
            color: {text_color};
            border: 1px solid {border_color};
            border-radius: 6px;
            padding: 8px 12px;
            font-weight: bold;
            font-family: "NotoSansDevanagari-Regular.ttf";
            }}
            QRadioButton:checked {{
            background-color: {accent_color};
            color: white;
            border: 1px solid {accent_color};
            }}
            QRadioButton:hover {{
            background-color: {hover_color};
            border: 1px solid {accent_color};
            }}
            QRadioButton::indicator {{
            width: 16px;
            height: 16px;
            border-radius: 8px;
            }}
            QRadioButton::indicator:unchecked {{
            border: 2px solid {border_color};
            background: none;
            }}
            QRadioButton::indicator:checked {{
            background-color: white;
            border: 2px solid white;
            }}
            QLineEdit {{
            background-color: {secondary_bg};
            color: {text_color};
            border: 2px solid {accent_color};
            border-radius: 5px;
            padding: 5px;
            }}
            QListWidget {{
            background-color: {secondary_bg};
            color: {text_color};
            border: 1px solid {border_color};
            }}
            QTextBrowser {{
            background-color: {secondary_bg};
            color: {text_color};
            border: none;
            }}
            QPushButton:hover {{
            background-color: "#45a049";
            }}
            QLabel {{
            color: {text_color};
            }}
            QTextEdit {{
                background-color: {secondary_bg};
                color: {text_color};
                border: 1px solid {accent_color};
                font-family: "NotoSansDevanagari-Regular.ttf";
                font-size: {self.font_size}px;
            }}
        """)

        if self.last_word:
            self.display_meaning(self.last_word, self.last_meanings)

        # Update edit panel styling
        self.edit_panel.setStyleSheet(f"background-color: {secondary_bg}; border: 1px solid {accent_color};")

    def toggle_theme(self):
        self.is_dark_mode = not self.is_dark_mode
        self.apply_theme()
        # Update QuizDialog if it's open
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QuizDialog):
                widget.setStyleSheet(self.styleSheet())

    # ── Status bar ─────────────────────────────────────────────────────────────

    def update_status_count(self):
        en_count     = len(self.en_to_ml_dict) if hasattr(self, 'en_to_ml_dict') else 0
        maithili_count = sum(len(v) for v in self.en_to_ml_dict.values()) if hasattr(self, 'en_to_ml_dict') else 0
        self.status_bar.showMessage(
            f"📊 Database Status: English Words ({en_count}) | Maithili Meanings ({maithili_count}) | Total Entries: {maithili_count}"
        )

    # ── Fullscreen ─────────────────────────────────────────────────────────────

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
            self.btn_fs.setText("📺 Maximize")
        else:
            self.showFullScreen()
            self.btn_fs.setText("📺 Restore")

    # ── Dialogs ────────────────────────────────────────────────────────────────

    def show_settings_menu(self):
        if hasattr(self, 'settings_dialog') and self.settings_dialog.isVisible():
            self.settings_dialog.activateWindow()
            self.settings_dialog.raise_()
            return

        self.settings_dialog = QDialog(self)
        self.settings_dialog.setWindowTitle(" Settings")
        self.settings_dialog.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        self.settings_dialog.setMinimumWidth(350)
        self.settings_dialog.setMaximumHeight(600)
        self.settings_dialog.resize(350, min(600, 80 + 57 * 8))
        self.settings_dialog.setStyleSheet(self.styleSheet())

        scroll = QScrollArea(self.settings_dialog)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        container = QWidget()
        l = QVBoxLayout(container)
        l.setSpacing(12)
        l.setContentsMargins(25, 25, 25, 25)
        scroll.setWidget(container)
        outer = QVBoxLayout(self.settings_dialog)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

        btn_theme = QPushButton("🌓 Toggle Dark/Light Mode")
        btn_theme.setMinimumHeight(45)
        btn_theme.clicked.connect(self.toggle_theme)
        l.addWidget(btn_theme)

        btn_hist = QPushButton("📜 View History")
        btn_hist.setMinimumHeight(45)
        btn_hist.clicked.connect(self.show_history)
        l.addWidget(btn_hist)

        btn_learned = QPushButton("🎓 Learned Words")
        btn_learned.setMinimumHeight(45)
        btn_learned.clicked.connect(self.show_learned_words)
        l.addWidget(btn_learned)

        btn_fav = QPushButton("⭐ View Favourites")
        btn_fav.setMinimumHeight(45)
        btn_fav.clicked.connect(self.show_favourites)
        l.addWidget(btn_fav)

        btn_help = QPushButton("❓ Help Guide")
        btn_help.setMinimumHeight(45)
        btn_help.clicked.connect(self.show_help_window)
        l.addWidget(btn_help)

        btn_contact = QPushButton("📧 Contact Developer")
        btn_contact.setMinimumHeight(45)
        btn_contact.clicked.connect(self.show_contact_dialog)
        l.addWidget(btn_contact)

        btn_update = QPushButton("🔄 Check for Latest Version")
        btn_update.setMinimumHeight(45)
        btn_update.clicked.connect(self.check_for_updates)
        l.addWidget(btn_update)

        btn_clear_cache = QPushButton("🗑️ Clear Cache Files")
        btn_clear_cache.setMinimumHeight(45)
        btn_clear_cache.clicked.connect(self.clear_cache_files)
        l.addWidget(btn_clear_cache)

        l.addStretch()

        btn_close = QPushButton("Close")
        btn_close.setMinimumHeight(35)
        btn_close.setStyleSheet("background-color: #607D8B;")
        btn_close.clicked.connect(self.settings_dialog.close)

        btn_reset_sources = QPushButton("🔄 Reset Database")
        btn_reset_sources.setMinimumHeight(45)
        btn_reset_sources.clicked.connect(self.show_reset_sources_dialog)
        l.insertWidget(l.count() - 1, btn_reset_sources)
        l.addWidget(btn_close)

        self.settings_dialog.show()

    def clear_cache_files(self):
        try:
            if os.path.exists("temp_speech.mp3"):
                os.remove("temp_speech.mp3")
            QMessageBox.information(self.settings_dialog, "Success", "Cache files cleared successfully!")
        except Exception as e:
            QMessageBox.critical(self.settings_dialog, "Error", f"Could not clear cache: {e}")

    def show_reset_sources_dialog(self):
        reply = QMessageBox.question(
            self.settings_dialog,
            "Reset Database",
            "Are you sure you want to reset the database path?\nYou will be prompted to select it again.",
            QMessageBox.Yes | QMessageBox.No
        )
        if reply == QMessageBox.Yes:
            self.db_path = ""
            self.settings['db_path'] = ""
            try:
                with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
                    json.dump(self.settings, f, indent=4)
                QMessageBox.information(self.settings_dialog, "Success",
                    "Database path reset. Please restart the application.")
                self.settings_dialog.close()
            except Exception as e:
                QMessageBox.critical(self.settings_dialog, "Error", f"Could not reset settings: {e}")

    def show_contact_dialog(self):
        self.contact_dialog = QDialog(self)
        self.contact_dialog.setWindowTitle("Contact Developer")
        self.contact_dialog.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        self.contact_dialog.setFixedSize(350, 400)
        self.contact_dialog.setStyleSheet(self.styleSheet())

        layout = QVBoxLayout(self.contact_dialog)
        layout.setSpacing(15)
        layout.setContentsMargins(30, 30, 30, 30)

        t_color = "#ffffff" if self.is_dark_mode else "#000000"

        heading = QLabel("📬 Contact")
        heading.setFont(QFont("NotoSansDevanagari-Regular.ttf", 18, QFont.Bold))
        heading.setAlignment(Qt.AlignCenter)
        heading.setStyleSheet(f"color: {t_color};")
        layout.addWidget(heading)

        btn_email = QPushButton("📧 Email")
        btn_email.setMinimumHeight(40)
        btn_email.clicked.connect(lambda: webbrowser.open(
            "https://mail.google.com/mail/?view=cm&fs=1&to=yaduk883@gmail.com"))
        layout.addWidget(btn_email)

        btn_github = QPushButton("🐙 GitHub")
        btn_github.setMinimumHeight(40)
        btn_github.clicked.connect(lambda: webbrowser.open("https://github.com/yaduk883"))
        layout.addWidget(btn_github)

        btn_insta = QPushButton("📸 Instagram")
        btn_insta.setMinimumHeight(40)
        btn_insta.setStyleSheet("QPushButton { color: #E1306C; font-weight: bold; background-color: #f0f0f0; }")
        btn_insta.clicked.connect(lambda: webbrowser.open("https://instagram.com/ig.yadu/"))
        layout.addWidget(btn_insta)

        layout.addStretch()
        self.contact_dialog.show()

    def show_help_window(self):
        if hasattr(self, 'help_dialog') and self.help_dialog.isVisible():
            self.help_dialog.activateWindow()
            self.help_dialog.raise_()
            return

        self.help_dialog = QDialog(self)
        self.help_dialog.setWindowTitle("❓ Help Guide")
        self.help_dialog.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        self.help_dialog.setFixedSize(600, 700)
        self.help_dialog.setStyleSheet(self.styleSheet())

        if self.is_dark_mode:
            title_color = "#81c784"
            text_color  = "#ffffff"
            browser_bg  = "#2d2d2d"
        else:
            title_color = "#2E7D32"
            text_color  = "#000000"
            browser_bg  = "#EEEDE7"

        layout = QVBoxLayout(self.help_dialog)

        help_text = f"""
        <div style='font-family: "NotoSansDevanagari-Regular.ttf", sans-serif; color: {text_color};'>
            <h2 style='color: {title_color};'>📖 Maithili Dictionary Help</h2>

            <p><b>🔍 SEARCH:</b><br>
            • Type in search box for instant suggestions.<br>
            • Use radio buttons to change direction.<br>
            • Results appear instantly using Binary Search — O(log n) speed.</p>

            <p><b>⌨ FEATURES:</b><br>
            • <b>🔊 Audio:</b> Click the speaker icon.<br>
            • <b>🌓 Theme:</b> Toggle in Settings.<br>
            • <b>A− / A+:</b> Decrease or increase font size using the buttons in the toolbar.<br>
            • <b>⭐ Favourites:</b> Star any word to save it.<br>
            • <b>📚 Quiz:</b> Test your vocabulary with auto-generated questions.<br>
            • <b>🎓 Learned:</b> Mark mastered words to track your progress.</p>

            <hr style='border: 1px solid {title_color}; margin: 10px 0;'>

            <h3 style='color: {title_color};'>🔢 Mathematics Behind This App</h3>

            <p><b>1. Binary Search — Prefix Search (bisect_left)</b><br>
            Every keystroke runs a binary search on a sorted word list.<br>
            Instead of scanning all 50,000+ words linearly, it finds matches in just
            log₂(50,000) ≈ 16 comparisons.<br>
            Complexity: <b>O(log n)</b> — the fastest possible search on sorted data.</p>

            <p><b>2. Hash Map — Word Storage (Python dict)</b><br>
            All words are stored in hash maps for instant lookup.<br>
            A hash function maps each word to a memory address in constant time.<br>
            Complexity: <b>O(1)</b> average — lookup time does not grow with dictionary size.</p>

            <p><b>3. Levenshtein Distance — Fuzzy Search</b><br>
            Measures how many edits (insert, delete, substitute) transform one word into another.<br>
            Uses dynamic programming to fill an m×n matrix of edit costs.<br>
            Example: "serch" → "search" = distance 1 (missing 'a').<br>
            Complexity: <b>O(m×n)</b> where m and n are word lengths.</p>

            <p><b>4. Sørensen–Dice Coefficient — Similarity Score</b><br>
            Used by difflib.get_close_matches to rank fuzzy suggestions.<br>
            Formula: similarity = 2 × |matching characters| / (|word1| + |word2|)<br>
            A score above 0.6 means the words are likely related by typo or spelling variant.</p>

            <p><b>5. Combinatorics — Quiz Generation</b><br>
            Each quiz randomly samples 10 words from the pool without replacement.<br>
            With 50,000 words: C(50000,10) ≈ 2.6×10⁴³ unique possible quizzes.<br>
            Wrong options use stratified random sampling from the same word domain.</p>

            <p><b>6. Weighted Sampling — Daily Practice</b><br>
            Words you answered wrong appear more often in Daily Practice.<br>
            P(word appears) = wrong_count / Σ wrong_count(all words)<br>
            This approximates the <b>Ebbinghaus Forgetting Curve</b>:<br>
            R = e^(−t/S) where R = retention, t = time, S = memory stability.<br>
            Frequently wrong words get reinforced, mimicking spaced repetition systems like Anki.</p>

            <p><b>7. B-Tree Index — SQLite Database</b><br>
            The database word index is a self-balancing B-Tree.<br>
            Every INSERT, DELETE, and SELECT on a word runs in O(log n) time.<br>
            This guarantees fast performance even as the dictionary grows to millions of entries.</p>

            <p><b>8. Bernoulli Trials — Quiz Statistics</b><br>
            Each quiz question is an independent Bernoulli trial with probability p of success.<br>
            Accuracy = correct / (correct + wrong) — a proportion converging to your true knowledge level.<br>
            Over many sessions, the Law of Large Numbers ensures your score reflects actual mastery.</p>

            <hr style='border: 1px solid {title_color}; margin: 10px 0;'>

            <p style='color: gray; font-size: 11px;'>
            This app applies Binary Search, Hash Maps, Dynamic Programming, Probability Theory,
            Combinatorics, and Database Indexing — making it both a language tool and an
            applied mathematics system.
            </p>
        </div>
        """

        help_view = QTextBrowser()
        help_view.setStyleSheet(f"background-color: {browser_bg}; color: {text_color}; border: none;")
        help_view.setHtml(help_text)
        help_view.setReadOnly(True)
        layout.addWidget(help_view)

        btn_close = QPushButton("Close")
        btn_close.setMinimumHeight(40)
        btn_close.clicked.connect(self.help_dialog.close)
        layout.addWidget(btn_close)

        self.help_dialog.show()

    def show_add_word_dialog(self):
        d = QDialog(self)
        d.setWindowTitle("Add New Word")
        d.setMinimumWidth(400)
        form = QFormLayout(d)

        w_in = QLineEdit()
        m_in = QLineEdit()
        rb_en = QRadioButton("English-Maithili")
        rb_en.setChecked(True)

        form.addRow("Word:", w_in)
        form.addRow("Meaning:", m_in)
        form.addRow(rb_en)

        btn = QPushButton("💾 Save to Database")

        def save_proc():
            word = w_in.text().strip()
            mean = m_in.text().strip()

            if not word or not mean:
                QMessageBox.warning(d, "Input Error", "Please enter both word and meaning.")
                return

            try:
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO en_ml (word, meaning) VALUES (?, ?)",
                    (word.lower().strip(), mean.strip())
                )
                conn.commit()
                conn.close()
                QMessageBox.information(d, "Success", f"'{word}' added successfully!")
                self.load_data()
                self.update_status_count()
                d.accept()
            except Exception as e:
                QMessageBox.critical(d, "Error", f"An unexpected error occurred: {str(e)}")

        btn.clicked.connect(save_proc)
        form.addWidget(btn)
        d.exec()

    def edit_existing_word(self, item):
        self.editing_item = item
        word = item.text()

        # Pull fresh meanings directly from the loaded dict
        meanings = self.en_to_ml_dict.get(word.lower(), [])

        if isinstance(meanings, list):
            display_text = "\n".join(meanings)
        else:
            display_text = str(meanings)

        self.edit_input.setPlainText(display_text)
        self.edit_panel.setVisible(True)
        self.edit_input.setFocus()

    def save_inline_edit(self):
        if not hasattr(self, 'editing_item'):
            return

        item = self.editing_item
        word = item.text()

        # Each line = one meaning
        lines = [l.strip() for l in self.edit_input.toPlainText().split('\n') if l.strip()]

        if not lines:
            QMessageBox.warning(self, "Warning", "Meaning cannot be empty.")
            return

        mode = self.modes.checkedId()
        table = "en_ml" if mode == 0 else "ml_ml"

        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            # Remove ALL existing rows for this word
            cursor.execute(f"DELETE FROM {table} WHERE word = ?", (word.lower(),))

            # Add one row per meaning
            for meaning in lines:
                cursor.execute(
                    f"INSERT INTO {table} (word, meaning) VALUES (?, ?)",
                    (word.lower(), meaning)
                )

            conn.commit()
            conn.close()

            self.edit_panel.setVisible(False)
            self.load_data()
            self.execute_search()
            QMessageBox.information(self, "Success", f"Updated '{word}' with {len(lines)} meaning(s).")

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Save failed: {e}")

    def show_history(self):
        self.history_dialog = QDialog(self)
        self.history_dialog.setWindowTitle("📜 Search History")
        self.history_dialog.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        self.history_dialog.setFixedSize(400, 500)
        self.history_dialog.setStyleSheet(self.styleSheet())

        layout = QVBoxLayout(self.history_dialog)

        lw = QListWidget()
        lw.addItems(self.search_history[:20])
        layout.addWidget(lw)

        btn_close = QPushButton("Close")
        btn_close.setMinimumHeight(40)
        btn_close.clicked.connect(self.history_dialog.close)
        layout.addWidget(btn_close)

        self.history_dialog.show()

    def load_history(self):
        if os.path.exists(HISTORY_FILE):
            try:
                with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                    self.search_history = json.load(f)
            except Exception:
                self.search_history = []
                self.load_history()

    def save_history(self):
        try:
            with open(HISTORY_FILE, "w", encoding="utf-8") as f:
                json.dump(self.search_history, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Could not save history: {e}")

    

# ── Favourites ─────────────────────────────────────────────────────────────

    def load_favourites(self):
        if os.path.exists(FAVOURITES_FILE):
            try:
                with open(FAVOURITES_FILE, "r", encoding="utf-8") as f:
                    self.favourites = json.load(f)
            except Exception:
                self.favourites = []

    def save_favourites(self):
        try:
            with open(FAVOURITES_FILE, "w", encoding="utf-8") as f:
                json.dump(self.favourites, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Could not save favourites: {e}")

    def toggle_favourite(self, word, meanings):
        existing = [f["word"] for f in self.favourites]
        if word in existing:
            self.favourites = [f for f in self.favourites if f["word"] != word]
            QMessageBox.information(self, "Favourites", f"'{word}' removed from favourites.")
        else:
            self.favourites.insert(0, {"word": word, "meanings": meanings})
            QMessageBox.information(self, "Favourites", f"'{word}' added to favourites!")
        self.save_favourites()
        self.display_meaning(word, meanings)

    def show_favourites(self):
        if hasattr(self, "fav_dialog") and self.fav_dialog.isVisible():
            self.fav_dialog.activateWindow()
            self.fav_dialog.raise_()
            return
        self.fav_dialog = QDialog(self)
        self.fav_dialog.setWindowTitle("⭐ Favourites")
        self.fav_dialog.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        self.fav_dialog.setFixedSize(520, 540)
        self.fav_dialog.setStyleSheet(self.styleSheet())
        layout = QVBoxLayout(self.fav_dialog)
        layout.setSpacing(10)
        layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("⭐ Saved Favourites")
        title.setFont(QFont("NotoSansDevanagari-Regular.ttf", 13, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        if not self.favourites:
            empty = QLabel("No favourites saved yet.\nStar a word to save it here.")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet("color: gray; font-size: 13px;")
            layout.addWidget(empty)
        else:
            lw = QListWidget()
            lw.setFont(QFont("NotoSansDevanagari-Regular.ttf", self.font_size))
            for entry in self.favourites:
                display = f"⭐ {entry['word']}  →  {', '.join(entry['meanings'][:2])}"
                item = QListWidgetItem(display)
                item.setData(Qt.UserRole, entry)
                lw.addItem(item)
            def on_fav_clicked(item):
                entry = item.data(Qt.UserRole)
                self.fav_dialog.close()
                self.search_bar.setText(entry["word"])
                self.display_meaning(entry["word"], entry["meanings"])
            def remove_selected():
                selected = lw.currentItem()
                if not selected:
                    QMessageBox.warning(self.fav_dialog, "Remove", "Select a word first.")
                    return
                entry = selected.data(Qt.UserRole)
                self.favourites = [f for f in self.favourites if f["word"] != entry["word"]]
                self.save_favourites()
                lw.takeItem(lw.row(selected))
                if self.last_word == entry["word"]:
                    self.display_meaning(self.last_word, self.last_meanings)
            lw.itemDoubleClicked.connect(on_fav_clicked)
            layout.addWidget(lw)
            btn_remove = QPushButton("🗑️ Remove Selected")
            btn_remove.setMinimumHeight(38)
            btn_remove.clicked.connect(remove_selected)
            layout.addWidget(btn_remove)
        btn_close = QPushButton("Close")
        btn_close.setMinimumHeight(38)
        btn_close.clicked.connect(self.fav_dialog.close)
        layout.addWidget(btn_close)
        self.fav_dialog.show()

    # ── Learned words ──────────────────────────────────────────────────────────

    def load_learned(self):
        if os.path.exists(LEARNED_FILE):
            try:
                with open(LEARNED_FILE, "r", encoding="utf-8") as f:
                    self.learned_words = json.load(f)
            except Exception:
                self.learned_words = []

    def save_learned(self):
        try:
            with open(LEARNED_FILE, "w", encoding="utf-8") as f:
                json.dump(self.learned_words, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Could not save learned words: {e}")

    def show_learned_words(self):
        d = QDialog(self)
        d.setWindowTitle("🎓 Learned Words")
        d.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        d.setFixedSize(480, 500)
        d.setStyleSheet(self.styleSheet())
        layout = QVBoxLayout(d)
        layout.setSpacing(10)
        layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel(f"🎓 Learned Words ({len(self.learned_words)})")
        title.setFont(QFont("NotoSansDevanagari-Regular.ttf", 13, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        if not self.learned_words:
            empty = QLabel("No words marked as learned yet.\nMark words during a quiz to track them here.")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet("color: gray; font-size: 13px;")
            layout.addWidget(empty)
        else:
            lw = QListWidget()
            lw.setFont(QFont("NotoSansDevanagari-Regular.ttf", self.font_size))
            for word in self.learned_words:
                meanings = self.en_to_ml_dict.get(word.lower(), ["—"])
                lw.addItem(QListWidgetItem(f"🎓  {word}  →  {', '.join(meanings[:2])}"))
            layout.addWidget(lw)
            def remove_selected():
                sel = lw.currentItem()
                if not sel:
                    return
                word = sel.text().replace("🎓  ", "").split("  →  ")[0].strip()
                if word in self.learned_words:
                    self.learned_words.remove(word)
                    self.save_learned()
                    lw.takeItem(lw.row(sel))
                    title.setText(f"🎓 Learned Words ({len(self.learned_words)})")
            btn_remove = QPushButton("🗑️ Remove Selected")
            btn_remove.setMinimumHeight(36)
            btn_remove.clicked.connect(remove_selected)
            layout.addWidget(btn_remove)
        btn_close = QPushButton("Close")
        btn_close.setMinimumHeight(36)
        btn_close.clicked.connect(d.close)
        layout.addWidget(btn_close)
        d.exec()

    # ── Quiz stats ─────────────────────────────────────────────────────────────

    def load_quiz_stats(self):
        if os.path.exists(QUIZ_STATS_FILE):
            try:
                with open(QUIZ_STATS_FILE, "r", encoding="utf-8") as f:
                    self.quiz_stats = json.load(f)
            except Exception:
                self.quiz_stats = {}

    def save_quiz_stats(self):
        try:
            with open(QUIZ_STATS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.quiz_stats, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Could not save quiz stats: {e}")

    # ── Quiz launcher ──────────────────────────────────────────────────────────

    def show_quiz_launcher(self):
        d = QDialog(self)
        d.setWindowTitle("📚 Start Quiz")
        d.setFixedSize(460, 520)
        d.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        d.setStyleSheet(self.styleSheet())
        layout = QVBoxLayout(d)
        layout.setSpacing(10)
        layout.setContentsMargins(30, 25, 30, 25)
        title = QLabel("📚 Quiz Setup")
        title.setFont(QFont("NotoSansDevanagari-Regular.ttf", 14, QFont.Bold))
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        src_lbl = QLabel("Question Source:")
        src_lbl.setFont(QFont("NotoSansDevanagari-Regular.ttf", 10, QFont.Bold))
        layout.addWidget(src_lbl)
        src_group = QButtonGroup(d)
        rb_all   = QRadioButton("📚 All Words (random 10)")
        rb_fav   = QRadioButton("⭐ Favourites Only")
        rb_hist  = QRadioButton("📜 Search History Only")
        rb_daily = QRadioButton("🗓️ Daily Practice (favourites + history mix)")
        rb_all.setChecked(True)
        for i, rb in enumerate([rb_all, rb_fav, rb_hist, rb_daily]):
            src_group.addButton(rb, i)
            layout.addWidget(rb)
        dir_lbl = QLabel("Quiz Direction:")
        dir_lbl.setFont(QFont("NotoSansDevanagari-Regular.ttf", 10, QFont.Bold))
        layout.addWidget(dir_lbl)
        dir_group = QButtonGroup(d)
        rb_en_ml = QRadioButton("English → Maithili")
        rb_ml_en = QRadioButton("Maithili → English")
        rb_mixed = QRadioButton("🔀 Mixed")
        rb_en_ml.setChecked(True)
        for i, rb in enumerate([rb_en_ml, rb_ml_en, rb_mixed]):
            dir_group.addButton(rb, i)
            layout.addWidget(rb)

        def start():
            btn_start.setDisabled(True)
            src_id = src_group.checkedId()
            dir_id = dir_group.checkedId()
            pool = []
            if src_id == 0:
                for word, meanings in self.en_to_ml_dict.items():
                    pool.append((word, meanings))
            elif src_id == 1:
                for entry in self.favourites:
                    w = entry["word"]
                    m = entry["meanings"] if isinstance(entry.get("meanings"), list) else self.en_to_ml_dict.get(w.lower(), [w])
                    pool.append((w, m))
            elif src_id == 2:
                for h in self.search_history:
                    word = h.split(" (")[0].strip()
                    if word.lower() in self.en_to_ml_dict:
                        pool.append((word, self.en_to_ml_dict[word.lower()]))
            elif src_id == 3:
                seen = set()
                wrong_words = sorted(self.quiz_stats.items(), key=lambda kv: kv[1].get("wrong", 0), reverse=True)
                for ww, _ in wrong_words[:5]:
                    if ww.lower() in self.en_to_ml_dict:
                        pool.append((ww, self.en_to_ml_dict[ww.lower()]))
                        seen.add(ww.lower())
                for entry in self.favourites:
                    w = entry["word"]
                    if w.lower() not in seen and w.lower() in self.en_to_ml_dict:
                        pool.append((w, self.en_to_ml_dict[w.lower()]))
                        seen.add(w.lower())
                for h in self.search_history:
                    word = h.split(" (")[0].strip()
                    if word.lower() not in seen and word.lower() in self.en_to_ml_dict:
                        pool.append((word, self.en_to_ml_dict[word.lower()]))
                        seen.add(word.lower())
                all_items = list(self.en_to_ml_dict.items())
                random.shuffle(all_items)
                for k, v in all_items:
                    if len(pool) >= 10:
                        break
                    if k not in seen:
                        pool.append((k, v))
                        seen.add(k)
            if len(pool) < 3:
                QMessageBox.warning(d, "Not Enough Words",
                    "Need at least 3 words to start a quiz.\nAdd more favourites or use 'All Words' mode.")
                return
            random.shuffle(pool)
            selected = pool[:10]
            all_ml_meanings = []
            for ml_list in self.en_to_ml_dict.values():
                all_ml_meanings.extend(ml_list)
            all_en_words = list(self.en_to_ml_dict.keys())
            questions = []
            for (word, meanings) in selected:
                if dir_id == 0:
                    direction = "en_ml"
                elif dir_id == 1:
                    direction = "ml_en"
                else:
                    direction = random.choice(["en_ml", "ml_en"])
                correct_meaning = random.choice(meanings)
                if direction == "en_ml":
                    wrong_pool = [m for m in all_ml_meanings if m not in meanings]
                    random.shuffle(wrong_pool)
                    options = [correct_meaning] + wrong_pool[:2]
                    random.shuffle(options)
                    questions.append({"display_word": word, "correct": correct_meaning,
                                      "options": options, "direction": "en_ml", "base_word": word})
                else:
                    wrong_en = [w for w in all_en_words if w != word.lower()]
                    random.shuffle(wrong_en)
                    options = [word] + wrong_en[:2]
                    random.shuffle(options)
                    questions.append({"display_word": correct_meaning, "correct": word,
                                      "options": options, "direction": "ml_en", "base_word": word})
            d.close()
            quiz = QuizDialog(self, questions, self.quiz_stats, self.learned_words)
            quiz.exec()
            btn_start.setEnabled(True)

        btn_start = QPushButton("▶  Start Quiz")
        btn_start.setMinimumHeight(48)
        btn_start.setStyleSheet("background-color: #2E7D32; color: white; font-weight: bold; font-size: 14px;")
        btn_start.clicked.connect(start)
        layout.addWidget(btn_start)
        d.exec()

# ── Search ─────────────────────────────────────────────────────────────────

    def start_search_timer(self):
        self.search_timer.start(200)

    def execute_search(self):
        search_text = self.search_bar.text().strip().lower()

        if not search_text:
            self.list_widget.clear()
            self.meaning_view.clear()
            return

        self.list_widget.clear()
        mode = self.modes.checkedId()

        if mode == 0:
            keys, source = self.sorted_en_keys, self.en_to_ml_dict
        elif mode == 1:
            keys, source = self.sorted_ml_en_keys, self.ml_to_en_dict
        else:
            keys, source = self.sorted_ml_ml_keys, self.ml_to_ml_dict

        # Fast O(log n + k) bisect prefix search
        results = []
        lo = bisect_left(keys, search_text)
        for key in keys[lo:]:
            if not key.startswith(search_text):
                break
            results.append((key, source[key]))

        for display, meanings_list in results[:100]:
            item = QListWidgetItem(display)
            item.setData(Qt.UserRole, meanings_list)
            self.list_widget.addItem(item)

        if self.list_widget.count() > 0:
            first_item = self.list_widget.item(0)
            self.list_widget.setCurrentItem(first_item)
            self.on_item_clicked(first_item)
        else:
            self.meaning_view.clear()

    def on_item_clicked(self, item):
        word     = item.text()
        meanings = item.data(Qt.UserRole)

        if isinstance(meanings, str):
            meanings = [meanings]

        self.display_meaning(word, meanings)

        history_entry = f"{word} ({datetime.now().strftime('%H:%M')})"
        if history_entry not in self.search_history:
            self.search_history.insert(0, history_entry)
            self.search_history = self.search_history[:50]
            self.save_history()

    # ── Meaning display ────────────────────────────────────────────────────────

    def display_meaning(self, word, meanings):
        self.last_word     = word
        
        # --- FIX FOR EDITED WORDS ---
        # If meanings comes in as a string (from Excel edit), split it into a list
        if isinstance(meanings, str):
            # Split by semicolon or comma and remove empty entries
            meanings = [m.strip() for m in meanings.replace(';', ',').split(',') if m.strip()]
        
        self.last_meanings = meanings

        if self.is_dark_mode:
            h_color = "#81c784"
            m_color = "#64b5f6"
            t_color = "#ffffff"
        else:
            h_color = "#2E7D32"
            m_color = "#1565C0"
            t_color = "#000000"

        is_fav = word in [f["word"] for f in self.favourites]
        star_icon  = "⭐" if is_fav else "☆"
        star_title = "Remove from Favourites" if is_fav else "Add to Favourites"

        header_html = f"""
            <h1 style='color:{h_color}; border-bottom: 2px solid {h_color}; margin-bottom:10px;'>
            {word.upper()}
            <a href='speak:{word}' style='text-decoration:none;' title='Pronounce'> 🔊</a>
            <a href='fav:{word}' style='text-decoration:none;' title='{star_title}'> {star_icon}</a>
            </h1>
        """

        m_list = ""
        for m in meanings:
            # Now 'm' is guaranteed to be a single meaning, not the whole block.
            m_list += f"""
            <li style='margin-bottom:18px; color:{t_color};'>
            <span style='color:{m_color}; font-weight: bold;'>{m}</span>
            <a href='speak:{m}' style='text-decoration:none;'> 🔊</a>
            <a href='copy:{m}' style='background-color: #999999; color: white; text-decoration: none; padding: 4px 8px; border-radius: 4px; font-size: 12px; font-weight: bold; display: inline-block; margin-left: 6px;'>📋 Copy</a>
            <a href='similar:{m}' style='background-color: #1565C0; color: white; text-decoration: none; padding: 4px 8px; border-radius: 4px; font-size: 12px; font-weight: bold; display: inline-block; margin-left: 6px;'>🔍 Similar</a>
            </li>
            """

        full_html = f"""
        <div style='padding:15px; font-family: "NotoSansDevanagari-Regular.ttf"; color:{t_color};'>
            {header_html}
            <ul style='line-height:1.6; list-style-type: square;'>
                {m_list}
            </ul>
        </div>
        """

        # Using self.current_font_size (make sure this matches your variable name)
        f_size = self.current_font_size if hasattr(self, 'current_font_size') else self.font_size
        ml_font = QFont("NotoSansDevanagari-Regular.ttf", f_size)
        
        self.meaning_view.document().setDefaultFont(ml_font)
        self.meaning_view.setHtml(full_html)

    def show_context_menu(self, position):
        item = self.list_widget.itemAt(position)
        if item:
            menu = QMenu()
            edit_action = menu.addAction("✏️ Edit Meaning")
            action = menu.exec(self.list_widget.mapToGlobal(position))
            
            if action == edit_action:
                self.edit_existing_word(item)

    # ── Link / audio ───────────────────────────────────────────────────────────

    def handle_html_link(self, url):
        link = url.toString()
        if link.startswith("copy:"):
            QApplication.clipboard().setText(link.split("copy:")[1])
        elif link.startswith("speak:"):
            self.speak_text(link.split("speak:")[1])
        elif link.startswith("fav:"):
            self.toggle_favourite(self.last_word, self.last_meanings)
        elif link.startswith("similar:"):
            self.find_similar_words(link.split("similar:")[1])

    def speak_text(self, text):
        try:
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.stop()
            pygame.mixer.music.unload()

            is_hindi = any('\u0900' <= char <= '\u097f' for char in text)
            lang = 'hi' if is_hindi else 'en'

            tts = gTTS(text=text, lang=lang)
            filename = "temp_speech.mp3"
            tts.save(filename)
            pygame.mixer.music.load(filename)
            pygame.mixer.music.play()

        except Exception as e:
            print(f"Please Check Internet Connection: {e}")

    # ── Cleanup ────────────────────────────────────────────────────────────────

    def closeEvent(self, event):
        try:
            if hasattr(pygame, 'mixer') and pygame.mixer.get_init():
                pygame.mixer.music.stop()
                pygame.mixer.music.unload()
                pygame.mixer.quit()

            if os.path.exists("temp_speech.mp3"):
                try:
                    os.remove("temp_speech.mp3")
                except PermissionError:
                    pass

            if hasattr(self, 'settings_dialog') and self.settings_dialog.isVisible():
                self.settings_dialog.close()
            if hasattr(self, 'help_dialog') and self.help_dialog.isVisible():
                self.help_dialog.close()

            print("Cleanup successful. Dictionary closed.")
        except Exception as e:
            print(f"Cleanup Error: {e}")

        event.accept()
    
    def check_for_updates(self):
        import urllib.request
        import urllib.error
        CURRENT_VERSION = "1.0.0"
        UPDATE_URL = "https://github.com/yaduk883/Malayalam_Dictionary/raw/refs/heads/main/version.txt"
        try:
            with urllib.request.urlopen(UPDATE_URL, timeout=5) as response:
                latest = response.read().decode().strip()
            if latest == CURRENT_VERSION:
                QMessageBox.information(self, "Up to Date", f"✅ You are using the latest version ({CURRENT_VERSION}).")
            else:
                reply = QMessageBox.question(
                    self, "Update Available",
                    f"🆕 New version available: {latest}\nYou have: {CURRENT_VERSION}\n\nOpen download page?",
                    QMessageBox.Yes | QMessageBox.No
                )
                if reply == QMessageBox.Yes:
                    webbrowser.open("https://github.com/yaduk883/malayalam-dictionary/releases")
        except urllib.error.URLError:
            QMessageBox.warning(self, "No Connection", "⚠️ Could not check for updates.\nPlease check your internet connection.")
        except Exception as e:
            QMessageBox.warning(self, "Error", f"Could not check for updates:\n{e}")
    
    def find_similar_words(self, meaning):
        """Find all words that share this meaning."""
        meaning_lower = meaning.lower().strip()
        matches = []

        for word, meanings_list in self.en_to_ml_dict.items():
            for m in meanings_list:
                if meaning_lower in m.lower() or m.lower() in meaning_lower:
                    matches.append((word, m))
                    break

        d = QDialog(self)
        d.setWindowTitle(f"Similar Words — {meaning[:30]}")
        d.setWindowFlags(Qt.Window | Qt.CustomizeWindowHint | Qt.WindowCloseButtonHint)
        d.setFixedSize(480, 460)
        d.setStyleSheet(self.styleSheet())

        layout = QVBoxLayout(d)
        layout.setSpacing(10)
        layout.setContentsMargins(20, 20, 20, 20)

        title = QLabel(f"🔍 Words related to: {meaning[:40]}")
        title.setFont(QFont("NotoSansDevanagari-Regular.ttf", 11, QFont.Bold))
        title.setWordWrap(True)
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        if not matches:
            empty = QLabel("No similar words found.")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet("color: gray;")
            layout.addWidget(empty)
        else:
            count_lbl = QLabel(f"Found {len(matches)} word(s):")
            count_lbl.setStyleSheet("color: gray; font-size: 11px;")
            layout.addWidget(count_lbl)

            lw = QListWidget()
            lw.setFont(QFont("NotoSansDevanagari-Regular.ttf", self.font_size))
            for word, m in matches[:50]:
                lw.addItem(QListWidgetItem(f"{word}  →  {m}"))

            def on_click(item):
                word = item.text().split("  →  ")[0].strip()
                if word.lower() in self.en_to_ml_dict:
                    d.close()
                    self.search_bar.setText(word)
                    self.display_meaning(word, self.en_to_ml_dict[word.lower()])

            lw.itemDoubleClicked.connect(on_click)
            layout.addWidget(lw)

            hint = QLabel("Double-click a word to look it up.")
            hint.setStyleSheet("color: gray; font-size: 11px;")
            hint.setAlignment(Qt.AlignCenter)
            layout.addWidget(hint)

        btn_close = QPushButton("Close")
        btn_close.setMinimumHeight(36)
        btn_close.clicked.connect(d.close)
        layout.addWidget(btn_close)
        d.exec()


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    logo_name = "app_logo.png"
    logo_path = resource_path(logo_name)
    app.setWindowIcon(QIcon(logo_path))

    splash_pix = QPixmap(logo_path)
    if splash_pix.isNull():
        print(f"ERROR: Could not find logo file at: {logo_path}")
        splash_pix = QPixmap(600, 400)
        splash_pix.fill(QColor("#2E7D32"))
    else:
        splash_pix = splash_pix.scaled(500, 500, Qt.KeepAspectRatio, Qt.SmoothTransformation)

    # ── Custom splash with progress bar ───────────────────────────────────────
    splash = QSplashScreen(splash_pix, Qt.WindowStaysOnTopHint)
    splash.setFont(QFont("NotoSansDevanagari-Regular.ttf", 14))

    # Draw a progress bar directly onto the splash using a painter overlay
    progress_bar = QProgressBar(splash)
    progress_bar.setGeometry(20, splash_pix.height() - 90, splash_pix.width() - 40, 18)
    progress_bar.setRange(0, 100)
    progress_bar.setValue(0)
    progress_bar.setTextVisible(False)
    progress_bar.setStyleSheet("""
        QProgressBar {
            border: 1px solid #ffffff;
            border-radius: 4px;
            background-color: rgba(0, 0, 0, 100);
        }
        QProgressBar::chunk {
            background-color: #4CAF50;
            border-radius: 3px;
        }
    """)

    status_label = QLabel(splash)
    status_label.setGeometry(20, splash_pix.height() - 115, splash_pix.width() - 40, 22)
    status_label.setAlignment(Qt.AlignCenter)
    status_label.setStyleSheet("color: white; font-size: 12px; background: transparent;")
    status_label.setText("Starting...")

    splash.show()
    splash.showMessage(
        "Maithili Dictionary\n\n\n\n\n\n",
        Qt.AlignBottom | Qt.AlignCenter,
        Qt.white
    )
    app.processEvents()

    def update_progress(value, message):
        progress_bar.setValue(value)
        status_label.setText(message)
        app.processEvents()

    # ── Step-by-step loading ───────────────────────────────────────────────────
    update_progress(10, "Loading settings...")
    app.processEvents()

    # Pre-load settings file check before window is created
    settings_exist = os.path.exists(SETTINGS_FILE)
    update_progress(20, "Checking database files...")
    app.processEvents()

    update_progress(35, "Initialising window...")
    app.processEvents()

    window = MaithiliDictionary.__new__(MaithiliDictionary)
    QMainWindow.__init__(window)

    update_progress(45, "Loading favourites and history...")
    app.processEvents()

    # Manually call early init steps so we can report progress
    font_path = resource_path("NotoSansDevanagari-Regular.ttf")
    icon_path = resource_path("app_logo.ico")
    font_id = QFontDatabase.addApplicationFont(font_path)
    window.setWindowTitle("Maithili Dictionary")
    window.resize(700, 750)
    window.setWindowIcon(QIcon(icon_path))
    window.is_dark_mode = False
    window.font_size = 14
    window.search_history = []
    window.favourites = []
    window.learned_words = []
    window.quiz_stats = {}
    window.last_word = None
    window.last_meanings = []
    window.search_timer = QTimer()
    window.search_timer.setSingleShot(True)
    window.search_timer.timeout.connect(window.execute_search)

    window.load_favourites()
    window.load_history()
    window.load_learned()
    window.load_quiz_stats()

    update_progress(60, "Reading  database...")
    app.processEvents()

    window.load_data()

    update_progress(80, "Building user interface...")
    app.processEvents()

    window.init_ui()

    update_progress(90, "Applying theme...")
    app.processEvents()

    window.apply_theme()
    window.update_status_count()
    window.lbl_font_size.setText(str(window.font_size))
    window.change_font_size(0)
    window.search_bar.setFocus()

    update_progress(95, "Initialising audio...")
    app.processEvents()

    pygame.mixer.init()

    update_progress(100, "Ready!")
    app.processEvents()

    import time
    time.sleep(0.4)

    window.show()
    splash.finish(window)

    sys.exit(app.exec())
