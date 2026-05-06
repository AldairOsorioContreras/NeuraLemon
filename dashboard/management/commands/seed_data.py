from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta
import random
from dashboard.models import (
    Proveedor, Lote, Limon, Padecimiento,
    PrecioCategoria, ActivityLog
)


class Command(BaseCommand):
    help = 'Crea datos de prueba para el dashboard'

    def handle(self, *args, **kwargs):
        self.stdout.write('Creando datos de prueba...')

        # Precios por categoría
        precios = {
            'primera': ('Primera', 25.00, 'Exportación Asia/Europa'),
            'segunda': ('Segunda', 18.00, 'Exportación EEUU/Canadá'),
            'tercera': ('Tercera', 12.00, 'Mercado nacional premium'),
            'cuarta': ('Cuarta', 8.00, 'Mercado nacional'),
            'quinta': ('Quinta', 5.00, 'Industria/jugos'),
            'rechazo': ('Rechazo', 2.00, 'Descarte'),
        }
        for cat, (label, precio, destino) in precios.items():
            PrecioCategoria.objects.get_or_create(
                categoria=cat,
                defaults={'precio_kg': precio, 'destino': destino}
            )
        self.stdout.write('✓ Precios creados')

        # Padecimientos
        pads = [
            ('Mancha negra', 'Enfermedad fúngica que afecta la cáscara', 'Fúngico'),
            ('Gomosis', 'Exudación de goma en ramas y frutos', 'Bacteriano'),
            ('Trips', 'Daño superficial por insectos', 'Insecto'),
            ('Antracnosis', 'Manchas oscuras en la cáscara', 'Fúngico'),
        ]
        for nombre, concepto, tipo in pads:
            Padecimiento.objects.get_or_create(
                nombre=nombre,
                defaults={'concepto': concepto, 'tipo': tipo}
            )
        self.stdout.write('✓ Padecimientos creados')

        # Proveedores
        proveedores_data = [
            ('Juan', 'Martínez', '2291234567', 'Martínez de la Torre, Ver.'),
            ('María', 'López', '2297654321', 'Álamo Temapache, Ver.'),
            ('Carlos', 'Hernández', '2298765432', 'Naranjos, Ver.'),
        ]
        proveedores = []
        for nombre, apellido, contacto, ubicacion in proveedores_data:
            p, _ = Proveedor.objects.get_or_create(
                contacto=contacto,
                defaults={
                    'nombre': nombre,
                    'apellido': apellido,
                    'ubicacion': ubicacion
                }
            )
            proveedores.append(p)
        self.stdout.write('✓ Proveedores creados')

        # Lotes y limones
        categorias = ['primera', 'segunda', 'tercera', 'cuarta', 'quinta', 'rechazo']
        pesos_cat = {
            'primera': (0.08, 0.12),
            'segunda': (0.07, 0.10),
            'tercera': (0.06, 0.09),
            'cuarta': (0.05, 0.08),
            'quinta': (0.04, 0.07),
            'rechazo': (0.03, 0.06),
        }
        distribucion = [35, 25, 20, 10, 7, 3]

        padecimientos = list(Padecimiento.objects.all())

        for i in range(8):
            proveedor = random.choice(proveedores)
            dias_atras = random.randint(1, 90)
            fecha = timezone.now() - timedelta(days=dias_atras)

            lote = Lote.objects.create(
                proveedor=proveedor,
                status=Lote.STATUS_CERRADO,
                cantidad_estimada=random.randint(300, 800),
                created_at=fecha,
                cerrado_at=fecha + timedelta(hours=random.randint(2, 6))
            )

            cantidad = random.randint(200, 500)
            for _ in range(cantidad):
                cat = random.choices(categorias, weights=distribucion)[0]
                peso_min, peso_max = pesos_cat[cat]
                peso = round(random.uniform(peso_min, peso_max), 3)

                precio = PrecioCategoria.objects.filter(
                    categoria=cat
                ).first()

                padecimiento = None
                if random.random() < 0.05:
                    padecimiento = random.choice(padecimientos)

                Limon.objects.create(
                    lote=lote,
                    categoria=cat,
                    peso=peso,
                    confianza_ia=round(random.uniform(85, 99), 2),
                    precio_por_kg=precio.precio_kg if precio else None,
                    padecimiento=padecimiento,
                    created_at=fecha + timedelta(
                        seconds=random.randint(0, 14400)
                    )
                )

            ActivityLog.objects.create(
                module=ActivityLog.MODULE_LOTE,
                action='close_lote',
                description=f'Lote {lote.codigo} cerrado con {cantidad} limones.',
                level=ActivityLog.LEVEL_SUCCESS,
                created_at=lote.cerrado_at
            )

        self.stdout.write('✓ Lotes y limones creados')
        self.stdout.write(
            self.style.SUCCESS(' Datos de prueba creados correctamente')
        )
