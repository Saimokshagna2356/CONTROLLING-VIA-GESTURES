import cv2
import mediapipe as mp
import pyautogui
import math
import os
import time
from collections import deque

# ------------------ CONFIGURATION ------------------
APP_COMMAND = r"C:\Users\Manoj\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Visual Studio Code\Visual Studio Code.lnk"
MOUSE_SMOOTHING = 5      # smaller = faster mouse
CLICK_DISTANCE = 0.05     # normalized distance for click/pinch
SCROLL_SENSITIVITY = 500  # faster scroll
DEBOUNCE_TIME = 0.4       # seconds
SWIPE_HISTORY = 5
SWIPE_THRESHOLD = 0.12    # normalized distance
# ---------------------------------------------------

mp_drawing = mp.solutions.drawing_utils
mp_hands = mp.solutions.hands
hands_detector = mp_hands.Hands(max_num_hands=1, min_detection_confidence=0.7)

cap = cv2.VideoCapture(0)
screen_w, screen_h = pyautogui.size()
prev_x, prev_y = 0, 0
last_action_time = 0
swipe_queue = deque(maxlen=SWIPE_HISTORY)
scroll_active = False
prev_scroll_y = 0

def can_do_action():
    global last_action_time
    return time.time() - last_action_time > DEBOUNCE_TIME

def mark_action():
    global last_action_time
    last_action_time = time.time()

def distance(p1, p2):
    return math.hypot(p2.x - p1.x, p2.y - p1.y)

def fingers_up(landmarks):
    """Return list of fingers up: [thumb, index, middle, ring, pinky]"""
    tips = [4, 8, 12, 16, 20]
    mcp = [2, 5, 9, 13, 17]
    return [landmarks[t].y < landmarks[m].y for t, m in zip(tips, mcp)]

def open_vscode():
    try:
        os.startfile(APP_COMMAND)
    except Exception as e:
        print("Error opening VS Code:", e)

# ------------------ MAIN LOOP ------------------
with hands_detector as hands:
    while True:
        ret, frame = cap.read()
        if not ret:
            continue

        frame = cv2.flip(frame, 1)
        h, w, _ = frame.shape
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = hands.process(rgb)
        gesture_text = ""

        if results.multi_hand_landmarks:
            hand_landmarks = results.multi_hand_landmarks[0]
            mp_drawing.draw_landmarks(frame, hand_landmarks, mp_hands.HAND_CONNECTIONS)
            lm = hand_landmarks.landmark
            finger_state = fingers_up(lm)  # [thumb, index, middle, ring, pinky]

            # Calculate index finger position for mouse
            index_finger = lm[8]
            mouse_x = screen_w - (index_finger.x * screen_w)  # inverted horizontally
            mouse_y = index_finger.y * screen_h
            prev_x += (mouse_x - prev_x) / MOUSE_SMOOTHING
            prev_y += (mouse_y - prev_y) / MOUSE_SMOOTHING
            pyautogui.moveTo(prev_x, prev_y, _pause=False)

            action_done = False

            # ------------------ Pinch Scroll ------------------
            pinch_dist = distance(lm[4], lm[8])
            if pinch_dist < CLICK_DISTANCE:
                if not scroll_active:
                    prev_scroll_y = index_finger.y
                    scroll_active = True
                diff = prev_scroll_y - index_finger.y
                if abs(diff) > 0.005:
                    pyautogui.scroll(int(diff * SCROLL_SENSITIVITY))
                    prev_scroll_y = index_finger.y
                    gesture_text = "Scrolling"
                    action_done = True
            else:
                scroll_active = False

            # ------------------ Other gestures (if not scrolling) ------------------
            if not action_done:
                # Left Click: Index + Middle up, others down
                if finger_state == [False, True, True, False, False] and can_do_action():
                    pyautogui.click()
                    gesture_text = "Left Click"
                    mark_action()
                    action_done = True

                # Right Click: Index + Middle + Ring up, others down
                elif finger_state == [False, True, True, True, False] and can_do_action():
                    pyautogui.rightClick()
                    gesture_text = "Right Click"
                    mark_action()
                    action_done = True

                # Volume Up: Thumb up only
                elif finger_state == [True, False, False, False, False] and can_do_action():
                    pyautogui.press("volumeup")
                    gesture_text = "Volume Up"
                    mark_action()
                    action_done = True

                # Volume Down: All fingers down, thumb down
                elif finger_state == [False, False, False, False, False] and can_do_action():
                    pyautogui.press("volumedown")
                    gesture_text = "Volume Down"
                    mark_action()
                    action_done = True

                # Open VS Code: Three fingers up (index+middle+ring)
                elif finger_state == [False, True, True, True, False] and can_do_action():
                    open_vscode()
                    gesture_text = "Opening VS Code"
                    mark_action()
                    action_done = True

                # Pinky-based swipe for tabs/windows
                pinky_up = finger_state[4]  # pinky
                if pinky_up:
                    centroid_x = sum([lm[i].x for i in [8, 12, 16]]) / 3
                    centroid_y = sum([lm[i].y for i in [8, 12, 16]]) / 3
                    swipe_queue.append((centroid_x, centroid_y))
                    if len(swipe_queue) == SWIPE_HISTORY:
                        dx = swipe_queue[-1][0] - swipe_queue[0][0]
                        dy = swipe_queue[-1][1] - swipe_queue[0][1]
                        if abs(dx) > SWIPE_THRESHOLD and abs(dx) > abs(dy) and can_do_action():
                            if dx > 0:
                                pyautogui.hotkey('ctrl', 'tab')
                                gesture_text = "Next Tab"
                            else:
                                pyautogui.hotkey('ctrl', 'shift', 'tab')
                                gesture_text = "Prev Tab"
                            mark_action()
                            swipe_queue.clear()
                            action_done = True
                        elif abs(dy) > SWIPE_THRESHOLD and abs(dy) > abs(dx) and can_do_action():
                            if dy < 0:
                                pyautogui.hotkey('win', 'tab')
                                gesture_text = "Show Windows"
                            else:
                                pyautogui.hotkey('win', 'd')
                                gesture_text = "Minimize Windows"
                            mark_action()
                            swipe_queue.clear()
                            action_done = True
                else:
                    swipe_queue.clear()

        cv2.putText(frame, f"Gesture: {gesture_text}", (10, 40), cv2.FONT_HERSHEY_SIMPLEX, 1, (0,255,0), 2)
        cv2.imshow("Hand Gesture Laptop Control", frame)
        if cv2.waitKey(1) & 0xFF == 27:  # ESC to quit
            break

cap.release()
cv2.destroyAllWindows()
