import socket
ip = '192.168.1.20'
puertos = [554, 80, 8080, 8554, 1935, 443]
for p in puertos:
    s = socket.socket()
    s.settimeout(1)
    r = s.connect_ex((ip, p))
    print(f'Puerto {p}: {"ABIERTO" if r==0 else "cerrado"}')
    s.close()