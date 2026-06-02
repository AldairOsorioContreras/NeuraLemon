from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from .models import Proveedor, Lote, Limon, Padecimiento, PrecioCategoria, ActivityLog
from .forms import ProveedorForm, LoteForm
from django.http import StreamingHttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
import datetime
import threading
import json
import os
import time
import cv2
import numpy as np
import serial
import serial.tools.list_ports

# ── Cámara compartida global ───────────────────────────────────
_camara = None
_camara_lock = threading.Lock()
_ultimo_frame = None
_bbox_actual = None    # coordenadas bounding box YOLO (x1,y1,x2,y2,conf)
_proceso_ia = None
_ultimo_resultado = {}

# ── Serial ESP32 ───────────────────────────────────────────────
_serial_esp32 = None
_serial_lock = threading.Lock()

def _conectar_esp32():
    global _serial_esp32
    try:
        puertos = list(serial.tools.list_ports.comports())
        for p in puertos:
            desc = p.description.upper()
            if 'CP210' in desc or 'CH340' in desc or 'CH341' in desc or 'USB' in desc or 'UART' in desc:
                with _serial_lock:
                    _serial_esp32 = serial.Serial(p.device, 115200, timeout=1)
                time.sleep(2)
                print(f"✓ ESP32 conectado en {p.device}")
                return True
        print("⚠ ESP32 no encontrado — banda en modo manual")
        return False
    except Exception as e:
        print(f"⚠ Error conectando ESP32: {e}")
        return False

def _enviar_esp32(mensaje):
    global _serial_esp32
    with _serial_lock:
        try:
            if _serial_esp32 and _serial_esp32.is_open:
                _serial_esp32.write((mensaje + '\n').encode())
                print(f"→ ESP32: {mensaje}")
                return True
            else:
                print("⚠ ESP32 desconectado, reconectando...")
                _serial_esp32 = None
                threading.Thread(target=_conectar_esp32, daemon=True).start()
        except Exception as e:
            print(f"⚠ Error serial ESP32: {e}")
            _serial_esp32 = None
            threading.Thread(target=_conectar_esp32, daemon=True).start()
    return False

threading.Thread(target=_conectar_esp32, daemon=True).start()


# ── Cámara UGREEN ──────────────────────────────────────────────

def _iniciar_camara():
    global _camara
    with _camara_lock:
        if _camara is None or not _camara.isOpened():
            _camara = cv2.VideoCapture(0, cv2.CAP_DSHOW)
            if not _camara.isOpened():
                _camara = cv2.VideoCapture(1, cv2.CAP_DSHOW)

def _leer_frames():
    global _ultimo_frame, _camara
    with _camara_lock:
        if _camara is not None:
            _camara.release()
            _camara = None
    _iniciar_camara()
    while True:
        if _camara and _camara.isOpened():
            ret, frame = _camara.read()
            if ret:
                _ultimo_frame = frame
        time.sleep(0.033)

_hilo_camara = threading.Thread(target=_leer_frames, daemon=True)
_hilo_camara.start()

# ── Cámara IP lateral ──────────────────────────────────────────
_frame_lateral = None
_camara_ip_lock = threading.Lock()


