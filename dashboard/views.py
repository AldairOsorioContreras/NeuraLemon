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

# ── Cámara compartida global ───────────────────────────────────
_camara = None
_camara_lock = threading.Lock()
_ultimo_frame = None
_proceso_ia = None
_ultimo_resultado = {}


def _iniciar_camara():
    global _camara, _ultimo_frame
    with _camara_lock:
        if _camara is None or not _camara.isOpened():
            _camara = cv2.VideoCapture(1)  # C920
            if not _camara.isOpened():
                _camara = cv2.VideoCapture(0)

def _leer_frames():
    global _ultimo_frame, _camara
    _iniciar_camara()
    while True:
        if _camara and _camara.isOpened():
            ret, frame = _camara.read()
            if ret:
                _ultimo_frame = frame
        time.sleep(0.033)


# Iniciar el hilo de lectura al arrancar
_hilo_camara = threading.Thread(target=_leer_frames, daemon=True)
_hilo_camara.start()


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
    lotes_abiertos = Lote.objects.filter(
        status=Lote.STATUS_ABIERTO
    ).select_related('proveedor')
    context = {
        'active': 'monitor',
        'page_title': 'Monitor de Banda',
        'lote_activo': lote_activo,
        'lotes_abiertos': lotes_abiertos,
        'clasificaciones': Limon.CATEGORIA_CHOICES,
    }
    return render(request, 'dashboard/index.html', context)


def camera_stream(request):
    """Stream MJPEG usando el frame compartido"""
    def generar_frames():
        global _ultimo_frame
        frame_vacio = np.zeros((480, 640, 3), dtype=np.uint8)
        cv2.putText(frame_vacio, "Iniciando camara...", (160, 240),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (80, 80, 80), 2)

        while True:
            frame = _ultimo_frame if _ultimo_frame is not None else frame_vacio
            _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
            time.sleep(0.033)

    return StreamingHttpResponse(
        generar_frames(),
        content_type='multipart/x-mixed-replace; boundary=frame'
    )


def camera_stream_lateral(request):
    """Cámara lateral — por ahora muestra pantalla con mensaje"""
    def generar_frames():
        while True:
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            cv2.putText(frame, "Camara lateral no disponible", (80, 240),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (60, 60, 60), 2)
            _, buffer = cv2.imencode('.jpg', frame)
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + buffer.tobytes() + b'\r\n')
            time.sleep(1)

    return StreamingHttpResponse(
        generar_frames(),
        content_type='multipart/x-mixed-replace; boundary=frame'
    )


@login_required
def lotes_view(request):
    if request.method == 'POST':
        form = LoteForm(request.POST)
        if form.is_valid():
            lote = form.save()
            ActivityLog.objects.create(
                user=request.user,
                module=ActivityLog.MODULE_LOTE,
                action='create_lote',
                description=f'Lote {lote.codigo} creado.',
                level=ActivityLog.LEVEL_SUCCESS,
            )
            messages.success(request, f'Lote {lote.codigo} creado correctamente.')
            return redirect('dashboard:lotes')
        else:
            messages.error(request, 'Error al crear el lote.')
    else:
        form = LoteForm()

    lotes = Lote.objects.select_related('proveedor').all()
    context = {
        'active': 'lotes',
        'page_title': 'Lotes',
        'form': form,
        'lotes': lotes,
        'total': lotes.count(),
        'abiertos': lotes.filter(status=Lote.STATUS_ABIERTO).count(),
        'cerrados': lotes.filter(status=Lote.STATUS_CERRADO).count(),
    }
    return render(request, 'dashboard/index.html', context)


@login_required
def lote_detail_view(request, pk):
    lote = get_object_or_404(Lote, pk=pk)
    limones = lote.limones.all()
    distribucion = lote.distribucion
    context = {
        'active': 'lotes',
        'page_title': f'Lote {lote.codigo}',
        'lote': lote,
        'limones': limones,
        'distribucion': distribucion,
    }
    return render(request, 'dashboard/lote_detail.html', context)


@login_required
def historial_view(request):
    logs = ActivityLog.objects.select_related('user').all()[:100]
    limones = Limon.objects.select_related('lote__proveedor').all()[:50]
    context = {
        'active': 'historial',
        'page_title': 'Historial',
        'logs': logs,
        'limones': limones,
    }
    return render(request, 'dashboard/index.html', context)


