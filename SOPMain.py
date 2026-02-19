# ============================================================
# SOP RECORDER — FULL FEATURED WITH MINIMIZE & RESTORE CENTER
# Author: KudosGAN
# Description:
#   - Records mouse & keyboard actions
#   - Captures screenshots with highlights
#   - AI-assisted SOP summaries
#   - PDF / Word export
#   - Countdown-based auto-minimize floating recorder
#   - Click-to-restore GUI to screen center
#   - Preserves button colors & dark theme
# ============================================================

import sys
import os
import shutil
import ctypes
from datetime import datetime
from PIL import Image, ImageDraw
from pynput import mouse, keyboard
from PySide6.QtWidgets import (
    QApplication, QWidget, QPushButton, QLabel, QVBoxLayout,
    QHBoxLayout, QMessageBox, QFileDialog, QInputDialog, QGraphicsOpacityEffect
)
from PySide6.QtGui import QIcon
from PySide6.QtCore import Qt, QPropertyAnimation, QEasingCurve, QTimer, QRect
from fpdf import FPDF
from docx import Document
from docx.shared import Inches
from ai_summary import RuleBasedSummaryEngine
import re
import mss
import mss.tools

from ctypes import wintypes

# ============================================================
# Helper functions
# ============================================================

def sanitize_text(text):
    """Remove unwanted control characters for safe export."""
    if text is None:
        return ""
    return re.sub(r'[\x00-\x1f\x7f-\x9f]', '', str(text))

def resource_path(relative_path):
    """Support PyInstaller resource path."""
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)

logo_path = resource_path("images/k.png")

# ------------------------------------------------------------
# Multi-monitor helper
# ------------------------------------------------------------
def get_monitor_bounds(x, y):
    user32 = ctypes.windll.user32
    MONITOR_DEFAULTTONEAREST = 2

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    monitor = user32.MonitorFromPoint(
        wintypes.POINT(x, y),
        MONITOR_DEFAULTTONEAREST
    )

    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))

    r = info.rcMonitor
    return r.left, r.top, r.right, r.bottom

