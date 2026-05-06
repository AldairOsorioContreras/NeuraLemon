import torch
import torchvision.transforms as transforms
from torchvision import models
from PIL import Image
import cv2
import numpy as np
import requests
import json
import time
import sys
import os

# ── Configuración ──────────────────────────────────────────────
MODELO_PATH = os.path.join(os.path.dirname(__file__), "modelo_neuralemon_mejor.pth")
API_URL     = "http://127.0.0.1:8000/api/clasificar/"
CLASES      = ["extra", "primera_a", "primera_b", "rechazo"]
ETIQUETAS   = ["Extra", "Primera A", "Primera B", "Rechazo"]
COLORES     = {
    "extra":     (0, 180, 0),
    "primera_a": (0, 120, 255),
    "primera_b": (0, 200, 255),
    "rechazo":   (0, 0, 220),
}
CONFIANZA_MINIMA = 0.70   # Solo clasifica si supera este umbral
CAMARA_INDEX     = 1      # 0 = webcam principal
LOTE_ID          = None   # Se pide al iniciar

# ── Cargar modelo ──────────────────────────────────────────────
def cargar_modelo():
    print("Cargando modelo ResNet18...")
    model = models.resnet18(weights=None)
    model.fc = torch.nn.Linear(model.fc.in_features, len(CLASES))
    model.load_state_dict(torch.load(MODELO_PATH, map_location="cpu"))
    model.eval()
    print("✓ Modelo cargado correctamente")
    return model

# ── Preprocesamiento ───────────────────────────────────────────
transform = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize(
        mean=[0.485, 0.456, 0.406],
        std=[0.229, 0.224, 0.225]
    )
])

# ── Clasificar un frame ────────────────────────────────────────
def clasificar_frame(model, frame):
    img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    img_pil = Image.fromarray(img)
    tensor = transform(img_pil).unsqueeze(0)

    with torch.no_grad():
        output = model(tensor)
        probs  = torch.softmax(output, dim=1)[0]
        conf, idx = torch.max(probs, 0)

    return CLASES[idx.item()], float(conf.item()), probs.tolist()

# ── Detectar limón (por color verde) ──────────────────────────
def detectar_limon(frame):
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    lower = np.array([25, 40, 40])
    upper = np.array([95, 255, 255])
    mask  = cv2.inRange(hsv, lower, upper)
    kernel = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    if not contours:
        return None, None, None

    c = max(contours, key=cv2.contourArea)
    area = cv2.contourArea(c)
    if area < 3000:
        return None, None, None

    (x, y), radio = cv2.minEnclosingCircle(c)
    return int(x), int(y), int(radio)

# ── Enviar resultado a la API del dashboard ────────────────────
def enviar_a_dashboard(lote_id, categoria, confianza, diametro_mm=None):
    try:
        payload = {
            "lote_id":    lote_id,
            "categoria":  categoria,
            "confianza":  round(confianza * 100, 2),
            "diametro_mm": diametro_mm,
        }
        # Necesitamos cookie de sesión — por ahora guardamos sin auth
        r = requests.post(API_URL, json=payload, timeout=3)
        if r.status_code == 200:
            data = r.json()
            print(f"✓ Guardado: {data.get('categoria')} | Lote valor: ${data.get('valor_estimado')}")
        else:
            print(f"⚠ API respondió {r.status_code}: {r.text[:100]}")
    except Exception as e:
        print(f"⚠ No se pudo conectar al dashboard: {e}")

# ── Loop principal ─────────────────────────────────────────────
def main():
    global LOTE_ID

    # Pedir lote al iniciar
    print("=" * 50)
    print("  NeuraLemon — Sistema de Clasificación en Vivo")
    print("=" * 50)
    LOTE_ID = input("Ingresa el ID del lote activo (ej: 1): ").strip()
    if not LOTE_ID.isdigit():
        print("ID de lote inválido.")
        sys.exit(1)
    LOTE_ID = int(LOTE_ID)

    model = cargar_modelo()
    cap   = cv2.VideoCapture(CAMARA_INDEX)

    if not cap.isOpened():
        print("ERROR: No se pudo abrir la cámara.")
        sys.exit(1)

    print("\n✓ Cámara abierta. Presiona Q para salir.\n")

    ultimo_resultado = None
    frames_sin_limon = 0
    limon_detectado  = False
    cooldown         = 0  # frames de espera tras clasificar

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        display = frame.copy()
        h, w = frame.shape[:2]

        if cooldown > 0:
            cooldown -= 1
            # Mostrar último resultado en pantalla
            if ultimo_resultado:
                cat, conf, etq = ultimo_resultado
                color = COLORES.get(cat, (255, 255, 255))
                cv2.putText(display, f"{etq}", (20, 50),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.5, color, 3)
                cv2.putText(display, f"Confianza: {conf*100:.1f}%", (20, 95),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        else:
            x, y, radio = detectar_limon(frame)

            if x is not None:
                frames_sin_limon = 0
                cv2.circle(display, (x, y), radio, (0, 255, 0), 2)
                cv2.putText(display, "Limón detectado", (x - 60, y - radio - 10),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

                if not limon_detectado:
                    limon_detectado = True
                    # Recortar ROI y clasificar
                    x1 = max(0, x - radio)
                    y1 = max(0, y - radio)
                    x2 = min(w, x + radio)
                    y2 = min(h, y + radio)
                    roi = frame[y1:y2, x1:x2]

                    if roi.size > 0:
                        cat, conf, probs = clasificar_frame(model, roi)

                        if conf >= CONFIANZA_MINIMA:
                            etq = ETIQUETAS[CLASES.index(cat)]
                            print(f"→ {etq} ({conf*100:.1f}%)")
                            ultimo_resultado = (cat, conf, etq)
                            enviar_a_dashboard(LOTE_ID, cat, conf)
                            cooldown = 45  # ~1.5s a 30fps
                        else:
                            print(f"⚠ Confianza baja: {conf*100:.1f}% — no clasificado")
            else:
                frames_sin_limon += 1
                if frames_sin_limon > 20:
                    limon_detectado = False

        # Info en pantalla
        cv2.putText(display, f"Lote: NL-{LOTE_ID:04d}", (w - 200, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        cv2.putText(display, "Q = salir", (w - 120, h - 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)

        cv2.imshow("NeuraLemon — Clasificacion en Vivo", display)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()
    print("\nSesión terminada.")


if __name__ == "__main__":
    main()