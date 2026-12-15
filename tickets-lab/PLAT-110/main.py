import os
from fastapi import FastAPI
from prometheus_fastapi_instrumentator import Instrumentator

app = FastAPI()

# Leemos una variable de entorno para simular la configuración de entorno más adelante
ENVIRONMENT = os.getenv("APP_ENV", "local")

# Expone el endpoint /metrics con métricas HTTP para Prometheus
Instrumentator().instrument(app).expose(app)


@app.get("/")
def read_root():
    return {
        "status": "online",
        "message": "¡Hola desde nuestro pod en Kubernetes!",
        "version": "v2",
        "environment": ENVIRONMENT,
    }


@app.get("/healthz")
def health_check():
    return {"status": "healthy"}