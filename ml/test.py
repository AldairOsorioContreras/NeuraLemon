import cv2
import numpy as np

cap = cv2.VideoCapture(1, cv2.CAP_DSHOW)
if not cap.isOpened():
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

print("Presiona 'c' para capturar el color del centro, 'q' para salir")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    h, w = frame.shape[:2]
    cx, cy = w // 2, h // 2

    # Dibujar cruz en el centro
    cv2.line(frame, (cx-20, cy), (cx+20, cy), (0,255,0), 2)
    cv2.line(frame, (cx, cy-20), (cx, cy+20), (0,255,0), 2)

    # Leer color del pixel central
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    pixel_hsv = hsv[cy, cx]
    pixel_bgr = frame[cy, cx]

    cv2.putText(frame, f"HSV: {pixel_hsv}", (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,255,0), 2)
    cv2.putText(frame, f"BGR: {pixel_bgr}", (10, 60),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,255,0), 2)

    cv2.imshow("Test HSV - Apunta al limon", frame)

    key = cv2.waitKey(1) & 0xFF
    if key == ord('c'):
        print(f"Color capturado - HSV: {pixel_hsv}, BGR: {pixel_bgr}")
    elif key == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()