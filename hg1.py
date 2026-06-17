"""
hand_gesture_control.py
Single-file runnable script to control a laptop by hand gestures.

Features:
- Full mouse control (index finger moves cursor)
- Left click (index+middle fingers pinched / quick tap gesture)
- Right click (index+middle both up + distance large OR two-finger tap)
- Scroll: pinch (thumb+index) and move finger up/down
- Volume Up / Down: thumb up / thumb down
- Tab switching: swipe left/right (Ctrl+Tab / Ctrl+Shift+Tab)
- Show all windows / Minimize: swipe up (Win+Tab) / swipe down (Win+D)
- Sleep mode: fist gesture
- Open application: "call me" (configurable) gesture

Notes:
- Tune thresholds if detection is noisy.
- Make sure your camera is positioned so your hand is clear in the frame.
- Configure APP_COMMAND to your desired application (path or command).
"""

import cv2
import mediapipe as mp
import time
import math
import platform
import subprocess
import os
import sys
from collections import deque

# pip modules for keyboard/mouse control
import pyautogui

# --- Configuration ---
CAM_W, CAM_H = 1280, 720           # camera frame size (we'll request this)
SMOOTHING = 7                      # higher = smoother cursor
CLICK_DISTANCE_THRESHOLD = 40      # px threshold for pinch click
SCROLL_SENSITIVITY = 20            # change scroll amount
SWIPE_HISTORY = 8                  # frames to consider for swipe
SWIPE_THRESHOLD = 200              # pixel total displacement for swipe
DEBOUNCE_TIME = 0.6                # seconds to wait after a gesture action
PINCH_SCROLL_MIN_DIST = 20         # min pinch distance to consider scroll active

# Set your application command here. Examples:
# Windows: r"C:\Program Files\Google\Chrome\Application\chrome.exe"
# or simply "chrome" if chrome is on PATH.
# Mac: "open -a 'Visual Studio Code'"
# Linux: "code" or "google-chrome"
APP_COMMAND = "C:\\Users\\Manoj\\AppData\\Roaming\\Microsoft\\Windows\\Start Menu\\Programs\\Visual Studio Code\\Visual Studio Code.lnk"

# For volume key emulation on Windows we use ctypes. Fallback to keyboard shortcuts otherwise.
IS_WINDOWS = platform.system().lower().startswith("win")
IS_MAC = platform.system().lower().startswith("darwin")
IS_LINUX = platform.system().lower().startswith("linux")

if IS_WINDOWS:
    import ctypes
    # virtual key codes
    VK_VOLUME_UP = 0xAF
    VK_VOLUME_DOWN = 0xAE
    KEYEVENTF_EXTENDEDKEY = 0x0001
    KEYEVENTF_KEYUP = 0x0002

# --- Utility functions ---

def press_volume_up():
    if IS_WINDOWS:
        ctypes.windll.user32.keybd_event(VK_VOLUME_UP, 0, KEYEVENTF_EXTENDEDKEY, 0)
        time.sleep(0.01)
        ctypes.windll.user32.keybd_event(VK_VOLUME_UP, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)
    else:
        # attempt with system shortcuts
        # macOS: use AppleScript
        if IS_MAC:
            subprocess.run(["osascript", "-e", "set volume output volume ((output volume of (get volume settings)) + 6) --increase"])
        else:
            # Linux: try amixer (requires ALSA utils)
            try:
                subprocess.run(["amixer", "-D", "pulse", "sset", "Master", "5%+"])
            except Exception:
                pass

def press_volume_down():
    if IS_WINDOWS:
        ctypes.windll.user32.keybd_event(VK_VOLUME_DOWN, 0, KEYEVENTF_EXTENDEDKEY, 0)
        time.sleep(0.01)
        ctypes.windll.user32.keybd_event(VK_VOLUME_DOWN, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)
    else:
        if IS_MAC:
            subprocess.run(["osascript", "-e", "set volume output volume ((output volume of (get volume settings)) - 6) --decrease"])
        else:
            try:
                subprocess.run(["amixer", "-D", "pulse", "sset", "Master", "5%-"])
            except Exception:
                pass

