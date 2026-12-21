# Poner el conversor en internet

El conversor es **un solo proceso** que escucha en un puerto y no guarda nada: el PDF entra, se lee en un
temporal que se borra, y el archivo se entrega por un enlace de un solo uso que vive en memoria 5 minutos.

Eso define el despliegue: **una instancia, sin balanceador**. Si algún día se levantan dos, el enlace de
descarga y el límite diario por cliente dejan de ser confiables (los dos viven en memoria del proceso).

## Lo que hace falta

| Pieza | Qué es | Costo aproximado |
| --- | --- | --- |
| Un servidor | VPS chico (2 vCPU, 2 GB) o una plataforma que corra el Dockerfile | VPS: US$4-6/mes · Fly.io: US$0-5/mes · Render/Railway: US$0-5/mes |
| Un dominio | `extractos.tudominio.com` o el que sea | US$10-15/año |
| Cuenta en la plataforma | la de Leo, con tarjeta (hasta los planes gratis piden tarjeta) | — |
| Nada más | sin base de datos, sin storage, sin colas | — |

No hace falta base de datos ni almacenamiento: el proceso no escribe en disco.

## Opción A: VPS con Docker (la más barata y la más controlable)

En el servidor, con Docker instalado:

```sh
git clone https://github.com/LeonardoVenezia/extractos-converter.git /opt/extractos
cd /opt/extractos
docker build -f deploy/Dockerfile -t extractos .
docker run -d --name extractos --restart unless-stopped -p 127.0.0.1:8080:8080 extractos
```

Caddy en el mismo host termina el TLS y pasa los pedidos:

```sh
apt install caddy     # o el paquete de su repositorio
cp /opt/extractos/deploy/Caddyfile /etc/caddy/Caddyfile   # cambiar el dominio
systemctl reload caddy
```

Caddy pide el certificado solo, renovándolo solo. Con eso el sitio queda en `https://<dominio>`.

## Opción B: VPS sin Docker (systemd)

```sh
git clone https://github.com/LeonardoVenezia/extractos-converter.git /opt/extractos
cd /opt/extractos && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
apt install tesseract-ocr        # solo si se quiere leer escaneos
useradd -r extractos && chown -R extractos /opt/extractos
cp deploy/extractos.service /etc/systemd/system/ && systemctl enable --now extractos
```

## Opción C: Fly.io (sin administrar servidor)

```sh
fly launch --dockerfile deploy/Dockerfile --internal-port 8080
fly deploy
```

Fly da el TLS y el dominio `*.fly.dev`; un dominio propio se agrega con `fly certs add`.

## Variables de entorno

| Variable | Default | Para qué |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | en un despliegue va `0.0.0.0` (el Dockerfile ya lo pone) |
| `PORT` | `8080` | puerto donde escucha |
| `MAX_MB` | `10` | tamaño máximo del PDF |
| `MAX_PAGES` | `10` | páginas máximas por archivo |
| `DAILY_PAGES` | `30` | páginas por día por cliente (en memoria, se reinicia con el proceso) |
| `MAX_CONCURRENT` | `2` | conversiones a la vez; por encima contesta 503 en vez de encolar |
| `OCR_TIMEOUT` | `120` | tope del OCR por pedido |
| `REQUEST_TIMEOUT` | `90` | tope de reloj por pedido |
| `TRUST_PROXY` | vacío | `1` detrás de un proxy: el límite diario usa `X-Forwarded-For` |

`GET /healthz` contesta `ok`: es lo que usan el proxy y la plataforma para saber si el proceso vive.

## Lo que este paquete NO incluye, y hay que saberlo

- **No hay autenticación ni cuentas.** Cualquiera con la URL puede convertir un PDF. El freno es el límite diario
  por IP, que es débil: vive en memoria y se reinicia con el proceso.
- **No hay métricas ni alertas.** Si el proceso se cae, systemd/Docker lo levanta; nadie se entera de un error
  repetido hasta que alguien lo busca.
- **No hay persistencia de resultados**, por diseño: el archivo se entrega una vez y no queda.
- **El CI hay que activarlo a mano una vez**: `deploy/github-actions-tests.yml` es el workflow; se copia a
  `.github/workflows/tests.yml` desde la web de GitHub o con un token que tenga permiso `workflow`. El token que
  usa este repo no lo tiene, por eso el archivo vive en `deploy/`.
- **El proxy no debe loguear los pedidos**: el Caddyfile de ejemplo descarta el log. Si se usa nginx, apagar
  `access_log` para este sitio: la URL de descarga es un secreto de un solo uso y el pedido lleva el PDF.

## Verificación después de desplegar

```sh
curl -s https://<dominio>/healthz                 # ok
curl -s -o /dev/null -w '%{http_code}\n' https://<dominio>/   # 200 y el formulario
```

Y subir un extracto de muestra: el veredicto tiene que ser el mismo que da en local.