# ============================================================
# Recorder Controller
# ============================================================
class RecorderController:
    def __init__(self, update_callback=None):
        self.recording = False
        self.mouse_listener = None
        self.keyboard_listener = None
        self.step_count = 0
        self.steps = []
        self.screenshot_folder = "screenshots"
        os.makedirs(self.screenshot_folder, exist_ok=True)
        self.highlight_shape = "circle"
        self.update_callback = update_callback

        # --- NEW: typing & shortcut handling ---
        self.typing_buffer = ""
        self.modifiers = set()
        self.shortcut_keys = {"Key.enter", "Key.esc", "Key.delete", "Key.backspace", "Key.tab"}

    def start(self):
        if self.recording: return
        self.recording = True
        self.step_count = 0
        self.steps.clear()
        self.mouse_listener = mouse.Listener(on_click=self.on_click)
        self.keyboard_listener = keyboard.Listener(on_press=self.on_key_press)
        self.mouse_listener.start()
        self.keyboard_listener.start()

    def stop(self):
        self.recording = False
        if self.mouse_listener: self.mouse_listener.stop()
        if self.keyboard_listener: self.keyboard_listener.stop()

    def set_highlight_shape(self, shape):
        self.highlight_shape = shape

    # ------------------------------------------------------------
    # Screenshot capture (multi-monitor safe)
    # ------------------------------------------------------------
    def capture_screenshot(self, step_number, click_pos=None):
        filename = os.path.join(self.screenshot_folder, f"step_{step_number:03d}.png")
        with mss.mss() as sct:
            if click_pos:
                x, y = click_pos
                left, top, right, bottom = get_monitor_bounds(x, y)
                bbox = {"left": left, "top": top, "width": right-left, "height": bottom-top}
                img = sct.grab(bbox)
            else:
                monitor = sct.monitors[1]  # capture primary monitor only
                img = sct.grab(monitor)

            # Convert to PIL Image
            image = Image.frombytes("RGB", img.size, img.rgb)

            # Highlight click if needed
            if click_pos and self.highlight_shape:
                local_x = x - left
                local_y = y - top
                draw = ImageDraw.Draw(image)
                size = 30
                if self.highlight_shape == "circle":
                    draw.ellipse((local_x-size, local_y-size, local_x+size, local_y+size), outline="red", width=3)
                elif self.highlight_shape == "square":
                    draw.rectangle((local_x-size, local_y-size, local_x+size, local_y+size), outline="red", width=3)

            image.save(filename)
        return filename

    # ------------------------------------------------------------
    # Flush typing buffer into one step
    # ------------------------------------------------------------
    def flush_typing_buffer(self):
        if not self.typing_buffer.strip():
            return

        self.step_count += 1
        path = self.capture_screenshot(self.step_count)

        step = {
            "step": self.step_count,
            "type": "typing",
            "text": self.typing_buffer,
            "screenshot": path,
            "timestamp": datetime.now().isoformat()
        }
        self.steps.append(step)

        if self.update_callback:
            self.update_callback(f"Typed: {self.typing_buffer}", self.step_count)

        self.typing_buffer = ""

    # ------------------------------------------------------------
    # Mouse & keyboard event handlers
    # ------------------------------------------------------------
    def on_click(self, x, y, button, pressed):
        if not self.recording or not pressed: return

        # Flush any typing before mouse click
        self.flush_typing_buffer()

        self.step_count += 1
        path = self.capture_screenshot(self.step_count, click_pos=(x, y))
        step = {
            "step": self.step_count,
            "type": "mouse_click",
            "button": str(button),
            "position": {"x": x, "y": y},
            "screenshot": path,
            "timestamp": datetime.now().isoformat()
        }
        self.steps.append(step)
        if self.update_callback:
            self.update_callback(f"Mouse: {button} at ({x}, {y})", self.step_count)

    def on_key_press(self, key):
        if not self.recording:
            return

        key_str = str(key)

        # --------------------------
        # Track modifier keys
        # --------------------------
        if key_str in ["Key.ctrl_l", "Key.ctrl_r", "Key.shift", "Key.shift_r", "Key.alt_l", "Key.alt_r"]:
            self.modifiers.add(key_str)
            return

        # --------------------------
        # Detect shortcuts (Ctrl + key, Alt + key)
        # --------------------------
        if self.modifiers:
            self.flush_typing_buffer()
            self.step_count += 1
            path = self.capture_screenshot(self.step_count)

            shortcut = "+".join([m.replace("Key.", "").upper() for m in self.modifiers])
            shortcut += f"+{key_str.replace('Key.', '').upper()}"

            step = {
                "step": self.step_count,
                "type": "shortcut",
                "shortcut": shortcut,
                "screenshot": path,
                "timestamp": datetime.now().isoformat()
            }
            self.steps.append(step)

            if self.update_callback:
                self.update_callback(f"Shortcut: {shortcut}", self.step_count)

            self.modifiers.clear()
            return

        # --------------------------
        # Important keys → flush typing + screenshot
        # --------------------------
        if key_str in self.shortcut_keys:
            self.flush_typing_buffer()
            self.step_count += 1
            path = self.capture_screenshot(self.step_count)

            step = {
                "step": self.step_count,
                "type": "key_action",
                "key": key_str.replace("Key.", ""),
                "screenshot": path,
                "timestamp": datetime.now().isoformat()
            }
            self.steps.append(step)

            if self.update_callback:
                self.update_callback(f"Key: {key_str}", self.step_count)

            return

        # --------------------------
        # Normal typing → buffer only
        # --------------------------
        try:
            char = key.char
            if char:
                self.typing_buffer += char
        except AttributeError:
            pass

        # --------------------------
        # Flush typing buffer on Enter
        # --------------------------
        if key_str in ["Key.enter"]:
            self.flush_typing_buffer()

    # ------------------------------------------------------------
    # Export PDF
    # ------------------------------------------------------------
    def export_pdf(self, filename, include_ai=False):
        pdf = FPDF()
        pdf.set_auto_page_break(auto=True, margin=15)
        pdf.add_page()
        pdf.set_font("Arial", "B", 16)
        pdf.cell(0, 10, "SOP Recording", ln=True, align="C")
        engine = RuleBasedSummaryEngine(self.steps) if include_ai else None
        for step in self.steps:
            pdf.set_font("Arial", "B", 12)
            pdf.ln(5)
            pdf.cell(0, 10, f"Step {step['step']} - {step['type']}", ln=True)
            if include_ai:
                summary = engine._mouse_summary(step) if step["type"]=="mouse_click" else engine._key_summary(step)
                pdf.set_font("Arial", "", 11)
                pdf.multi_cell(0, 6, sanitize_text(f"AI Summary: {summary}"))
            pdf.set_font("Arial", "", 12)
            if step['type']=="mouse_click":
                pdf.cell(0,8,f"Button: {step['button']}, Position: {step['position']}", ln=True)
            elif step['type']=="typing":
                pdf.cell(0,8,f"Typed: {sanitize_text(step['text'])}", ln=True)
            elif step['type']=="shortcut":
                pdf.cell(0,8,f"Shortcut: {sanitize_text(step['shortcut'])}", ln=True)
            else:
                pdf.cell(0,8,f"Key: {sanitize_text(step.get('key',''))}", ln=True)
            pdf.image(step['screenshot'], w=150)
        pdf.output(filename)

    # ------------------------------------------------------------
    # Export Word
    # ------------------------------------------------------------
    def export_word(self, filename, include_ai=False):
        doc = Document()
        doc.add_heading("SOP Recording", 0)
        engine = RuleBasedSummaryEngine(self.steps) if include_ai else None
        for step in self.steps:
            doc.add_heading(f"Step {step['step']} - {step['type']}", level=1)
            if include_ai:
                summary = engine._mouse_summary(step) if step["type"]=="mouse_click" else engine._key_summary(step)
                doc.add_paragraph(f"AI Summary: {sanitize_text(summary)}")
            if step['type']=="mouse_click":
                doc.add_paragraph(f"Button: {step['button']}, Position: {step['position']}")
            elif step['type']=="typing":
                doc.add_paragraph(f"Typed: {sanitize_text(step['text'])}")
            elif step['type']=="shortcut":
                doc.add_paragraph(f"Shortcut: {sanitize_text(step['shortcut'])}")
            else:
                doc.add_paragraph(f"Key: {sanitize_text(step.get('key',''))}")
            doc.add_picture(step['screenshot'], width=Inches(4.5))
        doc.save(filename)

    def clear_screenshots(self):
        if os.path.exists(self.screenshot_folder):
            shutil.rmtree(self.screenshot_folder)
            os.makedirs(self.screenshot_folder, exist_ok=True)