def put_system_to_sleep():
    if IS_WINDOWS:
        # attempt to call SetSuspendState (may need privileges)
        try:
            ctypes.windll.powrprof.SetSuspendState(0, 1, 0)
        except Exception:
            # fallback using rundll32
            os.system("rundll32.exe powrprof.dll,SetSuspendState Sleep")
    elif IS_MAC:
        subprocess.run(["pmset", "sleepnow"])
    elif IS_LINUX:
        # try systemctl
        try:
            subprocess.run(["systemctl", "suspend"])
        except Exception:
            pass

def open_application():
    # Attempt to open APP_COMMAND in a cross-platform manner.
    try:
        if IS_WINDOWS:
            # If APP_COMMAND is a path
            if os.path.exists(APP_COMMAND):
                os.startfile(APP_COMMAND)
            else:
                # try start
                subprocess.Popen(["start", "", APP_COMMAND], shell=True)
        elif IS_MAC:
            # If APP_COMMAND is an 'open -a' command already, run it
            if APP_COMMAND.lower().startswith("open "):
                subprocess.Popen(APP_COMMAND, shell=True)
            else:
                subprocess.Popen(["open", "-a", APP_COMMAND])
        else:
            # Linux
            subprocess.Popen([APP_COMMAND], shell=False)
    except Exception as e:
        print("Failed to open application:", e)

# --- Hand utility helpers using mediapipe landmarks ---
mp_hands = mp.solutions.hands
mp_drawing = mp.solutions.drawing_utils

def distance(p1, p2):
    return math.hypot(p1[0]-p2[0], p1[1]-p2[1])

def finger_is_up(hand_landmarks, finger_tip_idx, finger_mcp_idx):
    # simple test: tip y is lower (on camera coordinates smaller y = higher) than mcp -> finger up
    return hand_landmarks.landmark[finger_tip_idx].y < hand_landmarks.landmark[finger_mcp_idx].y

# landmark indices as per MediaPipe:
# Thumb tip = 4, Thumb MCP = 2 (use 2 for base)
# Index tip = 8, Index MCP = 5
# Middle tip = 12, Middle MCP = 9
# Ring tip = 16, Ring MCP = 13
# Pinky tip = 20, Pinky MCP = 17

# --- Main loop variables ---
prev_x, prev_y = 0, 0
smooth_x, smooth_y = 0, 0
last_action_time = 0
swipe_positions = deque(maxlen=SWIPE_HISTORY)  # store centroids to detect swipes

# helper for debouncing actions
def can_do_action():
    global last_action_time
    return (time.time() - last_action_time) > DEBOUNCE_TIME

def mark_action():
    global last_action_time
    last_action_time = time.time()

# start camera
cap = cv2.VideoCapture(0)
cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAM_W)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAM_H)

screen_w, screen_h = pyautogui.size()

