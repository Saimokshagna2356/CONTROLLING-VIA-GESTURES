import cv2
import time, math, numpy as np
import HandTrackingModule as htm
import pyautogui, autopy
from ctypes import cast, POINTER
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

#CAMERA SETUP
wCam, hCam = 640, 480
cap = cv2.VideoCapture(0)
if not cap.isOpened():
    cap = cv2.VideoCapture(1)
if not cap.isOpened():
    print("Error: Could not open webcam")
    exit()
cap.set(3, wCam)
cap.set(4, hCam)

#HAND DETECTOR 
detector = htm.handDetector(maxHands=1, detectionCon=0.85, trackCon=0.8)

#AUDIO SETUP 
devices = AudioUtilities.GetSpeakers()
volume = devices.EndpointVolume
minVol, maxVol = volume.GetVolumeRange()[0], volume.GetVolumeRange()[1]

#VARIABLES 
tipIds = [4, 8, 12, 16, 20]
mode = 'None'
active = False
pTime = 0
lastClickTime = 0
clickCooldown = 0.5  # seconds between clicks

pyautogui.FAILSAFE = False

#HELPER FUNCTION 
def putText(img, text, loc=(250, 450), color=(0, 255, 255)):
    cv2.putText(img, str(text), loc, cv2.FONT_HERSHEY_COMPLEX_SMALL, 3, color, 3)

#MAIN LOOP 
while True:
    success, img = cap.read()
    if not success:
        continue  # skip empty frames

    img = detector.findHands(img)
    lmList = detector.findPosition(img, draw=False)
    fingers = []

    if len(lmList) != 0:
        #FINGER STATES 
        #Thumb
        if lmList[tipIds[0]][1] > lmList[tipIds[0]-1][1]:
            fingers.append(1)
        else:
            fingers.append(0)
        #Other fingers
        for id in range(1,5):
            fingers.append(1 if lmList[tipIds[id]][2] < lmList[tipIds[id]-2][2] else 0)

        #MODE SELECTION
        if fingers == [0,0,0,0,0]:
            mode = 'None'
            active = False
        elif fingers == [0,1,0,0,0]:
            mode = 'Scroll'
            active = True
        elif fingers == [1,1,0,0,0]:
            mode = 'Volume'
            active = True
        elif fingers == [1,1,1,1,1]:
            mode = 'Cursor'
            active = True

    #SCROLL 
    if mode == 'Scroll' and len(lmList) != 0:
        putText(img, "Scroll")
        if fingers == [0,1,0,0,0]:
            pyautogui.scroll(300)
        elif fingers == [0,1,1,0,0]:
            pyautogui.scroll(-300)

    #VOLUME 
    if mode == 'Volume' and len(lmList) != 0:
        putText(img, "Volume")
        x1, y1 = lmList[4][1], lmList[4][2]
        x2, y2 = lmList[8][1], lmList[8][2]
        length = math.hypot(x2-x1, y2-y1)
        vol = np.interp(length, [50, 200], [minVol, maxVol])
        volume.SetMasterVolumeLevel(vol, None)

    #CURSOR 
    if mode == 'Cursor' and len(lmList) != 0:
        putText(img, "Cursor")
        x, y = lmList[8][1], lmList[8][2]
        screen_w, screen_h = autopy.screen.size()
        X = int(np.interp(x, [0, wCam], [screen_w, 0]))
        Y = int(np.interp(y, [0, hCam], [0, screen_h]))
        autopy.mouse.move(X, Y)

        #CUSTOM CLICK GESTURES 
        currentTime = time.time()

        # Left Click: Only little finger up (pinky)
        if fingers[4] == 1 and sum(fingers[:4]) <= 1:
            if currentTime - lastClickTime > clickCooldown:
                pyautogui.click(button='left')
                lastClickTime = currentTime
                print("Left Click")

        # Right Click: Ring + little fingers up
        elif fingers[3] == 1 and fingers[4] == 1 and sum(fingers[:3]) <= 1:
            if currentTime - lastClickTime > clickCooldown:
                pyautogui.click(button='right')
                lastClickTime = currentTime
                print("Right Click")

    #FPS 
    cTime = time.time()
    fps = 1 / (cTime - pTime + 1e-6)
    pTime = cTime
    cv2.putText(img, f'FPS:{int(fps)}', (480,50), cv2.FONT_HERSHEY_PLAIN, 1, (255,0,0), 2)

    cv2.imshow("Hand Control", img)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