@login_required
def enfermedades_view(request):
    padecimientos = Padecimiento.objects.all()
    limones_enfermos = Limon.objects.filter(
        padecimiento__isnull=False
    ).select_related('lote__proveedor', 'padecimiento')
    context = {
        'active': 'enfermedades',
        'page_title': 'Enfermedades',
        'padecimientos': padecimientos,
        'limones_enfermos': limones_enfermos,
        'total_enfermos': limones_enfermos.count(),
    }
    return render(request, 'dashboard/index.html', context)


@login_required
def reportes_view(request):
    lotes = Lote.objects.filter(
        status=Lote.STATUS_CERRADO
    ).select_related('proveedor')
    context = {
        'active': 'reportes',
        'page_title': 'Reportes',
        'lotes': lotes,
    }
    return render(request, 'dashboard/index.html', context)


@login_required
def configuracion_view(request):
    precios = PrecioCategoria.objects.all()
    context = {
        'active': 'configuracion',
        'page_title': 'Configuración',
        'precios': precios,
    }
    return render(request, 'dashboard/index.html', context)


@login_required
def proveedores_view(request):
    if request.method == 'POST':
        form = ProveedorForm(request.POST)
        if form.is_valid():
            proveedor = form.save()
            ActivityLog.objects.create(
                user=request.user,
                module=ActivityLog.MODULE_SETTINGS,
                action='create_proveedor',
                description=f'Proveedor {proveedor} registrado.',
                level=ActivityLog.LEVEL_SUCCESS,
            )
            messages.success(request, f'Proveedor {proveedor} registrado correctamente.')
            return redirect('dashboard:proveedores')
        else:
            messages.error(request, 'Error al registrar el proveedor.')
    else:
        form = ProveedorForm()

    proveedores = Proveedor.objects.all()
    context = {
        'active': 'configuracion',
        'page_title': 'Proveedores',
        'form': form,
        'proveedores': proveedores,
    }
    return render(request, 'dashboard/proveedores.html', context)


# ── API ────────────────────────────────────────────────────────

