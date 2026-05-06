from django.urls import path
from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('monitor/', views.monitor_view, name='monitor'),
    path('lotes/', views.lotes_view, name='lotes'),
    path('lotes/<int:pk>/', views.lote_detail_view, name='lote_detail'),
    path('historial/', views.historial_view, name='historial'),
    path('enfermedades/', views.enfermedades_view, name='enfermedades'),
    path('reportes/', views.reportes_view, name='reportes'),
    path('configuracion/', views.configuracion_view, name='configuracion'),
    path('configuracion/proveedores/', views.proveedores_view, name='proveedores'),
    path('api/clasificar/', views.api_clasificar, name='api_clasificar'),
    path('api/lote/<int:pk>/stats/', views.api_lote_stats, name='api_lote_stats'),
path('monitor/stream/', views.camera_stream, name='camera_stream'),
path('monitor/iniciar/', views.iniciar_clasificacion, name='iniciar_clasificacion'),
path('monitor/detener/', views.detener_clasificacion, name='detener_clasificacion'),
path('monitor/status/', views.monitor_status, name='monitor_status'),
path('monitor/stream/lateral/', views.camera_stream_lateral, name='camera_stream_lateral'),
]