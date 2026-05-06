from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from decimal import Decimal


class Proveedor(models.Model):
    nombre = models.CharField(max_length=80)
    apellido = models.CharField(max_length=120)
    contacto = models.CharField(max_length=255, unique=True)
    ubicacion = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Proveedor"
        verbose_name_plural = "Proveedores"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.nombre} {self.apellido}".strip()


class Padecimiento(models.Model):
    nombre = models.CharField(max_length=100)
    concepto = models.TextField()
    tipo = models.CharField(max_length=50)
    area_afectada = models.DecimalField(
        max_digits=5, decimal_places=2,
        null=True, blank=True
    )

    class Meta:
        verbose_name = "Padecimiento"
        verbose_name_plural = "Padecimientos"

    def __str__(self):
        return self.nombre


class Lote(models.Model):
    STATUS_ABIERTO = "abierto"
    STATUS_PROCESANDO = "procesando"
    STATUS_CERRADO = "cerrado"
    STATUS_CHOICES = [
        (STATUS_ABIERTO, "Abierto"),
        (STATUS_PROCESANDO, "Procesando"),
        (STATUS_CERRADO, "Cerrado"),
    ]

    codigo = models.CharField(max_length=12, unique=True, db_index=True, editable=False)
    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name="lotes")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ABIERTO)
    cantidad_estimada = models.PositiveIntegerField(null=True, blank=True)
    notas = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    cerrado_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Lote"
        verbose_name_plural = "Lotes"
        ordering = ["-created_at"]

    def __str__(self):
        return self.codigo

    def save(self, *args, **kwargs):
        if not self.pk and not self.codigo:
            last = Lote.objects.order_by("-id").first()
            next_num = (last.id + 1) if last else 1
            self.codigo = f"NL-{next_num:04d}"
        super().save(*args, **kwargs)

    @property
    def total_limones(self):
        return self.limones.count()

    @property
    def valor_estimado(self):
        total = Decimal("0")
        for limon in self.limones.all():
            precio = Decimal(str(limon.precio_por_kg or 0))
            peso = limon.peso or Decimal("0.08")
            total += precio * peso
        return round(total, 2)

    @property
    def distribucion(self):
        result = {}
        for cat, _ in Limon.CATEGORIA_CHOICES:
            result[cat] = self.limones.filter(categoria=cat).count()
        return result


