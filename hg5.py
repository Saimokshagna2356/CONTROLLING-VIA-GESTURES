import cv2
import mediapipe as mp
import pyautogui
import math
import os
import time
from collections import deque

# ---------------- CONFIG ----------------
APP_COMMAND = r"C:\Users\Manoj\AppData\Roaming\Microsoft\Windows\Start Menu\Programs\Visual Studio Code\Visual Studio Code.lnk"
MOUSE_SMOOTHING = 5
SCROLL_SENSITIVITY = 700
DEBOUNCE_TIME = 0.4
SWIPE_HISTORY = 5
SWIPE_THRESHOLD = 0.12
PINCH_THRESHOLD = 0.05
# ---------------------------------------

mp_drawing = mp.solutions.drawing_utils
mp_hands = mp.solutions.hands
hands_detector = mp_hands.Hands(max_num_hands=2, min_detection_confidence=0.7)

cap = cv2.VideoCapture(0)
screen_w, screen_h = pyautogui.size()
prev_x, prev_y = 0, 0
last_action_time = {}
swipe_queue = deque(maxlen=SWIPE_HISTORY)
scroll_active = False
prev_scroll_y = 0

def can_do_action(action_name):
    if action_name not in last_action_time:
        return True
    return time.time() - last_action_time[action_name] > DEBOUNCE_TIME

def mark_action(action_name):
    last_action_time[action_name] = time.time()

def distance(p1, p2):
    return math.hypot(p2.x - p1.x, p2.y - p1.y)

def finger_state(landmarks):
    tips = [4,8,12,16,20]
    pip = [2,5,9,13,17]
    state = []
    for t,m in zip(tips,pip):
        state.append(landmarks[t].y < landmarks[m].y - 0.02)
    return state

def open_vscode():
    try:
        os.startfile(APP_COMMAND)
    except Exception as e:
        print("Error opening VS Code:", e)

# ---------------- MAIN LOOP ----------------
with hands_detector as hands:
    while True:
        ret, frame = cap.read()
        if not ret:
            continue

        frame = cv2.flip(frame,1)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = hands.process(rgb)
        gesture_text = ""

        hands_detected = results.multi_hand_landmarks
        handedness = results.multi_handedness
        action_done = False  # Ensure one action per frame

        if hands_detected:
            hand_states = []
            for hand_landmarks, hand_label in zip(hands_detected, handedness):
                lm = hand_landmarks.landmark
                state = finger_state(lm)
                hand_states.append((hand_label.classification[0].label, lm, state))

            # 1. Volume up/down
            if len(hand_states)==2 and not action_done:
                left_state = hand_states[0][2]
                right_state = hand_states[1][2]
                if left_state[0] and right_state[0] and can_do_action("volume_up"):
                    pyautogui.press("volumeup")
                    gesture_text="Volume Up"
                    mark_action("volume_up")
                    action_done=True
                elif not left_state[0] and not right_state[0] and can_do_action("volume_down"):
                    pyautogui.press("volumedown")
                    gesture_text="Volume Down"
                    mark_action("volume_down")
                    action_done=True

            # 2. Tab/window swipe
            if len(hand_states)==2 and not action_done:
                both_index_up = hand_states[0][2][1] and hand_states[1][2][1]
                if both_index_up:
                    lm = hand_states[1][1]
                    centroid_x = sum([lm[i].x for i in [8,12,16]])/3
                    centroid_y = sum([lm[i].y for i in [8,12,16]])/3
                    swipe_queue.append((centroid_x, centroid_y))
                    if len(swipe_queue)==SWIPE_HISTORY:
                        dx = swipe_queue[-1][0]-swipe_queue[0][0]
                        dy = swipe_queue[-1][1]-swipe_queue[0][1]
                        if abs(dx)>SWIPE_THRESHOLD and abs(dx)>abs(dy) and can_do_action("tab_swipe"):
                            if dx>0:
                                pyautogui.hotkey('ctrl','tab')
                                gesture_text="Next Tab"
                            else:
                                pyautogui.hotkey('ctrl','shift','tab')
                                gesture_text="Prev Tab"
                            mark_action("tab_swipe")
                            swipe_queue.clear()
                            action_done=True
                        elif abs(dy)>SWIPE_THRESHOLD and abs(dy)>abs(dx) and can_do_action("window_swipe"):
                            if dy<0:
                                pyautogui.hotkey('win','tab')
                                gesture_text="Show Windows"
                            else:
                                pyautogui.hotkey('win','d')
                                gesture_text="Minimize Windows"
                            mark_action("window_swipe")
                            swipe_queue.clear()
                            action_done=True
                else:
                    swipe_queue.clear()

            # 3. Right hand gestures: mouse, click, scroll
            for label,lm,state in hand_states:
                if label=="Right" and not action_done:
                    # Scroll: pinch thumb+index
                    pinch_dist=distance(lm[4],lm[8])
                    if pinch_dist<PINCH_THRESHOLD:
                        if not scroll_active:
                            prev_scroll_y=lm[8].y
                            scroll_active=True
                        diff=prev_scroll_y-lm[8].y
                        if abs(diff)>0.005:
                            pyautogui.scroll(int(diff*SCROLL_SENSITIVITY))
                            prev_scroll_y=lm[8].y
                            gesture_text="Scrolling"
                            action_done=True
                    else:
                        scroll_active=False

                    # Left click: index up only
                    if state[1] and sum(state[2:])==0 and can_do_action("left_click"):
                        pyautogui.click()
                        gesture_text="Left Click"
                        mark_action("left_click")
                        action_done=True

                    # Right click: index+middle up
                    elif state[1] and state[2] and sum(state[3:])==0 and can_do_action("right_click"):
                        pyautogui.rightClick()
                        gesture_text="Right Click"
                        mark_action("right_click")
                        action_done=True

                    # Open VS Code: index+middle+ring up
                    elif state[1] and state[2] and state[3] and not state[0] and not state[4] and can_do_action("vscode"):
                        open_vscode()
                        gesture_text="Open VS Code"
                        mark_action("vscode")
                        action_done=True

                    # Mouse move: mostly closed hand
                    if not action_done and sum(state[1:])<=2:
                        idx=lm[8]
                        mouse_x=screen_w-(idx.x*screen_w)  # horizontal inverted
                        mouse_y=idx.y*screen_h
                        prev_x+=(mouse_x-prev_x)/MOUSE_SMOOTHING
                        prev_y+=(mouse_y-prev_y)/MOUSE_SMOOTHING
                        pyautogui.moveTo(prev_x,prev_y,_pause=False)
                        gesture_text="Mouse Move"
                        action_done=True

        cv2.putText(frame,f"Gesture: {gesture_text}",(10,40),cv2.FONT_HERSHEY_SIMPLEX,1,(0,255,0),2)
        cv2.imshow("Hand Gesture Laptop Control",frame)
        if cv2.waitKey(1)&0xFF==27:
            break

cap.release()
cv2.destroyAllWindows()