with mp_hands.Hands(
    max_num_hands=1,
    min_detection_confidence=0.6,
    min_tracking_confidence=0.5
) as hands:
    while True:
        success, frame = cap.read()
        if not success:
            print("Ignoring empty camera frame.")
            continue

        frame = cv2.flip(frame, 1)  # mirror
        h, w, _ = frame.shape

        # convert to RGB for MediaPipe
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = hands.process(frame_rgb)

        gesture_text = ""
        action_taken = None

        if results.multi_hand_landmarks:
            hand_landmarks = results.multi_hand_landmarks[0]
            mp_drawing.draw_landmarks(frame, hand_landmarks, mp_hands.HAND_CONNECTIONS)

            # get landmark pixel coords
            lm = hand_landmarks.landmark
            # convenience points
            thumb_tip = (int(lm[4].x * w), int(lm[4].y * h))
            index_tip = (int(lm[8].x * w), int(lm[8].y * h))
            middle_tip = (int(lm[12].x * w), int(lm[12].y * h))
            ring_tip = (int(lm[16].x * w), int(lm[16].y * h))
            pinky_tip = (int(lm[20].x * w), int(lm[20].y * h))

            # centroid (use wrist or average)
            wrist = (int(lm[0].x * w), int(lm[0].y * h))
            centroid_x = int((thumb_tip[0] + index_tip[0] + middle_tip[0] + ring_tip[0] + pinky_tip[0]) / 5)
            centroid_y = int((thumb_tip[1] + index_tip[1] + middle_tip[1] + ring_tip[1] + pinky_tip[1]) / 5)
            swipe_positions.append((centroid_x, centroid_y, time.time()))

            # Finger states
            idx_up = finger_is_up(hand_landmarks, 8, 5)
            mid_up = finger_is_up(hand_landmarks, 12, 9)
            ring_up = finger_is_up(hand_landmarks, 16, 13)
            pinky_up = finger_is_up(hand_landmarks, 20, 17)
            thumb_up_state = False
            # thumb up detection: compare y of thumb tip vs ip/ mcp depending on hand (approx)
            try:
                thumb_up_state = lm[4].y < lm[2].y  # tip higher than base
            except:
                thumb_up_state = False

            # Distances
            thumb_index_dist = distance(thumb_tip, index_tip)
            index_middle_dist = distance(index_tip, middle_tip)

            # ----- MOUSE MOVEMENT (index finger) -----
            # Move cursor when index finger is up and middle is down (typical single-finger mode)
            if idx_up and (not mid_up):
                # map index finger pos from camera to screen
                screen_x = screen_w - (index_tip[0] / w) * screen_w  # flip to match mirror
                screen_y = (index_tip[1] / h) * screen_h

                # smoothing
                smooth_x = prev_x + (screen_x - prev_x) / SMOOTHING
                smooth_y = prev_y + (screen_y - prev_y) / SMOOTHING
                prev_x, prev_y = smooth_x, smooth_y
                try:
                    pyautogui.moveTo(smooth_x, smooth_y, _pause=False)
                except Exception:
                    pass
                gesture_text = "Mouse Move"

            # ----- LEFT CLICK: index+middle fingers close together (pinch) or quick tap gesture -----
            # We'll use distance threshold; when index and middle finger tips are very close and both somewhat folded/up
            if idx_up and mid_up and index_middle_dist < CLICK_DISTANCE_THRESHOLD and can_do_action():
                pyautogui.click()
                gesture_text = "Left Click"
                mark_action()

            # ----- RIGHT CLICK: index+middle both up and distance greater than threshold + quick tap
            if idx_up and mid_up and index_middle_dist > (CLICK_DISTANCE_THRESHOLD*2) and can_do_action():
                # We'll interpret as right click when both fingers are raised and separated and user holds momentarily
                pyautogui.click(button='right')
                gesture_text = "Right Click"
                mark_action()

            # ----- PINCH SCROLL: pinch thumb and index and move index up/down to scroll -----
            # We consider pinch active when thumb and index are very close.
            if thumb_index_dist < PINCH_SCROLL_MIN_DIST:
                # pinch center vertical movement relative to frame center
                pinch_center_y = index_tip[1]
                # compute vertical velocity by looking last two centroid frames
                if len(swipe_positions) >= 2:
                    y0 = swipe_positions[-2][1]
                    y1 = swipe_positions[-1][1]
                    dy = y1 - y0
                    # small threshold to prevent jitter
                    if abs(dy) > 2:
                        # positive dy -> moving downwards on camera -> scroll down
                        scroll_amount = int(-dy / 2 * (SCROLL_SENSITIVITY/10))  # invert mapping
                        try:
                            pyautogui.scroll(scroll_amount)
                            gesture_text = f"Scroll ({'down' if scroll_amount<0 else 'up'}) {scroll_amount}"
                        except Exception:
                            pass

            # ----- VOLUME CONTROL: thumb up / thumb down gestures -----
            # Simple heuristic: thumb up if tip much above thumb mcp and other fingers folded
            all_others_folded = (not idx_up) and (not mid_up) and (not ring_up) and (not pinky_up)
            # thumb pointing up (tip much above wrist)
            # We'll compare thumb tip y to index mcp y
            if thumb_up_state and all_others_folded and can_do_action():
                press_volume_up()
                gesture_text = "Volume Up"
                mark_action()
            # thumb down: detect thumb tip below thumb mcp AND other fingers folded
            thumb_down_state = False
            try:
                thumb_down_state = lm[4].y > lm[2].y + 0.06  # tip lower than base (approx.)
            except:
                thumb_down_state = False
            if thumb_down_state and all_others_folded and can_do_action():
                press_volume_down()
                gesture_text = "Volume Down"
                mark_action()

            # ----- FIST -> Sleep (all fingers down) -----
            if (not idx_up) and (not mid_up) and (not ring_up) and (not pinky_up) and (not thumb_up_state) and can_do_action():
                # small additional check: distances between tips small
                avg_tip_dist = (distance(index_tip, middle_tip) + distance(middle_tip, ring_tip) + distance(ring_tip, pinky_tip)) / 3
                if avg_tip_dist < 60:
                    gesture_text = "Fist -> Sleep"
                    put_system_to_sleep()
                    mark_action()

            # ----- OPEN APP: 'call me' gesture detection (thumb and pinky extended with middle folded) -----
            # Common 'call me' (shaka) is thumb and pinky up, others down.
            if thumb_up_state and pinky_up and (not idx_up) and (not mid_up) and (not ring_up) and can_do_action():
                gesture_text = "Open Application"
                open_application()
                mark_action()

            # ----- SWIPES (tabs/windows) detection using centroid movement over SWIPE_HISTORY frames -----
            if len(swipe_positions) == SWIPE_HISTORY:
                x_positions = [p[0] for p in swipe_positions]
                y_positions = [p[1] for p in swipe_positions]
                dt = swipe_positions[-1][2] - swipe_positions[0][2] + 1e-6
                dx = x_positions[-1] - x_positions[0]
                dy = y_positions[-1] - y_positions[0]
                # horizontal swipe
                if abs(dx) > SWIPE_THRESHOLD and abs(dx) > abs(dy):
                    if dx > 0 and can_do_action():  # moved right in camera space (since flipped, right movement means user moved hand right)
                        # Switch to next tab/window
                        pyautogui.hotkey('ctrl', 'tab')
                        gesture_text = "Swipe Right -> Next Tab"
                        mark_action()
                    elif dx < 0 and can_do_action():
                        pyautogui.hotkey('ctrl', 'shift', 'tab')
                        gesture_text = "Swipe Left -> Prev Tab"
                        mark_action()
                    swipe_positions.clear()
                # vertical swipe
                if abs(dy) > SWIPE_THRESHOLD and abs(dy) > abs(dx):
                    if dy < 0 and can_do_action():  # moved up (camera y decreases)
                        # Show all windows
                        if IS_WINDOWS:
                            pyautogui.hotkey('win', 'tab')
                        elif IS_MAC:
                            pyautogui.hotkey('ctrl', 'up')  # Mission Control
                        else:
                            # try wmctrl or fallback to show desktop? We'll use Win+D equivalent where possible
                            try:
                                pyautogui.hotkey('win', 'tab')
                            except:
                                pass
                        gesture_text = "Swipe Up -> Show All Windows"
                        mark_action()
                    elif dy > 0 and can_do_action():  # moved downwards on camera
                        # Minimize / show desktop
                        if IS_WINDOWS:
                            pyautogui.hotkey('win', 'd')
                        elif IS_MAC:
                            pyautogui.hotkey('cmd', 'option', 'm')
                        else:
                            pyautogui.hotkey('ctrl', 'alt', 'd')
                        gesture_text = "Swipe Down -> Minimize / Show Desktop"
                        mark_action()
                    swipe_positions.clear()

        # Draw gesture text on screen
        cv2.putText(frame, f"Gesture: {gesture_text}", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0,255,0), 2)

        cv2.imshow('Hand Gesture Laptop Control', frame)
        key = cv2.waitKey(1) & 0xFF
        if key == 27:  # ESC to quit
            break

cap.release()
cv2.destroyAllWindows()