def _leer_frames_ip():
    global _frame_lateral
    rtsp_url = "rtsp://admin:Arturitotsuru.,@192.168.1.20:554/stream2?udp"

    while True:
        cap = cv2.VideoCapture(rtsp_url, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        if not cap.isOpened():
            time.sleep(3)
            continue

        while True:
            for _ in range(2):
                cap.grab()
            ret, frame = cap.retrieve()
            if not ret:
                break
            with _camara_ip_lock:
                _frame_lateral = frame

        cap.release()
        time.sleep(2)


_hilo_camara_ip = threading.Thread(target=_leer_frames_ip, daemon=True)
_hilo_camara_ip.start()

# ── Vistas principales ─────────────────────────────────────────

@login_required
def dashboard_view(request):
    year = datetime.datetime.now().year
    total_lotes = Lote.objects.count()
    total_limones = Limon.objects.count()
    extra = Limon.objects.filter(categoria=Limon.CATEGORIA_EXTRA).count()
    rechazo = Limon.objects.filter(categoria=Limon.CATEGORIA_RECHAZO).count()
    distribucion = [
        Limon.objects.filter(categoria='extra').count(),
        Limon.objects.filter(categoria='primera_a').count(),
        Limon.objects.filter(categoria='primera_b').count(),
        Limon.objects.filter(categoria='rechazo').count(),
    ]
    lotes_por_mes = [0] * 12
    for lote in Lote.objects.filter(created_at__year=year):
        lotes_por_mes[lote.created_at.month - 1] += 1
    limones_por_mes = [0] * 12
    for limon in Limon.objects.filter(created_at__year=year):
        limones_por_mes[limon.created_at.month - 1] += 1
    enfermedades_labels = []
    enfermedades_data = []
    for pad in Padecimiento.objects.all():
        count = Limon.objects.filter(padecimiento=pad).count()
        if count > 0:
            enfermedades_labels.append(pad.nombre)
            enfermedades_data.append(count)
    context = {
        'active': 'dashboard',
        'page_title': 'Dashboard',
        'total_lotes': total_lotes,
        'total_limones': total_limones,
        'extra': extra,
        'rechazo': rechazo,
        'distribucion': distribucion,
        'lotes_por_mes': lotes_por_mes,
        'limones_por_mes': limones_por_mes,
        'enfermedades_labels': enfermedades_labels,
        'enfermedades_data': enfermedades_data,
    }
    return render(request, 'dashboard/index.html', context)


@login_required
def monitor_view(request):
    lote_activo = Lote.objects.filter(status=Lote.STATUS_PROCESANDO).first()
    lotes_abiertos = Lote.objects.filter(status=Lote.STATUS_ABIERTO).select_related('proveedor')
    context = {
        'active': 'monitor',
        'page_title': 'Monitor de Banda',
        'lote_activo': lote_activo,
        'lotes_abiertos': lotes_abiertos,
        'clasificaciones': Limon.CATEGORIA_CHOICES,
    }
    return render(request, 'dashboard/index.html', context)


def camera_stream(request):
    def generar_frames():
        global _ultimo_frame, _bbox_actual
        frame_vacio = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.putText(frame_vacio, "Iniciando camara...", (160, 240), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (80, 80, 80), 2)
        while True:
            raw = _ultimo_frame if _ultimo_frame is not None else frame_vacio
            frame = raw.copy()
            frame = cv2.resize(frame, (640, 480))
            # Dibujar bounding box sobre frame fresco
            bbox = _bbox_actual
            if bbox is not None:
                x1, y1, x2, y2, conf = bbox
                fh, fw = frame.shape[:2]
                oh, ow = raw.shape[:2]
                sx, sy = fw/ow, fh/oh
                x1s = int(x1*sx); y1s = int(y1*sy)
                x2s = int(x2*sx); y2s = int(y2*sy)
                cv2.rectangle(frame, (x1s, y1s), (x2s, y2s), (0, 255, 0), 2)
                cv2.putText(frame, f"Limon {conf*100:.0f}%",
                            (x1s, max(y1s-10, 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 0), 2)
            _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
            time.sleep(0.033)
    return StreamingHttpResponse(generar_frames(), content_type='multipart/x-mixed-replace; boundary=frame')


def camera_stream_lateral(request):
    """Stream cámara IP usando frame compartido"""
    def generar_frames():
        frame_error = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.putText(frame_error, "Camara lateral no disponible", (80, 240),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (60, 60, 60), 2)
        while True:
            with _camara_ip_lock:
                frame = _frame_lateral
            f = frame_error if frame is None else frame
            _, buffer = cv2.imencode('.jpg', f, [cv2.IMWRITE_JPEG_QUALITY, 60])
            yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
            time.sleep(0.05)
    return StreamingHttpResponse(generar_frames(), content_type='multipart/x-mixed-replace; boundary=frame')


@login_required
def lotes_view(request):
    if request.method == 'POST':
        form = LoteForm(request.POST)
        if form.is_valid():
            lote = form.save()
            ActivityLog.objects.create(user=request.user, module=ActivityLog.MODULE_LOTE, action='create_lote', description=f'Lote {lote.codigo} creado.', level=ActivityLog.LEVEL_SUCCESS)
            messages.success(request, f'Lote {lote.codigo} creado correctamente.')
            return redirect('dashboard:lotes')
        else:
            messages.error(request, 'Error al crear el lote.')
    else:
        form = LoteForm()
    lotes = Lote.objects.select_related('proveedor').all()
    context = {
        'active': 'lotes', 'page_title': 'Lotes', 'form': form, 'lotes': lotes,
        'total': lotes.count(), 'abiertos': lotes.filter(status=Lote.STATUS_ABIERTO).count(),
        'cerrados': lotes.filter(status=Lote.STATUS_CERRADO).count(),
    }
    return render(request, 'dashboard/index.html', context)


@login_required
def lote_detail_view(request, pk):
    lote = get_object_or_404(Lote, pk=pk)
    context = {'active': 'lotes', 'page_title': f'Lote {lote.codigo}', 'lote': lote, 'limones': lote.limones.all(), 'distribucion': lote.distribucion}
    return render(request, 'dashboard/lote_detail.html', context)


@login_required
def historial_view(request):
    context = {'active': 'historial', 'page_title': 'Historial', 'logs': ActivityLog.objects.select_related('user').all()[:100], 'limones': Limon.objects.select_related('lote__proveedor').all()[:50]}
    return render(request, 'dashboard/index.html', context)


@login_required
def enfermedades_view(request):
    padecimientos = Padecimiento.objects.all()
    limones_enfermos = Limon.objects.filter(padecimiento__isnull=False).select_related('lote__proveedor', 'padecimiento')
    context = {'active': 'enfermedades', 'page_title': 'Enfermedades', 'padecimientos': padecimientos, 'limones_enfermos': limones_enfermos, 'total_enfermos': limones_enfermos.count()}
    return render(request, 'dashboard/index.html', context)


@login_required
def reportes_view(request):
    lotes = Lote.objects.filter(status=Lote.STATUS_CERRADO).select_related('proveedor')
    return render(request, 'dashboard/index.html', {'active': 'reportes', 'page_title': 'Reportes', 'lotes': lotes})


@login_required
def configuracion_view(request):
    return render(request, 'dashboard/index.html', {'active': 'configuracion', 'page_title': 'Configuración', 'precios': PrecioCategoria.objects.all()})


@login_required
def proveedores_view(request):
    if request.method == 'POST':
        form = ProveedorForm(request.POST)
        if form.is_valid():
            proveedor = form.save()
            ActivityLog.objects.create(user=request.user, module=ActivityLog.MODULE_SETTINGS, action='create_proveedor', description=f'Proveedor {proveedor} registrado.', level=ActivityLog.LEVEL_SUCCESS)
            messages.success(request, f'Proveedor {proveedor} registrado correctamente.')
            return redirect('dashboard:proveedores')
        else:
            messages.error(request, 'Error al registrar el proveedor.')
    else:
        form = ProveedorForm()
    context = {'active': 'configuracion', 'page_title': 'Proveedores', 'form': form, 'proveedores': Proveedor.objects.all()}
    return render(request, 'dashboard/proveedores.html', context)


# ── API ────────────────────────────────────────────────────────

@csrf_exempt
def api_clasificar(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requerido'}, status=405)
    try:
        data = json.loads(request.body)
        lote = get_object_or_404(Lote, pk=data.get('lote_id'))
        precio = PrecioCategoria.objects.filter(categoria=data.get('categoria')).first()
        limon = Limon.objects.create(lote=lote, categoria=data.get('categoria'), confianza_ia=data.get('confianza'), diametro_mm=data.get('diametro_mm'), calibre=Limon.calcular_calibre(data.get('diametro_mm')) if data.get('diametro_mm') else None, precio_por_kg=precio.precio_kg if precio else None)
        return JsonResponse({'ok': True, 'limon_id': limon.id, 'categoria': limon.get_categoria_display(), 'valor_estimado': str(lote.valor_estimado)})
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


@login_required
def api_lote_stats(request, pk):
    lote = get_object_or_404(Lote, pk=pk)
    return JsonResponse({'total': lote.total_limones, 'distribucion': lote.distribucion, 'valor_estimado': str(lote.valor_estimado)})


@csrf_exempt
@login_required
def iniciar_clasificacion(request):
    global _proceso_ia
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requerido'}, status=405)
    data = json.loads(request.body)
    lote_id = data.get('lote_id')
    if not lote_id:
        return JsonResponse({'error': 'lote_id requerido'}, status=400)
    lote = get_object_or_404(Lote, pk=lote_id)
    lote.status = Lote.STATUS_PROCESANDO
    lote.save()
    ActivityLog.objects.create(user=request.user, module=ActivityLog.MODULE_BANDA, action='iniciar_banda', description=f'Clasificación iniciada para lote {lote.codigo}', level=ActivityLog.LEVEL_SUCCESS)
    _enviar_esp32("INICIAR")
    if _proceso_ia is None or not _proceso_ia.is_alive():
        _proceso_ia = threading.Thread(target=_hilo_clasificacion, args=(lote_id, request.user.id), daemon=True)
        _proceso_ia.start()
    return JsonResponse({'ok': True, 'lote': lote.codigo})


@csrf_exempt
@login_required
def detener_clasificacion(request):
    global _ultimo_resultado
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requerido'}, status=405)
    data = json.loads(request.body)
    lote_id = data.get('lote_id')
    _ultimo_resultado['activo'] = False
    _enviar_esp32("DETENER")
    if lote_id:
        lote = get_object_or_404(Lote, pk=lote_id)
        lote.status = Lote.STATUS_CERRADO
        lote.cerrado_at = timezone.now()
        lote.save()
        ActivityLog.objects.create(user=request.user, module=ActivityLog.MODULE_BANDA, action='detener_banda', description=f'Clasificación detenida. Lote {lote.codigo} cerrado.', level=ActivityLog.LEVEL_SUCCESS)
    return JsonResponse({'ok': True})


@login_required
def monitor_status(request):
    global _ultimo_resultado
    lote_id = request.GET.get('lote_id')
    stats = {}
    if lote_id:
        try:
            lote = Lote.objects.get(pk=lote_id)
            stats = {'total': lote.total_limones, 'distribucion': lote.distribucion, 'valor_estimado': str(lote.valor_estimado)}
        except Lote.DoesNotExist:
            pass
    return JsonResponse({'activo': _ultimo_resultado.get('activo', False), 'ultimo': _ultimo_resultado.get('ultimo', None), 'stats': stats})


def _hilo_clasificacion(lote_id, user_id):
    """Hilo principal — Pipeline YOLO → ResNet18 con análisis adaptativo multi-ángulo"""
    try:
        import torch
        import torchvision.transforms as transforms
        from torchvision import models
        from PIL import Image
        from ultralytics import YOLO

        global _ultimo_resultado, _ultimo_frame, _serial_esp32, _bbox_actual

        _ultimo_resultado['activo'] = True
        print(f"✓ Hilo de clasificación iniciado para lote {lote_id}")

        BASE        = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        YOLO_PATH   = os.path.join(BASE, 'ml', 'best.pt')
        RESNET_PATH = os.path.join(BASE, 'ml', 'neuralemon_resnet18_rojo_v2.pth')


        CLASES    = ["extra", "primera_a", "primera_b", "rechazo"]
        ETIQUETAS = ["Extra", "Primera A", "Primera B", "Rechazo"]

        # Orden de peor a mejor — se queda con la peor categoría detectada
        PRIORIDAD = ["rechazo", "primera_b", "primera_a", "extra"]

        # Factor de calibración ajustado con limón real
        FACTOR_CALIBRACION = 0.403  # mm/px

        # ── Parámetros análisis adaptativo ────────────────────
        TIEMPO_MAX          = 5.0  # máximo segundos de análisis
        CONF_MIN_RACHA      = 0.85 # confianza mínima para contar en racha
        FRAMES_CONSISTENTES = 3    # frames seguidos iguales para terminar

        yolo = YOLO(YOLO_PATH)
        print("✓ YOLOv8 cargado correctamente")

        transform = transforms.Compose([
            transforms.Resize((224, 224)),
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        ])
        resnet = models.resnet18(weights=None)
        resnet.fc = torch.nn.Linear(resnet.fc.in_features, len(CLASES))
        resnet.load_state_dict(torch.load(RESNET_PATH, map_location="cpu"))
        resnet.eval()
        print("✓ ResNet18 cargado correctamente")
        print("✓ Pipeline YOLO → ResNet18 adaptativo listo")

        esp32_disponible = _serial_esp32 is not None and _serial_esp32.is_open
        limon_en_pluma   = False
        cooldown         = 0

        while _ultimo_resultado.get('activo', False):

            # ── Leer serial SIEMPRE — nunca perder LIMON_LISTO ───
            try:
                with _serial_lock:
                    if _serial_esp32 and _serial_esp32.is_open and _serial_esp32.in_waiting > 0:
                        linea = _serial_esp32.readline().decode('utf-8', errors='ignore').strip()
                        if linea:
                            print(f"← ESP32: {linea}")
                        if linea == "LIMON_LISTO":
                            print("✓ ESP32: limón listo para analizar")
                            limon_en_pluma = True
            except Exception as e:
                print(f"⚠ Error leyendo serial: {e}")

            frame = _ultimo_frame
            if frame is None:
                time.sleep(0.1)
                continue

            if cooldown > 0:
                cooldown -= 1
                time.sleep(0.1)
                continue

            # ── Verificar si hay limón esperando ─────────────────
            esp32_ok = _serial_esp32 is not None and _serial_esp32.is_open
            if esp32_ok and not limon_en_pluma:
                time.sleep(0.05)
                continue

            # ── Análisis adaptativo multi-ángulo ──────────────
            print("🔄 Iniciando análisis adaptativo...")
            clasificaciones = []  # (cat, conf_val, diametro_mm)
            racha_actual    = []  # frames consecutivos con mismo resultado
            t_inicio        = time.time()

            while time.time() - t_inicio < TIEMPO_MAX:
                if not _ultimo_resultado.get('activo', False):
                    break

                frame = _ultimo_frame
                if frame is None:
                    time.sleep(0.1)
                    continue

                # ── YOLO detecta ──────────────────────────────
                resultados = yolo(frame, conf=0.5, verbose=False)
                boxes = resultados[0].boxes

                if boxes is None or len(boxes) == 0:
                    racha_actual = []
                    _bbox_actual = None
                    time.sleep(0.2)
                    continue

                mejor_box = boxes[boxes.conf.argmax()]
                x1, y1, x2, y2 = map(int, mejor_box.xyxy[0].tolist())
                conf_yolo = float(mejor_box.conf[0])

                h, w = frame.shape[:2]
                x1 = max(0, x1); y1 = max(0, y1)
                x2 = min(w, x2); y2 = min(h, y2)

                # ── Guardar coordenadas bbox ──────────────────
                _bbox_actual = (x1, y1, x2, y2, conf_yolo)

                # Calcular diámetro
                ancho_px    = x2 - x1
                alto_px     = y2 - y1
                diametro_px = (ancho_px + alto_px) / 2
                diametro_mm = round(diametro_px * FACTOR_CALIBRACION, 1)

                roi = frame[y1:y2, x1:x2]
                cv2.imwrite('debug_roi.jpg', roi)
                cv2.imwrite('debug_frame.jpg', frame)
                if roi.size == 0:
                    time.sleep(0.1)
                    continue
                cv2.imwrite('debug_roi.jpg', roi)
                # ── ResNet18 clasifica ────────────────────────
                img    = Image.fromarray(cv2.cvtColor(roi, cv2.COLOR_BGR2RGB))
                tensor = transform(img).unsqueeze(0)

                with torch.no_grad():
                    output = resnet(tensor)
                    probs  = torch.softmax(output, dim=1)[0]
                    conf, idx = torch.max(probs, 0)

                conf_val = float(conf.item())
                cat = CLASES[idx.item()]
                etq = ETIQUETAS[idx.item()]

                if conf_val >= 0.60:
                    clasificaciones.append((cat, conf_val, diametro_mm))
                    print(f"  📸 {etq} ({conf_val*100:.1f}%) | {diametro_mm}mm")

                    # ── Verificar consistencia ────────────────
                    if conf_val >= CONF_MIN_RACHA:
                        if racha_actual and racha_actual[-1] == cat:
                            racha_actual.append(cat)
                        else:
                            racha_actual = [cat]  # reiniciar racha

                        if len(racha_actual) >= FRAMES_CONSISTENTES:
                            t_total = round(time.time() - t_inicio, 1)
                            print(f"  ✓ Consistencia en {t_total}s ({FRAMES_CONSISTENTES} frames iguales)")
                            break
                    else:
                        racha_actual = []  # confianza baja rompe la racha

                time.sleep(0.3)  # ~3 frames por segundo

            # ── Determinar resultado final ────────────────────
            if not clasificaciones:
                print("⚠ No se obtuvo clasificación válida")
                limon_en_pluma = False
                cooldown = 10
                continue

            # Quedarse con la PEOR categoría
            peor = min(clasificaciones, key=lambda x: PRIORIDAD.index(x[0]))
            cat, conf_val, _ = peor
            etq = ETIQUETAS[CLASES.index(cat)]

            # Diámetro promedio de todos los frames
            diametro_promedio = round(
                sum(c[2] for c in clasificaciones) / len(clasificaciones), 1
            )

            # Calibre con diámetro promedio
            if diametro_promedio > 58:   calibre = "Cal. 1"
            elif diametro_promedio > 52: calibre = "Cal. 2"
            elif diametro_promedio > 46: calibre = "Cal. 3"
            elif diametro_promedio > 40: calibre = "Cal. 4"
            else:                        calibre = "Cal. 5"

            print(f"✅ Resultado: {etq} | {diametro_promedio}mm — {calibre} | {len(clasificaciones)} frames")

            # ── Guardar en BD ─────────────────────────────────
            precio = PrecioCategoria.objects.filter(categoria=cat).first()
            limon  = Limon.objects.create(
                lote_id=lote_id,
                categoria=cat,
                confianza_ia=round(conf_val * 100, 2),
                diametro_mm=diametro_promedio,
                calibre=calibre,
                precio_por_kg=precio.precio_kg if precio else None,
            )
            _ultimo_resultado['ultimo'] = {
                'id':        limon.id,
                'categoria': cat,
                'etiqueta':  etq,
                'confianza': round(conf_val * 100, 1),
                'diametro':  diametro_promedio,
                'calibre':   calibre,
            }

            _enviar_esp32(cat)
            limon_en_pluma = False
            cooldown = 20  # ~2 segundos antes de siguiente limón

            time.sleep(0.1)

    except Exception as e:
        print(f"❌ ERROR en hilo de clasificación: {e}")
        import traceback
        traceback.print_exc()
    finally:
        _ultimo_resultado['activo'] = False
        _bbox_actual = None
        print("Hilo de clasificación terminado")


# ── Endpoints de Reportes ──────────────────────────────────────

@login_required
def api_reporte_lote(request, pk):
    lote = get_object_or_404(Lote, pk=pk)
    limones = lote.limones.all()

    diametros = [float(l.diametro_mm) for l in limones if l.diametro_mm]
    diametro_promedio = round(sum(diametros) / len(diametros), 1) if diametros else None

    return JsonResponse({
        'total':      lote.total_limones,
        'distribucion': lote.distribucion,
        'valor_estimado': str(lote.valor_estimado),
        'diametro_promedio': diametro_promedio,
        'proveedor':  str(lote.proveedor),
        'fecha':      lote.created_at.strftime('%d/%m/%Y %H:%M'),
        'status':     lote.get_status_display(),
        'limones': [
            {
                'categoria':  l.categoria,
                'confianza':  str(l.confianza_ia) if l.confianza_ia else None,
                'diametro_mm': str(l.diametro_mm) if l.diametro_mm else None,
                'calibre':    l.calibre,
                'hora':       l.created_at.strftime('%H:%M:%S'),
            }
            for l in limones
        ]
    })


@login_required
def api_reporte_proveedor(request, pk):
    proveedor = get_object_or_404(Proveedor, pk=pk)
    lotes = proveedor.lotes.all()

    total_limones = sum(l.total_limones for l in lotes)
    valor_total   = sum(l.valor_estimado for l in lotes)

    # % exportable = (extra + primera_a + primera_b) / total
    exportables = 0
    for lote in lotes:
        dist = lote.distribucion
        exportables += dist.get('extra', 0) + dist.get('primera_a', 0) + dist.get('primera_b', 0)
    pct_exportable = round((exportables / total_limones * 100), 1) if total_limones > 0 else 0

    return JsonResponse({
        'proveedor':     str(proveedor),
        'total_lotes':   lotes.count(),
        'total_limones': total_limones,
        'valor_total':   str(round(valor_total, 2)),
        'pct_exportable': pct_exportable,
        'lotes': [
            {
                'codigo':    lote.codigo,
                'fecha':     lote.created_at.strftime('%d/%m/%Y'),
                'total':     lote.total_limones,
                'extra':     lote.distribucion.get('extra', 0),
                'primera_a': lote.distribucion.get('primera_a', 0),
                'primera_b': lote.distribucion.get('primera_b', 0),
                'rechazo':   lote.distribucion.get('rechazo', 0),
                'valor':     str(lote.valor_estimado),
                'status':    lote.status,
            }
            for lote in lotes
        ]
        
    })


# ── Descarga PDF reporte lote ──────────────────────────────────
@login_required
def descargar_pdf_lote(request, pk):
    from reportlab.lib.pagesizes import letter
    from reportlab.lib import colors
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
    from reportlab.lib.styles import getSampleStyleSheet
    from django.http import HttpResponse
    import io

    lote = get_object_or_404(Lote, pk=pk)
    limones = lote.limones.all()
    dist = lote.distribucion
    total = max(lote.total_limones, 1)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph(f"Reporte de Lote — {lote.codigo}", styles['Title']))
    elements.append(Paragraph("NeuraLemon — Sistema de Clasificación de Limón Persa", styles['Normal']))
    elements.append(Spacer(1, 16))

    info = [
        ["Proveedor", str(lote.proveedor)],
        ["Fecha apertura", lote.created_at.strftime('%d/%m/%Y %H:%M')],
        ["Estado", lote.get_status_display()],
        ["Total clasificados", str(lote.total_limones)],
        ["Valor estimado", f"${lote.valor_estimado}"],
    ]
    t = Table(info, colWidths=[150, 300])
    t.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (0,-1), colors.HexColor('#E8F5E9')),
        ('FONTNAME', (0,0), (0,-1), 'Helvetica-Bold'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
        ('FONTSIZE', (0,0), (-1,-1), 10),
        ('PADDING', (0,0), (-1,-1), 6),
    ]))
    elements.append(t)
    elements.append(Spacer(1, 16))

    elements.append(Paragraph("Distribución por categoría", styles['Heading2']))
    elements.append(Spacer(1, 8))
    dist_data = [
        ["Categoría", "Cantidad", "% del lote"],
        ["Extra",     str(dist.get('extra',0)),     f"{round(dist.get('extra',0)/total*100,1)}%"],
        ["Primera A", str(dist.get('primera_a',0)), f"{round(dist.get('primera_a',0)/total*100,1)}%"],
        ["Primera B", str(dist.get('primera_b',0)), f"{round(dist.get('primera_b',0)/total*100,1)}%"],
        ["Rechazo",   str(dist.get('rechazo',0)),   f"{round(dist.get('rechazo',0)/total*100,1)}%"],
    ]
    t2 = Table(dist_data, colWidths=[150, 100, 100])
    t2.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#2E7D32')),
        ('TEXTCOLOR',  (0,0), (-1,0), colors.white),
        ('FONTNAME',   (0,0), (-1,0), 'Helvetica-Bold'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
        ('FONTSIZE', (0,0), (-1,-1), 10),
        ('PADDING', (0,0), (-1,-1), 6),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#F1F8E9')]),
    ]))
    elements.append(t2)
    elements.append(Spacer(1, 16))

    elements.append(Paragraph("Detalle de limones clasificados", styles['Heading2']))
    elements.append(Spacer(1, 8))
    CAT_LABELS = {'extra': 'Extra', 'primera_a': 'Primera A', 'primera_b': 'Primera B', 'rechazo': 'Rechazo'}
    tabla_data = [["#", "Categoría", "Confianza", "Diámetro", "Calibre", "Hora"]]
    for i, l in enumerate(limones, 1):
        tabla_data.append([
            str(i),
            CAT_LABELS.get(l.categoria, l.categoria or '—'),
            f"{l.confianza_ia}%" if l.confianza_ia else '—',
            f"{l.diametro_mm} mm" if l.diametro_mm else '—',
            l.calibre or '—',
            l.created_at.strftime('%H:%M:%S'),
        ])
    t3 = Table(tabla_data, colWidths=[30, 90, 70, 80, 70, 80])
    t3.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#1B5E20')),
        ('TEXTCOLOR',  (0,0), (-1,0), colors.white),
        ('FONTNAME',   (0,0), (-1,0), 'Helvetica-Bold'),
        ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
        ('FONTSIZE', (0,0), (-1,-1), 9),
        ('PADDING', (0,0), (-1,-1), 5),
        ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#F9FBE7')]),
    ]))
    elements.append(t3)

    doc.build(elements)
    buffer.seek(0)
    response = HttpResponse(buffer, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="reporte_{lote.codigo}.pdf"'
    return response


# ── Descarga Excel reporte lote ────────────────────────────────
@login_required
def descargar_excel_lote(request, pk):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from django.http import HttpResponse
    import io

    lote = get_object_or_404(Lote, pk=pk)
    limones = lote.limones.all()
    dist = lote.distribucion

    wb = Workbook()
    ws = wb.active
    ws.title = f"Lote {lote.codigo}"

    verde      = PatternFill("solid", fgColor="2E7D32")
    verde_claro= PatternFill("solid", fgColor="E8F5E9")
    blanco     = PatternFill("solid", fgColor="FFFFFF")
    alt        = PatternFill("solid", fgColor="F1F8E9")
    bold       = Font(bold=True)
    bold_white = Font(bold=True, color="FFFFFF")
    thin       = Side(style='thin', color='AAAAAA')
    borde      = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws.merge_cells('A1:F1')
    ws['A1'] = f"Reporte de Lote — {lote.codigo}"
    ws['A1'].font = Font(bold=True, size=14)
    ws['A1'].alignment = Alignment(horizontal='center')
    ws.row_dimensions[1].height = 28

    ws.append([])
    info_rows = [
        ("Proveedor", str(lote.proveedor)),
        ("Fecha apertura", lote.created_at.strftime('%d/%m/%Y %H:%M')),
        ("Estado", lote.get_status_display()),
        ("Total clasificados", lote.total_limones),
        ("Valor estimado", f"${lote.valor_estimado}"),
        ("Extra", dist.get('extra', 0)),
        ("Primera A", dist.get('primera_a', 0)),
        ("Primera B", dist.get('primera_b', 0)),
        ("Rechazo", dist.get('rechazo', 0)),
    ]
    for label, value in info_rows:
        ws.append([label, value])
        row = ws.max_row
        ws.cell(row, 1).font = bold
        ws.cell(row, 1).fill = verde_claro
        ws.cell(row, 1).border = borde
        ws.cell(row, 2).border = borde

    ws.append([])
    CAT_LABELS = {'extra': 'Extra', 'primera_a': 'Primera A', 'primera_b': 'Primera B', 'rechazo': 'Rechazo'}
    headers = ["#", "Categoría", "Confianza (%)", "Diámetro (mm)", "Calibre", "Hora"]
    ws.append(headers)
    header_row = ws.max_row
    for col in range(1, 7):
        ws.cell(header_row, col).fill = verde
        ws.cell(header_row, col).font = bold_white
        ws.cell(header_row, col).alignment = Alignment(horizontal='center')
        ws.cell(header_row, col).border = borde

    for i, l in enumerate(limones, 1):
        ws.append([
            i,
            CAT_LABELS.get(l.categoria, l.categoria or ''),
            float(l.confianza_ia) if l.confianza_ia else '',
            float(l.diametro_mm) if l.diametro_mm else '',
            l.calibre or '',
            l.created_at.strftime('%H:%M:%S'),
        ])
        row = ws.max_row
        fill = alt if i % 2 == 0 else blanco
        for col in range(1, 7):
            ws.cell(row, col).fill = fill
            ws.cell(row, col).border = borde
            ws.cell(row, col).alignment = Alignment(horizontal='center')

    for col, width in [('A',6),('B',14),('C',14),('D',14),('E',12),('F',12)]:
        ws.column_dimensions[col].width = width

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    response = HttpResponse(buffer, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="reporte_{lote.codigo}.xlsx"'
    return response