@csrf_exempt
def api_clasificar(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requerido'}, status=405)
    try:
        data = json.loads(request.body)
        lote_id   = data.get('lote_id')
        categoria = data.get('categoria')
        confianza = data.get('confianza')
        diametro  = data.get('diametro_mm')

        lote    = get_object_or_404(Lote, pk=lote_id)
        calibre = Limon.calcular_calibre(diametro) if diametro else None
        precio  = PrecioCategoria.objects.filter(categoria=categoria).first()

        limon = Limon.objects.create(
            lote=lote,
            categoria=categoria,
            confianza_ia=confianza,
            diametro_mm=diametro,
            calibre=calibre,
            precio_por_kg=precio.precio_kg if precio else None,
        )
        return JsonResponse({
            'ok': True,
            'limon_id': limon.id,
            'categoria': limon.get_categoria_display(),
            'valor_estimado': str(lote.valor_estimado),
        })
    except Exception as e:
        return JsonResponse({'error': str(e)}, status=500)


@login_required
def api_lote_stats(request, pk):
    lote = get_object_or_404(Lote, pk=pk)
    return JsonResponse({
        'total': lote.total_limones,
        'distribucion': lote.distribucion,
        'valor_estimado': str(lote.valor_estimado),
    })


@csrf_exempt
@login_required
def iniciar_clasificacion(request):
    global _proceso_ia
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requerido'}, status=405)

    data    = json.loads(request.body)
    lote_id = data.get('lote_id')
    if not lote_id:
        return JsonResponse({'error': 'lote_id requerido'}, status=400)

    lote = get_object_or_404(Lote, pk=lote_id)
    lote.status = Lote.STATUS_PROCESANDO
    lote.save()

    ActivityLog.objects.create(
        user=request.user,
        module=ActivityLog.MODULE_BANDA,
        action='iniciar_banda',
        description=f'Clasificación iniciada para lote {lote.codigo}',
        level=ActivityLog.LEVEL_SUCCESS,
    )

    if _proceso_ia is None or not _proceso_ia.is_alive():
        _proceso_ia = threading.Thread(
            target=_hilo_clasificacion,
            args=(lote_id, request.user.id),
            daemon=True
        )
        _proceso_ia.start()

    return JsonResponse({'ok': True, 'lote': lote.codigo})


@csrf_exempt
@login_required
def detener_clasificacion(request):
    global _ultimo_resultado
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requerido'}, status=405)

    data    = json.loads(request.body)
    lote_id = data.get('lote_id')
    _ultimo_resultado['activo'] = False

    if lote_id:
        lote = get_object_or_404(Lote, pk=lote_id)
        lote.status     = Lote.STATUS_CERRADO
        lote.cerrado_at = timezone.now()
        lote.save()

        ActivityLog.objects.create(
            user=request.user,
            module=ActivityLog.MODULE_BANDA,
            action='detener_banda',
            description=f'Clasificación detenida. Lote {lote.codigo} cerrado.',
            level=ActivityLog.LEVEL_SUCCESS,
        )

    return JsonResponse({'ok': True})


@login_required
def monitor_status(request):
    global _ultimo_resultado
    lote_id = request.GET.get('lote_id')
    stats   = {}
    if lote_id:
        try:
            lote  = Lote.objects.get(pk=lote_id)
            stats = {
                'total': lote.total_limones,
                'distribucion': lote.distribucion,
                'valor_estimado': str(lote.valor_estimado),
            }
        except Lote.DoesNotExist:
            pass

    return JsonResponse({
        'activo': _ultimo_resultado.get('activo', False),
        'ultimo': _ultimo_resultado.get('ultimo', None),
        'stats':  stats,
    })


def _hilo_clasificacion(lote_id, user_id):
    """Hilo que corre la IA usando el frame compartido"""
    import torch
    import torchvision.transforms as transforms
    from torchvision import models
    from PIL import Image

    global _ultimo_resultado, _ultimo_frame

    _ultimo_resultado['activo'] = True

    MODELO_PATH = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'ml', 'modelo_neuralemon_mejor.pth'
    )
    CLASES    = ["extra", "primera_a", "primera_b", "rechazo"]
    ETIQUETAS = ["Extra", "Primera A", "Primera B", "Rechazo"]

    transform = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
    ])

    model = models.resnet18(weights=None)
    model.fc = torch.nn.Linear(model.fc.in_features, len(CLASES))
    model.load_state_dict(torch.load(MODELO_PATH, map_location="cpu"))
    model.eval()

    limon_detectado  = False
    frames_sin_limon = 0
    cooldown         = 0

    while _ultimo_resultado.get('activo', False):
        frame = _ultimo_frame
        if frame is None:
            time.sleep(0.1)
            continue

        if cooldown > 0:
            cooldown -= 1
            time.sleep(0.033)
            continue

        # Detectar limón por color HSV
        hsv  = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, np.array([25, 40, 40]), np.array([95, 255, 255]))
        kernel = np.ones((5, 5), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        limon_encontrado = False
        if contours:
            c = max(contours, key=cv2.contourArea)
            if cv2.contourArea(c) > 3000:
                limon_encontrado = True
                (x, y), radio = cv2.minEnclosingCircle(c)
                x, y, radio = int(x), int(y), int(radio)

                if not limon_detectado:
                    limon_detectado = True
                    h, w = frame.shape[:2]
                    x1, y1 = max(0, x - radio), max(0, y - radio)
                    x2, y2 = min(w, x + radio), min(h, y + radio)
                    roi = frame[y1:y2, x1:x2]

                    if roi.size > 0:
                        img    = Image.fromarray(cv2.cvtColor(roi, cv2.COLOR_BGR2RGB))
                        tensor = transform(img).unsqueeze(0)

                        with torch.no_grad():
                            output = model(tensor)
                            probs  = torch.softmax(output, dim=1)[0]
                            conf, idx = torch.max(probs, 0)

                        conf_val = float(conf.item())
                        if conf_val >= 0.65:
                            cat = CLASES[idx.item()]
                            etq = ETIQUETAS[idx.item()]

                            precio = PrecioCategoria.objects.filter(categoria=cat).first()
                            limon  = Limon.objects.create(
                                lote_id=lote_id,
                                categoria=cat,
                                confianza_ia=round(conf_val * 100, 2),
                                precio_por_kg=precio.precio_kg if precio else None,
                            )

                            _ultimo_resultado['ultimo'] = {
                                'id':        limon.id,
                                'categoria': cat,
                                'etiqueta':  etq,
                                'confianza': round(conf_val * 100, 1),
                            }
                            cooldown = 40

        if not limon_encontrado:
            frames_sin_limon += 1
            if frames_sin_limon > 15:
                limon_detectado  = False
                frames_sin_limon = 0

        time.sleep(0.033)

    _ultimo_resultado['activo'] = False
