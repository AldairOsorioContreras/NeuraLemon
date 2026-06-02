# ml/test_calibracion.py
import cv2

cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
print("Pon el limón bajo la cámara y presiona 'c' para capturar, 'q' para salir")

while True:
    ret, frame = cap.read()
    if not ret:
        break
    cv2.imshow("Calibracion", frame)
    key = cv2.waitKey(1) & 0xFF
    if key == ord('c'):
        cv2.imwrite("calibracion.jpg", frame)
        print("Foto guardada como calibracion.jpg")
    elif key == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()