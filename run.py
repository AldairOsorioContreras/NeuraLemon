from waitress import serve
from NeuraLemon.wsgi import application

if __name__ == '__main__':
    print("Servidor NeuraLemon corriendo en http://127.0.0.1:8000")
    serve(application, host='127.0.0.1', port=8000, threads=8)