# ============================================================
# MainWindow GUI remains unchanged
# ============================================================

# ============================================================
# Main Window GUI
# ============================================================

class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("SOP Recorder")
        self.resize(800, 400)
        self.recorder = RecorderController(
            update_callback=self.update_activity_ui
        )

        # --------------------------
        # Taskbar Icon
        # --------------------------
        self.icon_path = os.path.join(os.path.dirname(__file__), "images", "k.ico")
        if os.path.exists(self.icon_path):
            self.setWindowIcon(QIcon(self.icon_path))

        # --------------------------
        # Recorder
        # --------------------------
        self.recorder = RecorderController(update_callback=self.update_activity_ui)

        # --------------------------
        # Styles
        # --------------------------
        self.setStyleSheet("""
            QWidget { background-color: #1e1e2f; color: #ffffff; font-family: Segoe UI; }
        """)

        # Status Label
        self.status_label = QLabel("SYSTEM IDLE", alignment=Qt.AlignCenter)
        self.status_label.setStyleSheet("QLabel { font-size:14px; color:#555577; font-weight:bold; }")

        # Pulsing Dot
        self.dot = QLabel("● REC", alignment=Qt.AlignCenter)
        self.dot.setStyleSheet("QLabel { color:#ff4d4d; font-size:22px; font-weight:bold; }")
        self.dot.hide()
        self.dot_opacity = QGraphicsOpacityEffect(self.dot)
        self.dot.setGraphicsEffect(self.dot_opacity)
        self.pulse_anim = QPropertyAnimation(self.dot_opacity, b"opacity")
        self.pulse_anim.setDuration(800)
        self.pulse_anim.setStartValue(1.0)
        self.pulse_anim.setEndValue(0.2)
        self.pulse_anim.setLoopCount(-1)

        # Activity & Stats
        self.activity_log = QLabel("Ready to capture SOP...", alignment=Qt.AlignCenter)
        self.stats_badge = QLabel("STEPS: 0", alignment=Qt.AlignCenter)
        self.stats_badge.setFixedWidth(120)
        self.stats_badge.setStyleSheet("""
            QLabel { background-color:#2a2a40; border:1px solid #3d3d5c; border-radius:5px;
                    padding:5px; font-size:11px; color:#00ffcc; }
        """)

       # Buttons
        self.start_button = QPushButton("START SESSION")
        self.stop_button = QPushButton("STOP SESSION")
        self.stop_button.setEnabled(False)

        button_style = """
            QPushButton { background-color: #2ecc71; border-radius:5px; padding:12px;
                          font-size:13px; color:black; font-weight:bold; }
        """
        stop_style = """
            QPushButton { background-color: #e74c3c; border-radius:5px; padding:12px;
                          font-size:13px; color:white; font-weight:bold; }
            QPushButton:disabled { background-color:#333344; color:#666; }
        """
        self.start_button.setStyleSheet(button_style)
        self.stop_button.setStyleSheet(stop_style)

        self.export_pdf_btn = QPushButton("PDF EXPORT")
        self.export_word_btn = QPushButton("WORD EXPORT")
        self.ai_btn = QPushButton(" AI ANALYZE")
        for btn in [self.export_pdf_btn, self.export_word_btn, self.ai_btn]:
            btn.setStyleSheet(button_style.replace("#2ecc71","#3498db").replace("black","white"))


 # 5. Footer
        self.footer_label = QLabel("© i3A Platform — Application rights and access controlled. Created by KudosGAN")
        self.footer_label.setAlignment(Qt.AlignCenter)
        self.footer_label.setFixedHeight(10)  # small fixed height so it doesn't push buttons
        self.footer_label.setStyleSheet("QLabel { font-size: 9px; color: #444466; margin-bottom: 2px; }")

        # Layout
        main_layout = QVBoxLayout()
        main_layout.addWidget(self.status_label)
        main_layout.addWidget(self.dot)
        main_layout.addWidget(self.activity_log)
        main_layout.addWidget(self.stats_badge)

        # Buttons row
        btn_row = QHBoxLayout()
        btn_row.addWidget(self.start_button)
        btn_row.addWidget(self.stop_button)
        main_layout.addLayout(btn_row)

        # Export row
        export_row = QHBoxLayout()
        export_row.addWidget(self.export_pdf_btn)
        export_row.addWidget(self.export_word_btn)
        export_row.addWidget(self.ai_btn)
        main_layout.addLayout(export_row)
        

        # Small spacer to push footer slightly down (optional)
        main_layout.addSpacing(1) 

        # Footer
        main_layout.addWidget(self.footer_label)

        self.setLayout(main_layout)


        # Signals
        self.start_button.clicked.connect(self.start_session)
        self.stop_button.clicked.connect(self.restore_gui)
        self.export_pdf_btn.clicked.connect(lambda: self.export_process("pdf"))
        self.export_word_btn.clicked.connect(lambda: self.export_process("word"))
        self.ai_btn.clicked.connect(self.ai_summary)

        # Minimize flag
        self.is_mini = False
        self.countdown_val = 5
        self.timer = QTimer()
        self.timer.timeout.connect(self.run_countdown)

        # Allow dot click to restore
        self.dot.mousePressEvent = lambda e: self.restore_gui()

    # --------------------------
    # Start session
    # --------------------------
    def start_session(self):
        shape, ok = QInputDialog.getItem(self,"Marker","Highlight Shape:",["Circle","Square"],0,False)
        if ok:
            self.recorder.set_highlight_shape(shape.lower())
            self.status_label.setText("SESSION ACTIVE")
            self.dot.show(); self.pulse_anim.start()
            self.start_button.setEnabled(False)
            self.stop_button.setEnabled(True)
            self.recorder.start()
            self.countdown_val = 5
            self.timer.start(1000)

    def run_countdown(self):
        self.countdown_val -= 1
        if self.countdown_val > 0:
            self.status_label.setText(f"STARTING IN {self.countdown_val}")
        else:
            self.timer.stop()
            self.minimize_to_tray()

    # --------------------------
    # Minimize
    # --------------------------
    def minimize_to_tray(self):
        self.is_mini = True
        self.hide()
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setFixedSize(80,80)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.width()-120, screen.height()-160)
        for w in [self.status_label,self.activity_log,self.stats_badge,
                  self.start_button,self.stop_button,self.export_pdf_btn,self.export_word_btn,self.ai_btn]:
            w.hide()
        self.dot.show(); self.pulse_anim.start()
        self.show()

  # --------------------------
    # Restore GUI to center
    # --------------------------
    
    def restore_gui(self):
        self.is_mini = False
        self.hide()
        self.setWindowFlags(Qt.Window)
        self.setFixedSize(800,400)
        screen = QApplication.primaryScreen().availableGeometry()
        self.move((screen.width()-800)//2,(screen.height()-400)//2)

        # Show components
        for w in [self.status_label,self.activity_log,self.stats_badge,
                  self.start_button,self.stop_button,self.export_pdf_btn,self.export_word_btn,self.ai_btn]:
            w.show()
        self.dot.hide(); self.pulse_anim.stop()

        self.status_label.setText("SESSION COMPLETE")
        self.status_label.setStyleSheet("font-size: 14px; font-weight: bold; color: white;")
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.recorder.stop()
        self.show()
    """
# --------------------------
# Restore GUI to center (with animation)
# --------------------------
    def restore_gui(self):
        self.is_mini = False
        self.hide()
        self.setWindowFlags(Qt.Window)
        self.setFixedSize(800,400)

        screen = QApplication.primaryScreen().availableGeometry()
        target_x = (screen.width()-800)//2
        target_y = (screen.height()-400)//2

        # Start from current mini-window position
        start_geometry = self.geometry()
        end_geometry = QRect(target_x, target_y, 800, 400)

        # Animation
        anim = QPropertyAnimation(self, b"geometry")
        anim.setDuration(500)  # half-second animation
        anim.setStartValue(start_geometry)
        anim.setEndValue(end_geometry)
        anim.setEasingCurve(QEasingCurve.InOutQuad)
        anim.start()

        # Show components after animation
        for w in [self.status_label,self.activity_log,self.stats_badge,
                self.start_button,self.stop_button,self.export_pdf_btn,self.export_word_btn,self.ai_btn]:
            w.show()
        self.dot.hide(); self.pulse_anim.stop()

        self.status_label.setText("SESSION COMPLETE")
        self.status_label.setStyleSheet("font-size: 14px; font-weight: bold; color: white;")
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.recorder.stop()
        self.show()
     """

    # --------------------------
    # Update activity UI
    # --------------------------
    def update_activity_ui(self, action, count):
        self.activity_log.setText(action)
        self.stats_badge.setText(f"STEPS: {count}")

    # --------------------------
    # AI Summary
    # --------------------------
    def ai_summary(self):
        if not self.recorder.steps:
            QMessageBox.warning(self, "Empty", "Capture data first.")
            return
        engine = RuleBasedSummaryEngine(self.recorder.steps)
        QMessageBox.information(self, "AI Summary", engine.summarize())

    # --------------------------
    # Export
    # --------------------------
    def export_process(self, kind):
        if not self.recorder.steps:
            QMessageBox.warning(self, "Empty", "Capture data first.")
            return

        ai = QMessageBox.question(
            self, "AI", "Enable AI Analyze?"
        ) == QMessageBox.Yes

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save",
            "",
            "PDF (*.pdf)" if kind == "pdf" else "Word (*.docx)"
        )

        if path:
            if kind == "pdf":
                self.recorder.export_pdf(path, ai)
            else:
                self.recorder.export_word(path, ai)

    # --------------------------
    # Cleanup
    # --------------------------
    def closeEvent(self, event):
        self.recorder.clear_screenshots()
        event.accept()

# ============================================================
# App Entry
# ============================================================
if __name__=="__main__":
    try:
        myappid=u'kudos.sop.recorder.1'
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except: pass
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
