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
COPY --chown=10001:10001 app/ ./app/

# Añadimos el venv al PATH de la imagen final para que 'uvicorn' se encuentre directo
ENV PATH="/opt/venv/bin:$PATH"

# Cambiamos al usuario no-root antes de arrancar el proceso
USER 10001:10001

# Expón el puerto 8000.
EXPOSE 8000

# Define el comando por defecto (CMD) para arrancar la app con uvicorn:
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]



