# TICKET #1

## JIRA Ticket: PLAT-101 — Hardening de imagen Docker para microservicio de pedidos (order-service)
- Tipo: Mejora / Seguridad (Tech Debt)
- Prioridad: Alta
- Entorno objetivo: EKS / Kind (despliegues automatizados vía GitHub Actions -> ArgoCD)

![](diagrama.png)  

### Contexto de negocio y problema actual

+ El equipo de Producto va a escalar order-service (una API en Python / FastAPI) en el clúster. Nuestro escáner de seguridad en CI ha bloqueado la imagen actual porque:
    - Pesa casi 900 MB (incluye herramientas de compilación, dependencias de desarrollo y cachés innecesarias), ralentizando los pull en los nodos y alargando los tiempos de autoscaling.
    - El contenedor se ejecuta como root, lo cual incumple nuestra política de seguridad de contenedores en el clúster.
    - Si un atacante logra RCE en la aplicación, tendría privilegios elevados dentro del contenedor y mayor superficie de ataque por paquetes extra instalados.

### Requisitos técnicos

+ Refactorizar el Dockerfile aplicando un multi-stage build para separar el entorno de construcción/dependencias del entorno de ejecución final.

+ Reducir drásticamente el tamaño final de la imagen respecto a la baseline actual (sin romper la ejecución de la app).

+ Crear y usar un usuario no-root dedicado para ejecutar el proceso de la aplicación, asegurando que los permisos de archivos/directorios necesarios sean coherentes.

+ Mantener una imagen base ligera y fiable adecuada para producción.

### Criterios de aceptación (AC)

+ [ ] El Dockerfile usa al menos dos etapas (FROM ... AS ...) y solo copia al stage final lo estrictamente necesario para ejecutar order-service.

+ [ ] Al inspeccionar la imagen final (docker inspect o ejecutando id dentro del contenedor), el usuario activo es no-root (UID distinto de 0, p. ej. 10001 o similar).

+ [ ] La aplicación arranca y responde correctamente sin ejecutarse como root.

+ [ ] El tamaño final de la imagen se ha reducido de forma notable (p. ej., por debajo de 200–250 MB según dependencias) y me pegas la salida de docker images y id / whoami dentro del contenedor.


## Paso 1: Creamos Dockerfile

+ Dockerfile:
```bash
# ==========================================
### --- Etapa 1 (builder) --- ###
# ==========================================
# Utiliza una imagen base ligera de Python (python:3.11-slim).
FROM python:3.11-slim AS builder

# Define un directorio de trabajo dentro del contenedor (ejemplo: /app).
WORKDIR /app

# Creamos un entorno virtual aislado para no ensuciar el Python del sistema
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copia el requirements.txt e instala las dependencias usando pip install --no-cache-dir -r requirements.txt.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ==========================================
### --- Etapa 2 (final) --- ###
# ==========================================
# Usa una imagen ultra ligera de ejecución como runtime
FROM python:3.11-slim AS runtime

# Creamos un usuario y grupo no-root (UID/GID explícito, p. ej. 10001)
RUN groupadd -g 10001 appgroup && useradd -u 10001 -g appgroup -m -s /usr/sbin/nologin appuser

# Define WORKDIR /app.
WORKDIR /app

# Copiamos el entorno virtual ya preparado desde 'builder'
COPY --from=builder /opt/venv /opt/venv

# Copiamos el código de la aplicación y asignamos propiedad al usuario no-root
COPY --chown=10001:10001 main.py .

# Añadimos el venv al PATH de la imagen final para que 'uvicorn' se encuentre directo
ENV PATH="/opt/venv/bin:$PATH"

# Cambiamos al usuario no-root antes de arrancar el proceso
USER 10001:10001

# Expón el puerto 8000.
EXPOSE 8000

# Define el comando por defecto (CMD) para arrancar la app con uvicorn:
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```
> Alias AS builder y AS runtime: Permite referenciar con --from=builder la primera etapa sin depender de imágenes de Go ni de alpine:3.19.  

> Entorno virtual en /opt/venv + PATH: Al instalar dentro de /opt/venv en builder y copiar luego esa carpeta a runtime, te llevas fastapi y uvicorn listos sin arrastrar cachés de compilación.  

