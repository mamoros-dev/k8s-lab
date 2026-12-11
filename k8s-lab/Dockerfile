# Utiliza una imagen base ligera de Python (python:3.11-slim).
FROM python:3.13-slim
# Define un directorio de trabajo dentro del contenedor (ejemplo: /app).
WORKDIR /app
# Copia el requirements.txt e instala las dependencias usando pip install --no-cache-dir -r requirements.txt.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Copia el resto del código (main.py).
COPY main.py .
# Expón el puerto 8000.
EXPOSE 8000
# Define el comando por defecto (CMD) para arrancar la app con uvicorn:
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]