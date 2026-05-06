from django import forms
from .models import Proveedor, Lote


class ProveedorForm(forms.ModelForm):
    class Meta:
        model = Proveedor
        fields = ['nombre', 'apellido', 'contacto', 'ubicacion']
        labels = {
            'nombre': 'Nombre',
            'apellido': 'Apellido',
            'contacto': 'Contacto',
            'ubicacion': 'Ubicación',
        }
        widgets = {
            'nombre': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: Juan'}),
            'apellido': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: Pérez'}),
            'contacto': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Teléfono o email'}),
            'ubicacion': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Ej: Veracruz, México'}),
        }


class LoteForm(forms.ModelForm):
    class Meta:
        model = Lote
        fields = ['proveedor', 'cantidad_estimada', 'notas']
        labels = {
            'proveedor': 'Proveedor',
            'cantidad_estimada': 'Cantidad estimada de limones',
            'notas': 'Notas',
        }
        widgets = {
            'proveedor': forms.Select(attrs={'class': 'form-select'}),
            'cantidad_estimada': forms.NumberInput(attrs={'class': 'form-input', 'placeholder': 'Ej: 500'}),
            'notas': forms.Textarea(attrs={'class': 'form-input', 'rows': 3, 'placeholder': 'Observaciones del lote...'}),
        }
