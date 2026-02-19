import re

def sanitize_text(text):
    if text is None:
        return ""
    return re.sub(r'[\x00-\x1f\x7f-\x9f]', '', str(text))


class RuleBasedSummaryEngine:
    def __init__(self, steps):
        self.steps = steps

    def summarize(self):
        lines = []
        lines.append("========================================")
        lines.append("        STANDARD OPERATING PROCEDURE     ")
        lines.append("========================================\n")

        for step in self.steps:
            if step["type"] == "mouse_click":
                line = self._mouse_summary(step)
            elif step["type"] in ["key_press", "key_action", "typing", "shortcut"]:
                line = self._key_summary(step)
            else:
                line = f"Perform step {step['step']}."

            lines.append(f"Step {step['step']}: {line}")
            lines.append("")

        lines.append("========================================")
        lines.append("End of SOP")
        lines.append("========================================")

        return "\n".join(lines)

    def summarize_step(self, step):
        """
        Summary for one single step
        """
        if step["type"] == "mouse_click":
            return self._mouse_summary(step)
        elif step["type"] in ["key_press", "key_action", "typing", "shortcut"]:
            return self._key_summary(step)
        else:
            return f"Perform step {step['step']}."

    # ---------------------------
    # Mouse Summary
    # ---------------------------
    def _mouse_summary(self, step):
        button = step["button"]
        pos = step.get("position", {"x": 0, "y": 0})
        x, y = pos["x"], pos["y"]

        target = self._click_target_description(button)
        position_meaning = self._screen_position_meaning(x, y)

        return f"{target} at {position_meaning} (x={x}, y={y})."

    # ---------------------------
    # Keyboard Summary
    # ---------------------------
    def _key_summary(self, step):
        # Handle new step types safely
        if step["type"] == "key_action":
            key = sanitize_text(step.get("key", ""))
            group, readable = self._shortcut_group_readable(key)
            if group:
                return f"{group} using {readable}."
            return f"Press {readable}."

        elif step["type"] == "typing":
            text = sanitize_text(step.get("text", ""))
            return f"Typed text: {text}"

        elif step["type"] == "shortcut":
            sc = sanitize_text(step.get("shortcut", ""))
            return f"Shortcut used: {sc}"

        elif step["type"] == "key_press":
            key = sanitize_text(step.get("key", ""))
            group, readable = self._shortcut_group_readable(key)
            if group:
                return f"{group} using {readable}."
            return f"Press {readable}."

        else:
            return f"Unknown keyboard step."

    # ---------------------------
    # Click target description
    # ---------------------------
    def _click_target_description(self, button):
        if "left" in button.lower():
            return "Left-click"
        if "right" in button.lower():
            return "Right-click"
        if "middle" in button.lower():
            return "Middle-click"
        return "Click"

    # ---------------------------
    # Screen position meaning
    # ---------------------------
    def _screen_position_meaning(self, x, y):
        try:
            from screeninfo import get_monitors
            monitor = get_monitors()[0]
            w, h = monitor.width, monitor.height
        except Exception:
            w, h = 1920, 1080

        if x < w * 0.25:
            horiz = "Left"
        elif x > w * 0.75:
            horiz = "Right"
        else:
            horiz = "Center"

        if y < h * 0.25:
            vert = "Top"
        elif y > h * 0.75:
            vert = "Bottom"
        else:
            vert = "Middle"

        if horiz == "Left" and vert == "Top":
            quad = "Top-Left"
        elif horiz == "Right" and vert == "Top":
            quad = "Top-Right"
        elif horiz == "Left" and vert == "Bottom":
            quad = "Bottom-Left"
        elif horiz == "Right" and vert == "Bottom":
            quad = "Bottom-Right"
        else:
            quad = "Center"

        return f"{quad} ({horiz} / {vert})"

    # ---------------------------
    # Shortcut grouping + human readable
    # ---------------------------
    def _shortcut_group_readable(self, key):
        key_lower = key.lower()

        # ------------- Shortcuts -------------
        if "ctrl" in key_lower and "c" in key_lower:
            return "Copy the selected text", "Ctrl + C"

        if "ctrl" in key_lower and "v" in key_lower:
            return "Paste the copied content", "Ctrl + V"

        if "ctrl" in key_lower and "x" in key_lower:
            return "Cut the selected content", "Ctrl + X"

        if "ctrl" in key_lower and "a" in key_lower:
            return "Select all content", "Ctrl + A"

        if "ctrl" in key_lower and "z" in key_lower:
            return "Undo the last action", "Ctrl + Z"

        if "ctrl" in key_lower and "y" in key_lower:
            return "Redo the last action", "Ctrl + Y"

        if "alt" in key_lower and "tab" in key_lower:
            return "Switch between open applications", "Alt + Tab"

        # ------------- Navigation -------------
        if "enter" in key_lower:
            return None, "Enter"

        if "tab" in key_lower:
            return None, "Tab"

        if "esc" in key_lower:
            return None, "Esc"

        if "shift" in key_lower:
            return None, "Shift"

        if "backspace" in key_lower:
            return None, "Backspace"

        if "space" in key_lower:
            return None, "Space"

        # ------------- Default -------------
        return None, key.replace("Key.", "")