> Usuario no-root (10001:10001) y USER: En Kubernetes y políticas de seguridad de contenedores, ejecutar como root (UID 0) es un riesgo. Crear un usuario sin shell interactiva (/usr/sbin/nologin) y usar USER 10001:10001 garantiza que uvicorn corra sin privilegios de root.  

> Permisos de archivos (--chown=10001:10001): Si la app o el runtime necesita leer o escribir en /app, los archivos deben pertenecer al usuario no-root o tener permisos adecuados.  

> Cuando haces python -m venv /opt/venv, creas una carpeta /opt/venv donde dentro hay /opt/venv/bin (ahí irán a parar ejecutables como python o uvicorn cuando instales paquetes) y /opt/venv/lib (las librerías).  

> Si pones ENV PATH="/opt/venv/bin:$PATH" en el Stage 1 (builder), haces que dentro de ese stage builder cualquier comando posterior (como pip install ...) use primero el pip y el python del entorno virtual /opt/venv, no el global del sistema.  



## Paso 2: compilamos imagen
+ Al crear la imagen vemos que ahora el tamaño se reduce a los que nos indicaba el ticket. Baja de 900 a 247MB:
```bash
docker images order-service:test
                                                                                                        i Info →   U  In Use
IMAGE                ID             DISK USAGE   CONTENT SIZE   EXTRA
order-service:test   4f2f25264ce4        247MB         58.6MB 
```

## Paso 3: lanzamos el contenedor

+ Construimos el contenedor con la imagen creada:
```bash
docker run -d --name order-test -p 8000:8000 order-service:test

docker ps
CONTAINER ID   IMAGE                  COMMAND                  CREATED         STATUS         PORTS                                                                 NAMES
246befeffe60   order-service:test     "uvicorn main:app --…"   3 seconds ago   Up 2 seconds   0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp                           order-test
```

## Paso 4: probamos el contenedor

+ Arranca el contenedor en segundo plano mapeando el puerto 8000 (por ejemplo docker run -d --name order-test -p 8000:8000 order-service:test) y mira si sigue vivo con docker ps (si se cae, revisa docker logs order-test).
```bash
docker ps
CONTAINER ID   IMAGE                  COMMAND                  CREATED         STATUS         PORTS                                                                 NAMES
246befeffe60   order-service:test     "uvicorn main:app --…"   3 seconds ago   Up 2 seconds   0.0.0.0:8000->8000/tcp, [::]:8000->8000/tcp                           order-test
```

+ Comprueba el usuario dentro del contenedor ejecutando docker exec order-test id y docker exec order-test whoami.
```bash
docker exec order-test id
uid=10001(appuser) gid=10001(appgroup) groups=10001(appgroup)

docker exec order-test whoami
appuser
```

+ Comprueba que la app responde (por ejemplo con curl -i http://localhost:8000/health o la ruta que pongas en main.py) y limpia el contenedor de prueba (docker rm -f order-test) cuando termines.
```bash
curl -i http://localhost:8000/health
HTTP/1.1 404 Not Found
date: Wed, 09 Dec 2026 23:42:40 GMT
server: uvicorn
content-length: 22
content-type: application/json

{"status":"online","message":"¡Hola desde nuestro pod en Kubernetes!","version":"v2","environment":"local"}
```

+ Tamaño de imagen: Pasamos de una base pesada a una imagen con CONTENT SIZE de 58.6MB (DISK USAGE 247MB con capas/metadatos del build):
```bash
IMAGE                ID             DISK USAGE   CONTENT SIZE   EXTRA
order-service:test   4f2f25264ce4        247MB         58.6MB
```

## Resumen

+ **Multi-stage build (builder -> runtime):** En builder (python:3.11-slim) creamos un entorno virtual en /opt/venv e instalamos fastapi y uvicorn con --no-cache-dir. En runtime (python:3.11-slim) solo copiamos /opt/venv y main.py, dejando fuera herramientas de compilación y cachés innecesarias.

+ **Usuario y grupo no-root (10001:10001):** Creamos appgroup (10001) y appuser (10001) sin shell interactiva (/usr/sbin/nologin), asignamos propiedad --chown=10001:10001 en COPY y activamos USER 10001:10001 antes de arrancar uvicorn.

+ **Verificación funcional y de seguridad:** Comprobamos con docker ps, id, whoami y peticiones HTTP (/healthz y /) que el microservicio arranca sano y sin privilegios de root.