class Limon(models.Model):
    """Limón individual analizado por la IA"""

    # Categorías según norma NMX-FF-077-1996-SCFI
    CATEGORIA_EXTRA = "extra"
    CATEGORIA_PRIMERA_A = "primera_a"
    CATEGORIA_PRIMERA_B = "primera_b"
    CATEGORIA_RECHAZO = "rechazo"
    CATEGORIA_CHOICES = [
        (CATEGORIA_EXTRA,     "Extra"),
        (CATEGORIA_PRIMERA_A, "Primera A"),
        (CATEGORIA_PRIMERA_B, "Primera B"),
        (CATEGORIA_RECHAZO,   "Rechazo"),
    ]

    # Calibres según norma (diámetro en mm)
    CALIBRE_1 = "cal_1"   # > 58 mm
    CALIBRE_2 = "cal_2"   # 53-58 mm
    CALIBRE_3 = "cal_3"   # 48-53 mm
    CALIBRE_4 = "cal_4"   # 43-48 mm
    CALIBRE_5 = "cal_5"   # < 43 mm
    CALIBRE_CHOICES = [
        (CALIBRE_1, "Calibre 1 (>58mm)"),
        (CALIBRE_2, "Calibre 2 (53-58mm)"),
        (CALIBRE_3, "Calibre 3 (48-53mm)"),
        (CALIBRE_4, "Calibre 4 (43-48mm)"),
        (CALIBRE_5, "Calibre 5 (<43mm)"),
    ]

    lote = models.ForeignKey(Lote, on_delete=models.CASCADE, related_name="limones")

    # Clasificación IA
    categoria = models.CharField(
        max_length=12, choices=CATEGORIA_CHOICES,
        null=True, blank=True
    )
    confianza_ia = models.DecimalField(
        max_digits=5, decimal_places=2,
        null=True, blank=True,
        help_text="Confianza del modelo ResNet18 en %"
    )

    # Mediciones físicas
    diametro_mm = models.DecimalField(
        max_digits=5, decimal_places=2,
        null=True, blank=True,
        help_text="Diámetro ecuatorial en mm (calculado por visión)"
    )
    calibre = models.CharField(
        max_length=10, choices=CALIBRE_CHOICES,
        null=True, blank=True
    )
    peso = models.DecimalField(
        max_digits=5, decimal_places=3,
        null=True, blank=True,
        help_text="Peso estimado en kg"
    )

    # Características visuales detectadas
    color_cascara = models.CharField(max_length=20, blank=True)
    textura_cascara = models.CharField(max_length=30, blank=True)
    brillo = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    uniformidad = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    estado_pedunculo = models.CharField(max_length=30, blank=True)
    nivel_madurez = models.CharField(max_length=30, blank=True)

    # Económico
    precio_por_kg = models.DecimalField(
        max_digits=8, decimal_places=2,
        null=True, blank=True
    )

    # Enfermedad detectada
    padecimiento = models.ForeignKey(
        Padecimiento, on_delete=models.SET_NULL,
        null=True, blank=True, related_name="limones"
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Limón"
        verbose_name_plural = "Limones"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Limón {self.id} — {self.lote.codigo} — {self.get_categoria_display()}"

    @staticmethod
    def calcular_calibre(diametro_mm):
        """Calcula el calibre según norma NMX-FF-077-1996-SCFI"""
        if diametro_mm is None:
            return None
        d = float(diametro_mm)
        if d > 58:
            return Limon.CALIBRE_1
        elif d >= 53:
            return Limon.CALIBRE_2
        elif d >= 48:
            return Limon.CALIBRE_3
        elif d >= 43:
            return Limon.CALIBRE_4
        else:
            return Limon.CALIBRE_5


class ImagenLimon(models.Model):
    CAMARA_CENITAL = "cenital"
    CAMARA_INTERIOR = "interior"
    CAMARA_CHOICES = [
        (CAMARA_CENITAL,  "Cenital (IA)"),
        (CAMARA_INTERIOR, "Interior (monitoreo)"),
    ]

    limon = models.ForeignKey(Limon, on_delete=models.CASCADE, related_name="imagenes")
    camara = models.CharField(max_length=10, choices=CAMARA_CHOICES, default=CAMARA_CENITAL)
    imagen = models.ImageField(upload_to="limones/%Y/%m/")
    rgb = models.JSONField(default=dict, blank=True)
    hsv = models.JSONField(default=dict, blank=True)
    umbral = models.JSONField(default=dict, blank=True)
    numero_pixeles = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Imagen de Limón"
        verbose_name_plural = "Imágenes de Limón"

    def __str__(self):
        return f"Imagen {self.camara} — Limón {self.limon.id}"


class PrecioCategoria(models.Model):
    """Precios por categoría para el cálculo económico del lote"""
    categoria = models.CharField(
        max_length=12,
        choices=Limon.CATEGORIA_CHOICES,
        unique=True
    )
    precio_kg = models.DecimalField(max_digits=8, decimal_places=2)
    destino = models.CharField(max_length=100, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Precio por Categoría"
        verbose_name_plural = "Precios por Categoría"

    def __str__(self):
        return f"{self.get_categoria_display()} — ${self.precio_kg}/kg"


class ActivityLog(models.Model):
    LEVEL_INFO    = "info"
    LEVEL_SUCCESS = "success"
    LEVEL_WARNING = "warning"
    LEVEL_ERROR   = "error"
    LEVEL_CHOICES = [
        (LEVEL_INFO,    "Info"),
        (LEVEL_SUCCESS, "Éxito"),
        (LEVEL_WARNING, "Advertencia"),
        (LEVEL_ERROR,   "Error"),
    ]

    MODULE_AUTH     = "auth"
    MODULE_BANDA    = "banda"
    MODULE_LOTE     = "lote"
    MODULE_IA       = "ia"
    MODULE_REPORTES = "reportes"
    MODULE_SETTINGS = "settings"
    MODULE_CHOICES  = [
        (MODULE_AUTH,     "Autenticación"),
        (MODULE_BANDA,    "Banda"),
        (MODULE_LOTE,     "Lote"),
        (MODULE_IA,       "IA"),
        (MODULE_REPORTES, "Reportes"),
        (MODULE_SETTINGS, "Configuración"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="activity_logs"
    )
    module      = models.CharField(max_length=20, choices=MODULE_CHOICES)
    action      = models.CharField(max_length=100)
    description = models.TextField()
    level       = models.CharField(max_length=10, choices=LEVEL_CHOICES, default=LEVEL_INFO)
    metadata    = models.JSONField(default=dict, blank=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Log de Actividad"
        verbose_name_plural = "Logs de Actividad"
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.module}] {self.description}"