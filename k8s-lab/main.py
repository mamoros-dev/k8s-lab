import os
from fastapi import FastAPI

app = FastAPI()

# Leemos una variable de entorno para simular la configuración de entorno más adelante
ENVIRONMENT = os.getenv("APP_ENV", "local")

@app.get("/")
def read_root():
    return {
        "status": "online",
        "message": "¡Hola desde nuestro pod en Kubernetes!",
        "version": "v2",
        "environment": ENVIRONMENT
    }

@app.get("/healthz")
def health_check():
    return {"status": "healthy"}