import cv2
from ultralytics import YOLO
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
yolo = YOLO(os.path.join(BASE, 'ml', 'best.pt'))

cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

while True:
    ret, frame = cap.read()
    if not ret:
        break

    resultados = yolo(frame, conf=0.5, verbose=False)
    frame_anotado = resultados[0].plot()

    cv2.imshow("YOLO Test", frame_anotado)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()