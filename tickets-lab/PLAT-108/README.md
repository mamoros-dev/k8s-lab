# TICKET #8

## JIRA Ticket: PLAT-108 —Pipeline CI en GitHub Actions (pytest + build de imagen Docker)

+ **Objetivo:** En producción nunca se construye ni publica una imagen Docker si los tests unitarios fallan ("fail fast"). Vas a estructurar tests reales para tu aplicación FastAPI (order-service) y configurar un workflow en .github/workflows/ci.yml que ejecute pytest primero y solo construya la imagen si los tests pasan.

![](diagrama.png)  


## Tests unitarios con pytest

+ **Dependencias (requirements.txt):** incluye FastAPI, Uvicorn y el cliente HTTP necesario para TestClient de FastAPI junto con pytest:
```bash
fastapi==0.115.0
uvicorn==0.30.6
pytest==8.3.3
httpx==0.27.2
```

+ **Tests unitarios (tests/test_main.py):** probamos los endpoints reales de la aplicación (/ y /healthz) sin necesidad de levantar un servidor externo ni un cluster Kubernetes:
    - from fastapi.testclient import TestClient: importa un cliente de pruebas de FastAPI que permite llamar a tus rutas HTTP en memoria sin tener que arrancar uvicorn en un puerto ni levantar un servidor real.
    - from app.main import app: importa la instancia app = FastAPI() desde el paquete app/main.py (por eso existe app/__init__.py y app/main.py está dentro de app/).
    - client = TestClient(app): crea el cliente de pruebas vinculado a tu aplicación.
    - def test_healthz():: pytest detecta automáticamente como test cualquier función cuyo nombre empiece por test_.
        + response = client.get("/healthz"): simula una petición GET a /healthz.
        + assert response.status_code == 200: verifica que el código HTTP sea 200 (OK); si no lo es, pytest marca el test como fallido.
        + assert response.json() == {"status": "healthy"}: verifica que el cuerpo JSON devuelto coincida exactamente con ese diccionario.
    - def test_read_root_default_env(monkeypatch):: usa monkeypatch (una utilidad integrada de pytest para modificar entornos o atributos de forma temporal y segura durante un test).
        + monkeypatch.delenv("APP_ENV", raising=False): borra temporalmente la variable de entorno APP_ENV durante este test (sin fallar si ya no existía) para probar el comportamiento por defecto.
        + response = client.get("/"): llama a la ruta raíz /.
        + assert response.status_code == 200: comprueba respuesta HTTP 200.
        + body = response.json() y los assert body[...] comprueban que el JSON contiene status y version esperados.
```bash
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_healthz():
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_read_root_default_env(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "online"
    assert body["version"] == "v2"
```
> TestClient ejecuta tu app FastAPI en memoria; si ENVIRONMENT se lee al importar el módulo app.main, podemos ajustar main.py para leer os.getenv("APP_ENV", "local") dentro de read_root() y así testear distintos entornos limpiamente con monkeypatch.setenv.)

## Paso 2: Workflow de GitHub Actions (.github/workflows/ci.yml)

![](cicd.png)  

+ Creamos `.github/workflows/ci.yml` separando la fase de test de la fase de construcción de imagen mediante needs: unit-tests (si unit-tests falla, build-image ni siquiera arranca):
```YAML
name: CI - Order Service

on:
  push:
    branches: ["main"]
    paths:
      - "tickets-lab/PLAT-108/**"
      - ".github/workflows/order-service-ci.yml"
  pull_request:
    branches: ["main"]
    paths:
      - "tickets-lab/PLAT-108/**"
      - ".github/workflows/order-service-ci.yml"

defaults:
  run:
    working-directory: tickets-lab/PLAT-108

jobs:
  unit-tests:
    name: Run Pytest Unit Tests
    runs-on: ubuntu-latest

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Set up Python 3.11
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: "pip"
          cache-dependency-path: tickets-lab/PLAT-108/requirements.txt

      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt

      - name: Run pytest
        run: PYTHONPATH=. pytest -v

  build-image:
    name: Build Docker Image
    runs-on: ubuntu-latest
    needs: unit-tests

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Build order-service Docker image
        run: docker build -t order-service:${{ github.sha }} -f Dockerfile .
```

## Paso 3: comprobación de tests con pytest

+ **pytest en local:** comprueba en tu máquina que las funciones y rutas de tu API FastAPI responden como esperas antes de hacer commit o push. La opción -v (verbose) muestra cada test por separado y si ha pasado (PASSED) o fallado (FAILED).
    - python3 -m venv .venv: una carpeta aislada .venv dentro de tu proyecto PLAT-108 con su propio enlace a python3, pip y una carpeta site-packages exclusiva para este proyecto.
    - Qué hace source .venv/bin/activate: cambia temporalmente tu sesión de terminal para que, cuando escribas python3, pip o pytest, Linux use los ejecutables y librerías de .venv y no los del sistema global.
    - Crear y activar un entorno virtual:
        + crea un entorno virtual con python3 -m venv .venv y actívalo con source .venv/bin/activate.
        + Verification: El prompt de tu terminal muestra (.venv) al inicio y which pytest apunta a .venv/bin/pytest.
    - Instalar las dependencias desde requirements.txt:
        + Con el entorno virtual activo, ejecuta pip install -r requirements.txt.
        + Verification: pip list muestra fastapi, pytest, httpx y uvicorn instalados sin errores.
    - Lanzar pytest -v con la raíz en PYTHONPATH:
        + Ejecuta PYTHONPATH=. pytest -v (pasar PYTHONPATH=. asegura que from app.main import app encuentre la carpeta app desde cualquier subdirectorio).
        + Verification: La salida muestra collected 2 items (o los tests que tengas) y ambos terminan en PASSED con 0 errors.
    > Cuando pones una variable antes de un comando en Linux (PYTHONPATH=. pytest -v), esa variable (PYTHONPATH=.) solo existe durante esa única ejecución (no se queda guardada ni en bash ni como variable persistente).  
    > ¿Qué es PYTHONPATH? es una variable de entorno que le dice a Python en qué carpetas adicionales debe buscar módulos cuando haces un import (como from app.main import app).  
    > ¿Por qué poner .? el punto (.) significa "la carpeta actual donde estoy parado" (PLAT-108). Así Python sabe que dentro de este directorio existe la carpeta app/ y puede importar app.main sin importar cómo invoque pytest.  
