*"""*\
*gesture_detector.py — compativel com mediapipe 0.10+*\
*"""*\
\
import cv2\
import socketio\
import time\
import math\
import urllib.request\
import os\
import mediapipe as mp\
from mediapipe.tasks import python as mp_python\
from mediapipe.tasks.python.vision import HandLandmarker, HandLandmarkerOptions, RunningMode\
\
\# ── Configuracao ──────────────────────────────\
SERVER_URL    = "[http://localhost:3000](http://localhost:3000)"\
CAM_INDEX     = 0\
MIN_CONF      = 0.65\
COOLDOWN      = 0.6\
DRAW_PINCH    = 0.07\
MODEL_PATH    = "hand_landmarker.task"\
MODEL_URL     = "[https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task](https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task)"\
\
if not os.path.exists(MODEL_PATH):\
&#x20;   print("[Modelo] Baixando hand_landmarker.task (\~8MB)...")\
&#x20;   urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)\
&#x20;   print("[Modelo] Download concluido!")\
\
\# ── Socket.io ─────────────────────────────────\
sio = socketio.Client(reconnection=True, reconnection_attempts=0)\
\
@sio.event\
def connect():\
&#x20;   print("[Socket] Conectado ao servidor Node.js")\
\
@sio.event\
def disconnect():\
&#x20;   print("[Socket] Desconectado")\
\
def emit(event, data):\
&#x20;   try:\
&#x20;       if sio.connected:\
&#x20;           sio.emit(event, data)\
&#x20;   except Exception as e:\
&#x20;       print(f"[Erro emit] {e}")\
\
\# ── Geometria ─────────────────────────────────\
def dist(a, b):\
&#x20;   return math.hypot(a.x - b.x, a.y - b.y)\
\
def fingers_up(lm):\
&#x20;   tips   = [4, 8, 12, 16, 20]\
&#x20;   joints = [3, 6, 10, 14, 18]\
&#x20;   up = [lm[tips[0]].x < lm[joints[0]].x]\
&#x20;   for i in range(1, 5):\
&#x20;       up.append(lm[tips[i]].y < lm[joints[i]].y)\
&#x20;   return up\
\
def classify(lm):\
&#x20;   \#if dist(lm[4], lm[8]) < DRAW_PINCH:\
&#x20;      \#return 'pinch'\
&#x20;   if dist(lm[4], lm[8]) < DRAW_PINCH:\
&#x20;       return 'pinch'\
&#x20;   up = fingers_up(lm)\
&#x20;   n  = sum(up)\
&#x20;   if n == 5: return 'open'\
&#x20;   if n == 0: return 'point'\
\
&#x20;   if up[1] and not any(up[2:]): return 'fist'\
&#x20;   if up[1] and up[2] and not up[3] and not up[4]: return 'peace'\
&#x20;   return None\
\
\# ── Estado ────────────────────────────────────\
last_gesture  = None\
last_nav_time = 0.0\
draw_active   = False\
laser_active  = False\
buf           = []\
BUF_SIZE      = 4\
\
def process(gesture, lm):\
&#x20;   global last_gesture, last_nav_time, draw_active, laser_active\
\
&#x20;   tip = lm[8]\
&#x20;   nx  = round(1 - tip.x, 4)\
&#x20;   ny  = round(tip.y, 4)\
\
&#x20;   if gesture == 'point':\
&#x20;       emit('cursor', {'x': nx, 'y': ny})\
&#x20;       if not laser_active:\
&#x20;           laser_active = True\
&#x20;           emit('gesture', {'type': 'laser_on', 'confidence': 0.9})\
&#x20;       if draw_active:\
&#x20;           draw_active = False\
&#x20;           emit('gesture', {'type': 'draw_off', 'confidence': 0.9})\
&#x20;       return\
\
&#x20;   if laser_active:\
&#x20;       laser_active = False\
&#x20;       emit('gesture', {'type': 'laser_off', 'confidence': 0.9})\
\
&#x20;   if gesture == 'pinch':\
&#x20;       if not draw_active:\
&#x20;           draw_active = True\
&#x20;           emit('gesture', {'type': 'draw_on', 'confidence': 0.85})\
&#x20;       emit('draw_point', {'x': nx, 'y': ny, 'active': True})\
&#x20;       return\
\
&#x20;   if draw_active:\
&#x20;       draw_active = False\
&#x20;       emit('draw_point', {'x': 0, 'y': 0, 'active': False})\
&#x20;       emit('gesture', {'type': 'draw_off', 'confidence': 0.85})\
\
&#x20;   now = time.time()\
&#x20;   if now - last_nav_time < COOLDOWN:\
&#x20;       return\
\
&#x20;   if gesture == 'open'  and last_gesture != 'open':\
&#x20;       emit('gesture', {'type': 'next',  'confidence': 0.95})\
&#x20;       last_nav_time = now\
&#x20;   elif gesture == 'fist' and last_gesture != 'fist':\
&#x20;       emit('gesture', {'type': 'prev',  'confidence': 0.95})\
&#x20;       last_nav_time = now\
&#x20;   elif gesture == 'peace' and last_gesture != 'peace':\
&#x20;       emit('gesture', {'type': 'clear', 'confidence': 0.88})\
&#x20;       last_nav_time = now\
\
&#x20;   last_gesture = gesture\
\
\# ── Desenhar landmarks manualmente ────────────\
CONNECTIONS = [\
&#x20;   (0,1),(1,2),(2,3),(3,4),\
&#x20;   (0,5),(5,6),(6,7),(7,8),\
&#x20;   (5,9),(9,10),(10,11),(11,12),\
&#x20;   (9,13),(13,14),(14,15),(15,16),\
&#x20;   (13,17),(17,18),(18,19),(19,20),(0,17)\
]\
\
def draw_hand(frame, lm):\
&#x20;   h, w = frame.shape[:2]\
&#x20;   pts = [(int(p.x \* w), int(p.y \* h)) for p in lm]\
&#x20;   for a, b in CONNECTIONS:\
&#x20;       cv2.line(frame, pts[a], pts[b], (147, 197, 253), 1)\
&#x20;   for x, y in pts:\
&#x20;       cv2.circle(frame, (x, y), 4, (37, 99, 235), -1)\
\
\# ── Main ──────────────────────────────────────\
def main():\
&#x20;   global buf\
\
&#x20;   try:\
&#x20;       sio.connect(SERVER_URL, transports=['websocket'])\
&#x20;   except Exception as e:\
&#x20;       print(f"[Erro] Nao conectou: {e}")\
&#x20;       print(f"       O Node.js esta rodando em {SERVER_URL}?")\
&#x20;       return\
\
&#x20;   options = HandLandmarkerOptions(\
&#x20;       base_options=mp_python.BaseOptions(model_asset_path=MODEL_PATH),\
&#x20;       running_mode=RunningMode.IMAGE,\
&#x20;       num_hands=1,\
&#x20;       min_hand_detection_confidence=MIN_CONF,\
&#x20;       min_hand_presence_confidence=MIN_CONF,\
&#x20;       min_tracking_confidence=MIN_CONF,\
&#x20;   )\
&#x20;   detector = HandLandmarker.create_from_options(options)\
\
&#x20;   cap = cv2.VideoCapture(CAM_INDEX)\
&#x20;   if not cap.isOpened():\
&#x20;       print(f"[Erro] Webcam {CAM_INDEX} nao encontrada.")\
&#x20;       sio.disconnect()\
&#x20;       return\
\
&#x20;   print("\n[OK] Webcam aberta! Pressione Q para sair.")\
&#x20;   print("Gestos: mao aberta=proximo | punho=anterior | indicador=laser | pinca=desenho | 2 dedos=apagar\n")\
\
&#x20;   while True:\
&#x20;       ok, frame = cap.read()\
&#x20;       if not ok:\
&#x20;           break\
\
&#x20;       frame  = cv2.flip(frame, 1)\
&#x20;       rgb    = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)\
&#x20;       mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)\
&#x20;       result = detector.detect(mp_img)\
\
&#x20;       if result.hand_landmarks:\
&#x20;           lm      = result.hand_landmarks[0]\
&#x20;           gesture = classify(lm)\
\
&#x20;           buf.append(gesture)\
&#x20;           if len(buf) > BUF_SIZE:\
&#x20;               buf.pop(0)\
\
&#x20;           if buf.count(gesture) >= BUF_SIZE - 1:\
&#x20;               process(gesture, lm)\
\
&#x20;           draw_hand(frame, lm)\
&#x20;           cv2.putText(frame, gesture or "?", (10, 40),\
&#x20;                       cv2.FONT_HERSHEY_SIMPLEX, 1.0, (37, 99, 235), 2)\
&#x20;       else:\
&#x20;           buf.clear()\
\
&#x20;       cv2.imshow("GestureSlide - Q para sair", frame)\
&#x20;       if cv2.waitKey(1) & 0xFF == ord('q'):\
&#x20;           break\
\
&#x20;   cap.release()\
&#x20;   cv2.destroyAllWindows()\
&#x20;   detector.close()\
&#x20;   sio.disconnect()\
&#x20;   print("\n[Fim] Encerrado.")\
\
if \_\_name\_\_ == '\_\_main\_\_':\
&#x20;   main()