```BASH
(.venv) PLAT-108 (main) ❯ pip list
Package           Version
----------------- ----------
annotated-types   0.8.0
anyio             4.16.0
certifi           2026.11.20
click             8.5.1
fastapi           0.110.0
h11               0.16.0
httpcore          1.0.9
httpx             0.27.2
idna              3.22
iniconfig         2.3.1
packaging         26.4
pip               25.1.1
pluggy            1.7.0
pydantic          2.14.4
pydantic_core     2.50.5
pytest            8.3.3
sniffio           1.3.1
starlette         0.36.3
typing_extensions 4.16.0
typing-inspection 0.4.5
uvicorn           0.28.0
(.venv) PLAT-108 (main) ❯ PYTHONPATH=. pytest -v
=================================== test session starts ===================================
platform linux -- Python 3.14.4, pytest-8.3.3, pluggy-1.7.0 -- /home/miguel/projects/kubernetes/tickets-lab/PLAT-108/.venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/miguel/projects/kubernetes/tickets-lab/PLAT-108
plugins: anyio-4.16.0
collected 2 items                                                                         

tests/test_main.py::test_healthz PASSED                                             [ 50%]
tests/test_main.py::test_read_root_default_env PASSED                               [100%]
```
> collected 2 items: pytest encontró 2 funciones de prueba (test_healthz y test_read_root_default_env) en tests/test_main.py.  
> tests/test_main.py::test_healthz PASSED [ 50%]: el primer test pasó (el 50% de la suite).  
> tests/test_main.py::test_read_root_default_env PASSED [100%]: el segundo test pasó (el 100% de la suite).  

+ Si simulamos un fallo, por ejemplo poniendo CODE = 500, vemos como saldría el resultado:
```bash
PYTHONPATH=. pytest -v
=================================== test session starts ===================================
platform linux -- Python 3.14.4, pytest-8.3.3, pluggy-1.7.0 -- /home/miguel/projects/kubernetes/tickets-lab/PLAT-108/.venv/bin/python3
cachedir: .pytest_cache
rootdir: /home/miguel/projects/kubernetes/tickets-lab/PLAT-108
plugins: anyio-4.16.0
collected 2 items                                                                         

tests/test_main.py::test_healthz FAILED                                             [ 50%]
tests/test_main.py::test_read_root_default_env PASSED                               [100%]

======================================== FAILURES =========================================
______________________________________ test_healthz _______________________________________

    def test_healthz():
        response = client.get("/healthz")
>       assert response.status_code == 500
E       assert 200 == 500
E        +  where 200 = <Response [200 OK]>.status_code

tests/test_main.py:9: AssertionError

================================= short test summary info =================================
FAILED tests/test_main.py::test_healthz - assert 200 == 500
========================= 1 failed, 1 passed, 8 warnings in 0.27s =========================
```
## Paso 4: compración de test con github ci/cd

+ **ci.yml en GitHub Actions:** replica esa misma comprobación de forma automática en la nube cada vez que haces push o pull_request a main. Solo si el job de tests termina bien (needs: unit-tests), el siguiente job construye la imagen Docker (docker build).
    - **Disparador (on):** se activa en push y pull_request sobre la rama main. En un flujo de empresa, cada commit en una rama o PR lanza esta validación automática.
    - **Job unit-tests:** levanta un runner limpio (ubuntu-latest), descarga el código (actions/checkout@v4), instala Python (actions/setup-python@v5 con caché de pip), instala requirements.txt y corre PYTHONPATH=. pytest -v. Si un test falla, este job falla aquí mismo.
    - **Job build-image con needs:** unit-tests: solo se ejecuta si unit-tests termina en verde. Construye la imagen etiquetada con ${{ github.sha }} (el ID del commit actual).

![](pipeline-cicd.png)  

## Resumen

+ **Entorno virtual (.venv):** aislaste las dependencias de FastAPI y pytest en tu carpeta local para no mezclar paquetes con el Python global del sistema.

+ **Pruebas unitarias con pytest:** validamos tus endpoints (/healthz y /) con TestClient, comprobaste qué ocurre cuando un test falla (código de salida distinto de 0) y añadimos PYTHONPATH=. para que Python resolviera el paquete app sin importar desde dónde se lanzara.

+ **Ubicación del workflow en el repositorio:** al tener otros workflows en la raíz del repo (kubernetes/.github/workflows/), colocamos el workflow ahí apuntando a tickets-lab/PLAT-108 y filtrando cambios con paths: para no dispararlo en cada ticket ajeno.

+ **Ajuste del Dockerfile y contexto de build:** corregimos el duplicado de ruta en docker build y actualizamos COPY para copiar app/ al directorio de trabajo del contenedor (runtime), logrando que ambos jobs (unit-tests y build-image) quedaran en verde.

