# KUBERNETES

![Kubernetes](https://img.shields.io/badge/Kubernetes-v1.30-326CE5?style=for-the-badge&logo=kubernetes&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Helm](https://img.shields.io/badge/Helm-0F1689?style=for-the-badge&logo=helm&logoColor=white)
![ArgoCD](https://img.shields.io/badge/ArgoCD-GitOps-EF7B4D?style=for-the-badge&logo=argo&logoColor=white)
![Prometheus](https://img.shields.io/badge/Prometheus-E6522C?style=for-the-badge&logo=prometheus&logoColor=white)
![Grafana](https://img.shields.io/badge/Grafana-F46800?style=for-the-badge&logo=grafana&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Dependabot](https://img.shields.io/badge/Dependabot-enabled-025E8C?style=for-the-badge&logo=dependabot&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

![](./images/diagrama.png)  

## Table of contents

- [FASE 0: Crear Cluster Kubernetes con Kind](#fase-0-crear-cluster-kubernetes-con-kind)
- [FASE 1: El Contenedor Base Docker](#fase-1-el-contenedor-base-docker)
- [FASE 2: Manifiestos Nativos de K8s](#fase-2-manifiestos-nativos-de-k8s)
- [FASE 3: Acceso Externo Ingress](#fase-3-acceso-externo-ingress)
- [FASE 4: Plantillas y Empaquetado Helm](#fase-4-plantillas-y-empaquetado-helm)
- [FASE 5: Automatizacion CI/CD con GitHub Actions y ArgoCD](#fase-5-automatizacion-cicd-con-github-actions-y-argocd)
- [FASE 6: Observabilidad Prometheus y Grafana](#fase-6-observabilidad-prometheus-y-grafana)
- [Author](#author)

## FASE 0: Crear Cluster Kubernetes con Kind

+ Fichero `kind-cluster.yaml`:
```YAML
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: k8s-cluster
nodes:
  - role: control-plane
  - role: worker
  - role: worker
```

+ Levantamos el cluster:
```bash
kind create cluster --config kind-cluster.yaml
Creating cluster "k8s-cluster" ...
 ✓ Ensuring node image (kindest/node:v1.30.0) 🖼 
 ✓ Preparing nodes 📦 📦 📦  
 ✓ Writing configuration 📜 
 ✓ Starting control-plane 🕹️ 
 ✓ Installing CNI 🔌 
 ✓ Installing StorageClass 💾 
 ✓ Joining worker nodes 🚜 
Set kubectl context to "kind-k8s-cluster"
You can now use your cluster with:

kubectl cluster-info --context kind-k8s-cluster
Kubernetes control plane is running at https://127.0.0.1:34623
CoreDNS is running at https://127.0.0.1:34623/api/v1/namespaces/kube-system/services/kube-dns:dns/proxy

To further debug and diagnose cluster problems, use 'kubectl cluster-info dump'.
```

+ Vemos nuestros nodos:
```bash
kubectl get nodes
NAME                        STATUS   ROLES           AGE    VERSION
k8s-cluster-control-plane   Ready    control-plane   103s   v1.30.0
k8s-cluster-worker          Ready    <none>          83s    v1.30.0
k8s-cluster-worker2         Ready    <none>          82s    v1.30.0
```

![](./images/cluster.png)  

## FASE 1: El Contenedor Base Docker 
+ Crearemos una aplicación web ultrasencilla (en Python o Node.js), escribiremos su Dockerfile, la empaquetaremos y la probaremos localmente.

**Paso 1: El código de la aplicación (Python / FastAPI)**
+ El manifiesto de dependencias `requirements.txt`:
    - **Es la lista exacta de librerías externas** (con versiones fijadas mediante ==) que necesita Python para ejecutar tu aplicación. En entornos profesionales nunca dejes versiones abiertas; fijarlas garantiza que la imagen que construyas hoy se comporte exactamente igual dentro de seis meses.
    - **fastapi:** Framework web moderno para construir APIs rápidas en Python.
    - **uvicorn:** El servidor web ASGI que recibe las peticiones HTTP de la red y se las entrega a FastAPI. FastAPI define las rutas, pero uvicorn es el motor que escucha en el puerto.
```bash
fastapi==0.110.0
uvicorn==0.28.0
```
> Uvicorn: Es el programa que está escuchando en el puerto 8000 (la puerta del local). Cuando alguien escribe http://localhost:8000 en su navegador, Uvicorn recibe esa petición de red en bruto, la traduce a un idioma que Python entiende y se la entrega a FastAPI. Sin Uvicorn, tu código Python no sabría escuchar tráfico de internet.  
> FastAPI: Es la herramienta que te permite escribir las reglas de tu aplicación de forma sencilla. Cuando Uvicorn le trae una petición, FastAPI mira la ruta: "¿Pide /? Preparo el mensaje de bienvenida. ¿Pide /healthz? Respondo que estoy sano". Luego le devuelve el plato (el JSON) a Uvicorn para que se lo entregue al cliente.  

+ app python `main.py`:
    - **ENVIRONMENT = os.getenv("APP_ENV", "local"):** Lee la variable de entorno APP_ENV del sistema operativo del contenedor. Si no existe, usa "local" por defecto. Principio clave (12-Factor App): la configuración vive fuera del código. En las fases de Kubernetes y Helm inyectaremos esta variable sin tocar una sola línea de Python.
    - **@app.get("/"):** Endpoint principal que devuelve un diccionario Python, el cual FastAPI serializa automáticamente a formato JSON.
    - **@app.get("/healthz"):** Endpoint de salud (health check). En Kubernetes, el kubelet interrogará esta ruta periódicamente; si deja de responder 200 OK, Kubernetes asumirá que la app se colgó y reiniciará el contenedor automáticamente.
```bash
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
        "environment": ENVIRONMENT
    }

@app.get("/healthz")
def health_check():
    return {"status": "healthy"}
```

**Paso 2: Escribir el Dockerfile**
+ `Dockerfile`:
```bash
# Utiliza una imagen base ligera de Python (python:3.11-slim).
FROM python:3.11-slim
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
```
> requirements.txt antes que main.py: Docker construye la imagen capa por capa y guarda cada paso en caché. Como tu código (main.py) cambia mucho más a menudo que tus librerías (requirements.txt), al poner COPY main.py . al final evitas reinstalar paquetes con pip cada vez que modificas una línea de código.  
> --no-cache-dir en pip: Evita que pip guarde archivos temporales de descarga dentro de la imagen, reduciendo su peso final.  
> CMD ["uvicorn", ...] (formato JSON/exec): Es la forma profesional. Ejecuta uvicorn directamente como PID 1 dentro del contenedor, permitiendo que reciba señales del sistema operativo (como SIGTERM cuando Kubernetes apaga un Pod) para cerrar conexiones ordenadamente sin esperar un cierre forzoso.  

+ Compilamos la imagen: 
```
docker build -t mi-app:v1 .
[+] Building 1.2s (10/10) FINISHED                                                                           docker:default
 => [internal] load build definition from Dockerfile                                                                   0.0s
 => => transferring dockerfile: 625B                                                                                   0.0s
 => [internal] load metadata for docker.io/library/python:3.11-slim                                                    0.6s
 => [internal] load .dockerignore                                                                                      0.0s
 => => transferring context: 2B                                                                                        0.0s
 => [1/5] FROM docker.io/library/python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a  0.1s
 => => resolve docker.io/library/python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a  0.1s
 => [internal] load build context                                                                                      0.0s
 => => transferring context: 64B                                                                                       0.0s
 => CACHED [2/5] WORKDIR /app                                                                                          0.0s
 => CACHED [3/5] COPY requirements.txt .                                                                               0.0s
 => CACHED [4/5] RUN pip install --no-cache-dir -r requirements.txt                                                    0.0s
 => CACHED [5/5] COPY main.py .                                                                                        0.0s
 => exporting to image                                                                                                 0.2s
 => => exporting layers                                                                                                0.0s
 => => exporting manifest sha256:5f485c4ea788c0c4ea6fdcfa54ab545832c1bfdbdf9d2dcca88a67f37f0a001e                      0.0s
 => => exporting config sha256:de78344107e0dfe85d28473eea26aaa95d711ba6554a918dc5223a3f74b9f912                        0.0s
 => => exporting attestation manifest sha256:a65f6ae951e046e7b156adc980f53bca052c70dcca77f1e75b36d3a1d96d456a          0.0s
 => => exporting manifest list sha256:ec4167a2b40ff3b9375e2045f6db241ead2bc6775a5272569c4f1d81dddc8033                 0.0s
 => => naming to docker.io/library/mi-app:v1                                                                           0.0s
 => => unpacking to docker.io/library/mi-app:v1                                                                        0.0s
```
> Usuario no-root: Por defecto, el contenedor corre como root. En producción se crea un usuario sin privilegios (USER appuser) para mitigar riesgos si alguien vulnera la aplicación.  
> Archivo .dockerignore: Fíjate en la línea [internal] load .dockerignore de tu terminal. Crear un .dockerignore (con .git, __pycache__, .env) evita enviar archivos basura o secretos al contexto de compilación.  

+ Levantamos el contenedor mapeando el puerto 8000: `docker run -d -p 8000:8000 --name app-test mi-app:v1`
> EXPOSE vs -p: EXPOSE 8000 en el Dockerfile es solo documentación; el mapeo real de red lo hiciste al ejecutar -p 8000:8000 (puerto de tu máquina : puerto interno del contenedor).

![](./images/dockerfile.png)  

## FASE 2: Manifiestos Nativos de K8s 
+ Traduciremos esa app a Kubernetes usando solo YAML puros: un Deployment (para los pods y réplicas) y un Service (ClusterIP/NodePort) para que se comuniquen.

+ En Kubernetes no lanzamos contenedores sueltos: creamos un **Deployment** (que gestiona réplicas y auto-recuperación) y un **Service** (que les da una IP y nombre DNS estable).
**
+ Componentes Kubernetes:**
![](./images/kubernetes.png)  
    - **Control Plane (k8s-cluster-control-plane):** Es el cerebro. Aquí no corren tus aplicaciones; aquí vive la API que recibe tus comandos kubectl, la base de datos del clúster (etcd) y el vigilante que comprueba que lo que tú pediste coincide con la realidad.
    - **Worker Nodes (k8s-cluster-worker y worker2):** Son los músculos (los servidores donde realmente corren tus contenedores).
    - **Pod:** Es la unidad mínima de Kubernetes. Nunca despliegas un contenedor suelto; Kubernetes envuelve tu contenedor dentro de una "cápsula" llamada Pod que le da una IP interna propia. Regla de oro: Los Pods son mortales; si un Pod muere, nace otro nuevo con una IP diferente.
    - **ReplicaSet y Deployment:** Como los Pods son mortales, necesitas alguien que los vigile. El Deployment es el jefe: tú le dices "quiero 2 copias de mi app" y él crea un ReplicaSet para garantizar que siempre haya 2 Pods vivos. Si borras uno, crea otro al instante. Además, gestiona las actualizaciones sin caída de servicio.
    - **Service:** Como los Pods mueren y cambian de IP constantemente, nadie debería conectarse directamente a la IP de un Pod. El Service actúa como una recepción con un número de teléfono fijo (una IP y un nombre DNS internos que nunca cambian) y reparte las llamadas entre los Pods que estén sanos en ese momento.

+ **Services**: Un Service puede exponerse de tres formas principales según quién necesite conectarse:
![](./images/services.png)  
    - **ClusterIP (por defecto):**
        + *Quién puede acceder:* Solo otros Pods dentro del clúster.
        + *Cómo funciona:* Crea una IP virtual interna invisible desde internet.
        + *Cuándo se usa en la vida real:* Bases de datos, backends o APIs internas que no deben exponerse directamente al exterior.
    - **NodePort:**
        + *Quién puede acceder:* Cualquiera que llegue a la IP física de los nodos.
        + *Cómo funciona:* Abre un puerto fijo (`entre 30000 y 32767`) en todos los Worker Nodes y redirige ese tráfico al Service.
        + *Cuándo se usa en la vida real:* Pruebas locales o entornos sin nube pública. En producción no se da a usuarios finales (miweb.com:31450 es poco profesional).
    - **LoadBalancer:**
        + *Quién puede acceder:* Usuarios externos desde internet.
        + *Cómo funciona:* Pide al proveedor cloud (AWS, Azure, GCP) que cree un balanceador de carga externo real con una IP pública y lo conecte al clúster.
        + *Cuándo se usa en la vida real:* Para exponer un servicio directamente a internet en la nube (aunque para webs HTTP/HTTPS se prefiere Ingress.


+ Como mi-app:v1 solo existe en tu Docker local y no en Docker Hub, el clúster local no podrá descargarla de internet. Cárgala manualmente según tu herramienta:
    - Si usas Minikube: `minikube image load mi-app:v1 / minikube image load mi-app:v1 --name k8s-cluster`
    - Si usas Kind: `kind load docker-image mi-app:v1 / kind load docker-image mi-app:v1 --name k8s-cluster`

+ k8s/deployment.yaml:
```YAML
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mi-app-deployment
  labels:
    app: mi-app
spec:
  replicas: 2 # Levantaremos 2 copias exactas de tu app para alta disponibilidad
  selector:
    matchLabels:
      app: mi-app # El Deployment vigilará todos los Pods que tengan esta etiqueta
  template:
    metadata:
      labels:
        app: mi-app # Etiqueta que se asigna a cada Pod creado
    spec:
      containers:
        - name: mi-app-container
          image: mi-app:v1
          imagePullPolicy: Never # Obliga a K8s a usar la imagen local cargada en el nodo
          ports:
            - containerPort: 8000
          env:
            - name: APP_ENV
              value: "kubernetes-nativo" # Sobrescribimos el "local" de main.py
          livenessProbe:
            httpGet:
              path: /healthz
              port: 8000
            initialDelaySeconds: 5
            periodSeconds: 10
```

+ **Diferencia entre livenessProbe y readinessProbe:** En Kubernetes existen dos médicos distintos vigilando cada Pod. Confundirlos es uno de los fallos más habituales en entornos reales:
    - **livenessProbe (¿Sigues vivo?):**
        + *Qué detecta:* Si la aplicación se ha colgado, entró en un bucle infinito o se quedó congelada.
        + *Qué hace K8s si falla:* Mata y reinicia el contenedor (verías subir el contador RESTARTS en kubectl get pods).
        + *Ejemplo real:* Un bloqueo en Python que impide responder peticiones.
    - **readinessProbe (¿Estás listo para trabajar?):**
        + *Qué detecta:* Si la aplicación está arrancando, cargando datos en memoria o temporalmente saturada.
        + *Qué hace K8s si falla:* Lo saca del Service (deja de enviarle tráfico de usuarios), pero NO lo reinicia. Cuando vuelve a responder 200 OK, lo vuelve a meter en el balanceo.
        + *Ejemplo real:* Una app Java que tarda 40 segundos en arrancar o perdió conexión temporal con la base de datos.

+ k8s/service.yaml:
```YAML
apiVersion: v1
kind: Service
metadata:
  name: mi-app-service
spec:
  type: ClusterIP # IP interna accesible solo dentro del clúster
  selector:
    app: mi-app # Enruta el tráfico hacia cualquier Pod con esta etiqueta
  ports:
    - protocol: TCP
      port: 80         # Puerto por el que escucha el Service dentro del clúster
      targetPort: 8000 # Puerto del contenedor al que reenvía el tráfico
```


+ Aplica ambos manifiestos:
```bash
kubectl apply -f k8s/
deployment.apps/mi-app-deployment created
service/mi-app-service created
```

+ Comprobamos que los 2 Pods están corriendo (Running) y el Service tiene asignada una IP interna:
```bash
kubectl get deployments,replicasets,pods,svc
NAME                                READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/mi-app-deployment   2/2     2            2           4m50s

NAME                                         DESIRED   CURRENT   READY   AGE
replicaset.apps/mi-app-deployment-c66c55cf   2         2         2       4m50s

NAME                                   READY   STATUS    RESTARTS   AGE
pod/mi-app-deployment-c66c55cf-tnctj   1/1     Running   0          11s
pod/mi-app-deployment-c66c55cf-zmqq8   1/1     Running   0          11s

NAME                     TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)   AGE
service/kubernetes       ClusterIP   10.96.0.1       <none>        443/TCP   59m
service/mi-app-service   ClusterIP   10.96.219.146   <none>        80/TCP    11s
```

+ Abre un túnel temporal desde tu máquina hacia el Service (no hacia un Pod individual, sino hacia el balanceador del Service):
```bash
kubectl port-forward svc/mi-app-service 8080:80
Forwarding from 127.0.0.1:8080 -> 8000
Forwarding from [::1]:8080 -> 8000
Handling connection for 8080
Handling connection for 8080
Handling connection for 8080
Handling connection for 8080
```
> Imagina que una petición HTTP entra a tu clúster buscando tu aplicación. Este es el recorrido exacto usando los datos reales de tu terminal:  
    - port: 80 (La recepción del Service): Es el puerto donde escucha el Service (10.96.219.146:80). Cualquier otro servicio dentro del clúster (como un frontend o un Ingress) llamará a http://mi-app-service:80 (o simplemente http://mi-app-service, ya que 80 es el puerto HTTP estándar).  
    - targetPort: 8000 (El desvío hacia el Pod): Cuando la petición golpea el puerto 80 del Service, este traduce el puerto y reenvía el paquete al puerto 8000 de uno de los Pods seleccionados (spqtn o zjb22). Regla crítica: targetPort debe coincidir exactamente con el puerto real donde escucha uvicorn dentro del contenedor.  
    - containerPort: 8000 (La etiqueta informativa del Deployment): Se declara dentro del deployment.yaml. Técnicamente es informativo (documenta para otros ingenieros y herramientas qué puerto abre el contenedor), pero no bloquea ni abre puertos por sí solo. Lo que manda de verdad es --port 8000 en tu Dockerfile.  

> Resumen en una frase: El cliente llama al port del Service (80), el Service redirige al targetPort del Pod (8000), y containerPort (8000) documenta en el Deployment que ese contenedor escucha ahí.

+ En otra pestaña de tu terminal, ejecuta curl http://localhost:8080 varias veces. Deberías ver "environment": "kubernetes-nativo":
```bash
curl http://localhost:8080
{"status":"online","message":"¡Hola desde nuestro pod en Kubernetes!","environment":"kubernetes-nativo"}
```

+ Si borramos un pod, vemos que gracias al deployment con sus dos replicas, se vuelve a recrear un pod nuevo hasta obtener de nuevo dos replicas running:
```bash
kubectl delete pod <nombre-del-pod>
kubectl delete pod mi-app-deployment-c66c55cf-zmqq8
pod "mi-app-deployment-c66c55cf-zmqq8" deleted from default namespace
NAME                               READY   STATUS    RESTARTS   AGE
mi-app-deployment-c66c55cf-spqtn   1/1     Running   0          5s
mi-app-deployment-c66c55cf-zmqq8   1/1     Running   0          2m31s
mi-app-deployment-c66c55cf-zmqq8   1/1     Terminating   0          3m7s
mi-app-deployment-c66c55cf-zjb22   0/1     Pending       0          0s
mi-app-deployment-c66c55cf-zjb22   0/1     Pending       0          0s
mi-app-deployment-c66c55cf-zjb22   0/1     ContainerCreating   0          0s
mi-app-deployment-c66c55cf-zmqq8   0/1     Terminating         0          3m8s
mi-app-deployment-c66c55cf-zmqq8   0/1     Terminating         0          3m9s
mi-app-deployment-c66c55cf-zmqq8   0/1     Terminating         0          3m9s
mi-app-deployment-c66c55cf-zmqq8   0/1     Terminating         0          3m9s
mi-app-deployment-c66c55cf-zjb22   1/1     Running             0          2s

kubectl get pods
NAME                               READY   STATUS    RESTARTS   AGE
mi-app-deployment-c66c55cf-spqtn   1/1     Running   0          64s
mi-app-deployment-c66c55cf-zjb22   1/1     Running   0          23s
```

## FASE 3: Acceso Externo Ingress
+ Añadiremos un Ingress Controller local para mapear un dominio falso (ej: mi-app.local) hacia nuestro servicio, entendiendo cómo funciona el enrutamiento y los mapeos de puertos.

+ Hasta ahora tuviste que usar `kubectl port-forward` (un túnel manual de desarrollo) porque `mi-app-service es de tipo ClusterIP`. En producción jamás se usa `port-forward`.

+ **¿Qué es un Ingress y por qué lo necesitamos?** Si tuvieras 20 microservicios y usaras 20 LoadBalancer, pagarías 20 IPs públicas y balanceadores en la nube. Ingress resuelve esto actuando como un recepcionista inteligente (Reverse Proxy) en la frontera del clúster:
    - **Ingress Controller (El motor):** Es un software real (normalmente **NGINX o Traefik**) que corre dentro de un Pod del clúster y recibe todo el tráfico HTTP/HTTPS externo. *Nota importante:* Un clúster limpio de Kind o Minikube no trae un Ingress Controller instalado por defecto; hay que instalarlo.
    - **Recurso Ingress (Las reglas de tráfico):** Es un archivo YAML donde escribes las reglas de enrutamiento basadas en dominio o ruta URL. Por ejemplo: *"Si la petición viene buscando mi-app.local, envíala a mi-app-service en el puerto 80".*


+ **Verificar si tu clúster Kind tiene puertos mapeados:** Como estás usando Kind, tus nodos de Kubernetes son en realidad contenedores Docker corriendo en tu PC. Para que tu navegador (mi-app.local) llegue al Ingress Controller dentro de Kind, el nodo control-plane de Kind debe tener mapeados los puertos 80 y 443 hacia tu máquina anfitriona.
```bash
docker ps --filter "name=k8s-cluster-control-plane"
CONTAINER ID   IMAGE                  COMMAND                  CREATED       STATUS       PORTS                       NAMES
fc44c538cc17   kindest/node:v1.30.0   "/usr/local/bin/entr…"   2 hours ago   Up 2 hours   127.0.0.1:34623->6443/tcp   k8s-cluster-control-plane
```
> Si ves 0.0.0.0:80->80/tcp, 0.0.0.0:443->443/tcp: Tu kind-cluster.yaml ya venía preparado para Ingress.    
> Si NO ves los puertos 80 y 443 mapeados: Tendremos que recrear el clúster en 30 segundos añadiendo extraPortMappings a tu kind-cluster.yaml.  

+ Recreamos el nuevo cluster con los puertos mapeados:
```YAML
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: k8s-cluster
nodes:
- role: control-plane
  kubeadmConfigPatches:
  - |
    kind: InitConfiguration
    nodeRegistration:
      kubeletExtraArgs:
        node-labels: "ingress-ready=true"
  extraPortMappings:
  - containerPort: 80
    hostPort: 80
    protocol: TCP
  - containerPort: 443
    hostPort: 443
    protocol: TCP
- role: worker
- role: worker
```
> kubeadm: Es la herramienta oficial de Kubernetes que inicializa y configura cada nodo del clúster por debajo cuando ejecutas kind create cluster.  
> kubeadmConfigPatches (etiqueta ingress-ready=true): Le avisa al Ingress Controller de NGINX en qué nodo debe instalarse para recibir el tráfico de la puerta.  
> extraPortMappings: Abre los puertos 80 y 443 en tu máquina y los conecta directamente con ese nodo.  
> node-labels: "ingress-ready=true": Le pega una etiqueta física al nodo control-plane diciendo "este nodo tiene los puertos 80 y 443 abiertos al exterior". El manifiesto de NGINX para Kind tiene una regla interna (nodeSelector) que le obliga a instalarse únicamente en nodos que tengan esa etiqueta exacta. Sin esa etiqueta, NGINX se quedaría en estado Pending sin saber dónde arrancar.  

+ Ahora sí tenemos los puertos mapeados:
```bash
docker ps --filter "name=k8s-cluster-control-plane"
CONTAINER ID   IMAGE                  COMMAND                  CREATED         STATUS         PORTS                                                                 NAMES
788bb2daafde   kindest/node:v1.30.0   "/usr/local/bin/entr…"   2 minutes ago   Up 2 minutes   0.0.0.0:80->80/tcp, 0.0.0.0:443->443/tcp, 127.0.0.1:44703->6443/tcp   k8s-cluster-control-plane
```

+ **Instalamos el Ingress Controller (NGINX):**  
`kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/main/deploy/static/provider/kind/deploy.yaml`


+ Espera a que el Pod del controlador esté completamente listo (Running y 1/1):
```bash
kubectl wait --namespace ingress-nginx \
  --for=condition=ready pod \
  --selector=app.kubernetes.io/component=controller \
  --timeout=90s
pod/ingress-nginx-controller-6c6fdf7d88-cfbqh condition met

kubectl get pods -n ingress-nginx 
NAME                                        READY   STATUS    RESTARTS   AGE
ingress-nginx-controller-6c6fdf7d88-cfbqh   1/1     Running   0          3m27s
```
> Cuando instalas algo en Kubernetes (kubectl apply), la orden es asíncrona: Kubernetes te responde al segundo diciendo "recibido", pero por detrás tarda 30 o 60 segundos en descargar la imagen de NGINX y arrancar el Pod.  
> kubectl wait: Pausa tu terminal hasta que se cumpla una condición.  
> --namespace ingress-nginx: Busca dentro de la carpeta lógica (namespace) donde se instaló NGINX.  
> --for=condition=ready pod: Espera hasta que el Pod pase sus sondas de salud (Ready 1/1).  
> --selector=app.kubernetes.io/component=controller: Filtra solo el Pod del controlador (ignorando los Jobs temporales de instalación).  
> --timeout=90s: Si en 90 segundos no arranca, aborta con error en lugar de quedarse colgado para siempre.  
> condition met: Significa que el Pod arrancó a tiempo y ya está listo.  

+ Creamos el manifiesto `ingress.yaml`:
```YAML
apiVersion: networking.k8s.io/v1 # API oficial de networking para Ingress
kind: Ingress
metadata:
  name: mi-app-ingress
spec:
  ingressClassName: nginx        # Indica qué Ingress Controller debe leer esta regla
  rules:
    - host: mi-app.local         # El dominio virtual que interceptará NGINX
      http:
        paths:
          - path: /              # Cualquier ruta que empiece por /
            pathType: Prefix
            backend:             # A dónde enviar el tráfico cuando coincida el dominio
              service:
                name: mi-app-service # Nombre exacto de tu Service ClusterIP
                port:
                  number: 80         # El 'port' expuesto por tu Service
```

+ Aplicamos el Ingress:
```bash
kubectl apply -f k8s/ingress.yaml
ingress.networking.k8s.io/mi-app-ingress created
```

+ **Añade el dominio falso a tu sistema operativo:** Como mi-app.local no existe en internet, dile a tu equipo (en tu terminal WSL/Linux o en C:\Windows\System32\drivers\etc\hosts si pruebas desde el navegador de Windows) que mi-app.local apunta a 127.0.0.1:
```bash
echo "127.0.0.1 mi-app.local" | sudo tee -a /etc/hosts
```

+ Revisamos que, para que funcionen las peticiones, el ingress haya sido asignado correctamente en el nodo Control plane:
```bash
kubectl get pod -n ingress-nginx -o wide
NAME                                        READY   STATUS    RESTARTS   AGE   IP           NODE                        NOMINATED NODE   READINESS GATES
ingress-nginx-controller-657d7fbc7f-srdhm   1/1     Running   0          32s   10.244.0.5   k8s-cluster-control-plane   <none>           <none>
```

+ Comprobamos:
```bash
curl -i http://mi-app.local
HTTP/1.1 200 OK
Date: Wed, 02 Dec 2026 01:28:17 GMT
Content-Type: application/json
Content-Length: 105
Connection: keep-alive
{"status":"online","message":"¡Hola desde nuestro pod en Kubernetes!","environment":"kubernetes-nativo"}

curl  http://mi-app.local
{"status":"online","message":"¡Hola desde nuestro pod en Kubernetes!","environment":"kubernetes-nativo"}
```

### Si no funcionase bien la asignacion del ingress al control plane tenemos que hacer los siguientes comandos:
```bash
# Vemos que tenemos asignado el Ingress a un nodo Worker
kubectl get pod -n ingress-nginx -o wide
NAME                                        READY   STATUS    RESTARTS   AGE   IP           NODE                  NOMINATED NODE   READINESS GATES
ingress-nginx-controller-6c6fdf7d88-cfbqh   1/1     Running   0          12m   10.244.2.5   k8s-cluster-worker2   <none>           <none>

# Etiqueta el nodo control-plane
kubectl label nodes k8s-cluster-control-plane ingress-ready=true --overwrite
node/k8s-cluster-control-plane not labeled

# Verifica las etiquetas de tus nodos con:
## Asegúrate de que solo k8s-cluster-control-plane tenga ingress-ready=true y ninguno de los workers la tenga
kubectl get nodes --show-labels
NAME                        STATUS   ROLES           AGE   VERSION   LABELS
k8s-cluster-control-plane   Ready    control-plane   31m   v1.30.0   beta.kubernetes.io/arch=amd64,beta.kubernetes.io/os=linux,ingress-ready=true,kubernetes.io/arch=amd64,kubernetes.io/hostname=k8s-cluster-control-plane,kubernetes.io/os=linux,node-role.kubernetes.io/control-plane=,node.kubernetes.io/exclude-from-external-load-balancers=
k8s-cluster-worker          Ready    <none>          31m   v1.30.0   beta.kubernetes.io/arch=amd64,beta.kubernetes.io/os=linux,kubernetes.io/arch=amd64,kubernetes.io/hostname=k8s-cluster-worker,kubernetes.io/os=linux
k8s-cluster-worker2         Ready    <none>          31m   v1.30.0   beta.kubernetes.io/arch=amd64,beta.kubernetes.io/os=linux,kubernetes.io/arch=amd64,kubernetes.io/hostname=k8s-cluster-worker2,kubernetes.io/os=linux

# Fuerza a NGINX a ejecutarse únicamente en el nodo etiquetado
kubectl patch deployment ingress-nginx-controller -n ingress-nginx -p '{"spec":{"template":{"spec":{"nodeSelector":{"ingress-ready":"true"}}}}}'
deployment.apps/ingress-nginx-controller patched

# Comprobamos que ahora sí está bien asignado a Control Plane
kubectl get pod -n ingress-nginx -o wide
NAME                                        READY   STATUS    RESTARTS   AGE   IP           NODE                        NOMINATED NODE   READINESS GATES
ingress-nginx-controller-657d7fbc7f-srdhm   1/1     Running   0          32s   10.244.0.5   k8s-cluster-control-plane   <none>           <none>
```
> kubectl get nodes --show-labels: Muestra todos los nodos del clúster junto con sus etiquetas (key=value). En Kubernetes, las etiquetas son el sistema nervioso central: todo se conecta mediante etiquetas (Services con Pods, Deployments con Pods, y Pods con Nodos).  
> kubectl patch deployment ...: En lugar de descargar el YAML gigante de NGINX, editarlo a mano y volver a aplicarlo, kubectl patch inyecta quirúrgicamente un trozo de configuración JSON dentro de un objeto que ya existe en el clúster.  


## FASE 4: Plantillas y Empaquetado Helm
+ Convertiremos nuestros YAML puros en un Chart de Helm. Parametrizar los valores (values.yaml) para simular entornos de "Desarrollo" y "Producción".

+ En un entorno profesional nunca despliegas la misma configuración en Desarrollo (1 réplica, dominio dev.mi-app.local, APP_ENV=dev) que en Producción (3 réplicas, dominio prod.mi-app.local, APP_ENV=prod). Mantener carpetas duplicadas con cientos de líneas de YAML sería un infierno de errores humanos.

+ Helm es el gestor de paquetes de Kubernetes (como apt en Ubuntu o npm en Node.js). Separa la estructura de Kubernetes (Templates) de los datos cambiantes (Values):
![](./images/helm.png)  
> sudo snap install helm --classic // helm --version

+ Ahora crea la carpeta del Chart dentro de k8s-lab: `mkdir -p mi-app-chart/templates`
  - **Chart.yaml:** La tarjeta de identidad del paquete (nombre, versión del chart, versión de la app).
  - **values.yaml:** El archivo con los valores por defecto (el "formulario" de variables).
  - **templates/:** Carpeta donde van tus YAML de Kubernetes, pero con huecos dinámicos {{ .Values.algo }} en lugar de textos fijos.


+ Crear Chart.yaml:
```YAML
apiVersion: v2
name: mi-app
description: Chart de Helm para desplegar nuestra API FastAPI en Kubernetes
type: application
version: 0.1.0        # Versión de este paquete de Helm
appVersion: "v1"      # Versión de tu aplicación Docker
```

+ Crear values.yaml (Valores por defecto):
```YAML
replicaCount: 1

image:
  repository: mi-app
  tag: v1
  pullPolicy: Never

appEnv: "helm-default"

service:
  type: ClusterIP
  port: 80
  targetPort: 8000

ingress:
  enabled: true
  className: nginx
  host: mi-app.local
```

+ **Convertir tus YAML en Plantillas (templates/)**: reemplazamos los valores fijos por variables que leen de `values.yaml`. El objeto `.Release.Name` es automático y toma el nombre que le pongas al instalar el Chart.
  - `templates/deployment.yaml`:
  ```YAML
  apiVersion: apps/v1
  kind: Deployment
  metadata:
    name: {{ .Release.Name }}-deployment
    labels:
      app: {{ .Release.Name }}
  spec:
    replicas: {{ .Values.replicaCount }}
    selector:
      matchLabels:
        app: {{ .Release.Name }}
    template:
      metadata:
        labels:
          app: {{ .Release.Name }}
      spec:
        containers:
          - name: mi-app-container
            image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
            imagePullPolicy: {{ .Values.image.pullPolicy }}
            ports:
              - containerPort: {{ .Values.service.targetPort }}
            env:
              - name: APP_ENV
                value: {{ .Values.appEnv | quote }}
            livenessProbe:
              httpGet:
                path: /healthz
                port: {{ .Values.service.targetPort }}
              initialDelaySeconds: 5
              periodSeconds: 10
  ```

  - `templates/service.yaml`:
  ```YAML
  apiVersion: v1
  kind: Service
  metadata:
    name: {{ .Release.Name }}-service
  spec:
    type: {{ .Values.service.type }}
    selector:
      app: {{ .Release.Name }}
    ports:
      - protocol: TCP
        port: {{ .Values.service.port }}
        targetPort: {{ .Values.service.targetPort }}
  ```

  - `templates/ingress.yaml`:
  ```YAML
  {{- if .Values.ingress.enabled }}
  apiVersion: networking.k8s.io/v1
  kind: Ingress
  metadata:
    name: {{ .Release.Name }}-ingress
  spec:
    ingressClassName: {{ .Values.ingress.className }}
    rules:
      - host: {{ .Values.ingress.host }}
        http:
          paths:
            - path: /
              pathType: Prefix
              backend:
                service:
                  name: {{ .Release.Name }}-service
                  port:
                    number: {{ .Values.service.port }}
  {{- end }}
  ```
  > En `{{- if .Values.ingress.enabled }} ... {{- end }}`. Si un día despliegas un servicio interno sin Ingress, solo pones `enabled: false` y Helm omite este archivo por completo


+ **Simular Entornos de Desarrollo y Producción**: Crea dos archivos pequeños fuera de la carpeta mi-app-chart/ para sobrescribir solo lo que cambia en cada entorno:
  - values-dev.yaml:
  ```YAML
  replicaCount: 1
  appEnv: "desarrollo"
  ingress:
    host: dev.mi-app.local
  ```


  - values-prod.yaml:
  ```YAML
  replicaCount: 3
  appEnv: "produccion"
  ingress:
    host: prod.mi-app.local
  ```

### Despliegue HELM dev y prod

+ Verifica la sintaxis y mira cómo Helm rellena las plantillas sin tocar el clúster (--dry-run):
```bash
helm template mi-app-dev ./mi-app-chart -f values-dev.yaml

---
# Source: mi-app/templates/service.yaml
apiVersion: v1
kind: Service
metadata:
  name: mi-app-dev-service
spec:
  type: ClusterIP
  selector:
    app: mi-app-dev
  ports:
    - protocol: TCP
      port: 80
      targetPort: 8000
---
# Source: mi-app/templates/deployment.yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: mi-app-dev-deployment
  labels:
    app: mi-app-dev
spec:
  replicas: 1
  selector:
    matchLabels:
      app: mi-app-dev
  template:
    metadata:
      labels:
        app: mi-app-dev
    spec:
      containers:
        - name: mi-app-container
          image: "mi-app:v1"
          imagePullPolicy: Never
          ports:
            - containerPort: 8000
          env:
            - name: APP_ENV
              value: "desarrollo"
          livenessProbe:
            httpGet:
              path: /healthz
              port: 8000
            initialDelaySeconds: 5
            periodSeconds: 10
---
# Source: mi-app/templates/ingress.yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: mi-app-dev-ingress
spec:
  ingressClassName: nginx
  rules:
    - host: dev.mi-app.local
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: mi-app-dev-service
                port:
                  number: 80
```
> El YAML puro generado con replicas: 1 y host: dev.mi-app.local

+ Despliega AMBOS entornos simultáneamente en el mismo clúster:
```bash
helm install mi-app-dev ./mi-app-chart -f values-dev.yaml
NAME: mi-app-dev
LAST DEPLOYED: Thu Dec  3 23:03:26 2026
NAMESPACE: default
STATUS: deployed
REVISION: 1
TEST SUITE: None

helm install mi-app-prod ./mi-app-chart -f values-prod.yaml
NAME: mi-app-prod
LAST DEPLOYED: Thu Dec  3 23:03:35 2026
NAMESPACE: default
STATUS: deployed
REVISION: 1
TEST SUITE: None
```

+ Comprueba los despliegues de Helm y los Pods creados:
```bash
helm list
NAME            NAMESPACE       REVISION        UPDATED                                 STATUS     CHART           APP VERSION
mi-app-dev      default         1               2026-12-03 23:03:26.759367755 +0100 CET deployed   mi-app-0.1.0    v1         
mi-app-prod     default         1               2026-12-03 23:03:35.491448896 +0100 CET deployed   mi-app-0.1.0    v1      

kubectl get pods,ingress
NAME                                          READY   STATUS    RESTARTS   AGE
pod/mi-app-dev-deployment-687587946-k7dcm     1/1     Running   0          80s
pod/mi-app-prod-deployment-5c9d66b577-28jwc   1/1     Running   0          72s
pod/mi-app-prod-deployment-5c9d66b577-lmctt   1/1     Running   0          72s
pod/mi-app-prod-deployment-5c9d66b577-v7nsx   1/1     Running   0          72s

NAME                                            CLASS   HOSTS               ADDRESS     PORTS   AGE
ingress.networking.k8s.io/mi-app-dev-ingress    nginx   dev.mi-app.local    localhost   80      80s
ingress.networking.k8s.io/mi-app-prod-ingress   nginx   prod.mi-app.local   localhost   80      72s
```
> 1 Pod para mi-app-dev y 3 Pods para mi-app-prod, cada uno con su propio Ingress.

+ Añade ambos dominios a /etc/hosts y pruébalos con curl:
```bash
echo "127.0.0.1 dev.mi-app.local prod.mi-app.local" | sudo tee -a /etc/hosts

curl http://dev.mi-app.local
online","message":"¡Hola desde nuestro pod en Kubernetes!","environment":"desarrollo"}

curl http://prod.mi-app.local
online","message":"¡Hola desde nuestro pod en Kubernetes!","environment":"produccion"}
```

![](./images/helm2.png)  
![](./images/helm3.png)  
![](./images/helm4.png)  

+ **Inspeccionar el historial:** Cada vez que instalas o actualizas un release, Helm guarda una "foto" numerada (Revisión 1, Revisión 2, etc.) dentro de un Secret de Kubernetes:
```bash
helm history mi-app-prod
REVISION        UPDATED                         STATUS          CHART           APP VERSIONDESCRIPTION     
1               Thu Dec  3 23:03:35 2026        deployed        mi-app-0.1.0    v1         Install complete
```

+ **Actualizar sin caída de servicio (helm upgrade):** Imagina que en producción aumenta el tráfico y necesitas escalar de 3 a 5 réplicas, o cambiar una variable sin borrar nada. En lugar de editar Pods a mano, actualizas el release de Helm:
```bash
helm upgrade mi-app-prod ./mi-app-chart -f values-prod.yaml --set replicaCount=5
Release "mi-app-prod" has been upgraded. Happy Helming!
NAME: mi-app-prod
LAST DEPLOYED: Thu Dec  3 23:15:25 2026
NAMESPACE: default
STATUS: deployed
REVISION: 2
TEST SUITE: None

k8s-lab  ❯ kubectl get pods
NAME                                      READY   STATUS    RESTARTS   AGE
mi-app-dev-deployment-687587946-k7dcm     1/1     Running   0          12m
mi-app-prod-deployment-5c9d66b577-28jwc   1/1     Running   0          11m
mi-app-prod-deployment-5c9d66b577-hcqh2   1/1     Running   0          6s
mi-app-prod-deployment-5c9d66b577-lmctt   1/1     Running   0          11m
mi-app-prod-deployment-5c9d66b577-tk4xd   1/1     Running   0          6s
mi-app-prod-deployment-5c9d66b577-v7nsx   1/1     Running   0          11m

helm history mi-app-prod
REVISION        UPDATED                         STATUS          CHART           APP VERSIONDESCRIPTION     
1               Thu Dec  3 23:03:35 2026        superseded      mi-app-0.1.0    v1         Install complete
2               Thu Dec  3 23:15:25 2026        deployed        mi-app-0.1.0    v1         Upgrade complete
```
> Calcula la diferencia entre la Revisión 1 y la nueva configuración, aplica solo el cambio necesario en el Deployment y crea la Revisión 2.

+ **Volver atrás ante un fallo (helm rollback):** Imagina que subes una versión nueva (v2) a producción y empieza a dar errores 500. En lugar de entrar en pánico buscando qué archivos cambiaron, ejecutas:
```bash
helm rollback mi-app-prod 1
Rollback was a success! Happy Helming!

k8s-lab  ❯ kubectl get pods
NAME                                      READY   STATUS    RESTARTS   AGE
mi-app-dev-deployment-687587946-k7dcm     1/1     Running   0          14m
mi-app-prod-deployment-5c9d66b577-28jwc   1/1     Running   0          14m
mi-app-prod-deployment-5c9d66b577-lmctt   1/1     Running   0          14m
mi-app-prod-deployment-5c9d66b577-tk4xd   1/1     Running   0          2m17s

k8s-lab  ❯ helm history mi-app-prod
REVISION        UPDATED                         STATUS          CHART           APP VERSIONDESCRIPTION     
1               Thu Dec  3 23:03:35 2026        superseded      mi-app-0.1.0    v1         Install complete
2               Thu Dec  3 23:15:25 2026        superseded      mi-app-0.1.0    v1         Upgrade complete
3               Thu Dec  3 23:17:37 2026        deployed        mi-app-0.1.0    v1         Rollback to 1   
```
> Toma la fotografía exacta de la Revisión 1 (3 réplicas, imagen v1, valores originales) y la vuelve a aplicar creando una Revisión 3 limpia. En cuestión de segundos producción vuelve a estar estable.

+ **Desinstalar limpiamente (helm uninstall):** A diferencia de kubectl delete donde puedes dejarte un Service o un Ingress huérfano olvidado, helm uninstall <nombre-release> elimina todos los recursos asociados a ese despliegue de un solo golpe.
```bash
helm uninstall mi-app-dev
helm uninstall mi-app-prod
```

## FASE 5: Automatizacion CI/CD con GitHub Actions y ArgoCD
+ En el mundo real, un ingeniero DevOps nunca ejecuta docker build ni helm upgrade desde su portátil hacia producción. Si te vas de vacaciones o tu portátil se rompe, nadie sabría qué versión exacta está desplegada.

+ Aquí entran dos conceptos fundamentales que te van a preguntar en cualquier entrevista: CI (Integración Continua) y CD / GitOps (Entrega Continua).
  - **CI (GitHub Actions):** Cada vez que haces git push de un cambio en main.py, un servidor automático en la nube compila la imagen Docker, pasa los tests y la sube a un registro (como Docker Hub o GitHub Container Registry) con una nueva etiqueta (v2).
  - **CD / GitOps (ArgoCD):** En lugar de que GitHub Actions tenga las contraseñas de tu clúster Kubernetes para "empujar" cambios desde fuera (modelo Push, más inseguro), instalamos ArgoCD dentro de tu clúster (modelo Pull). ArgoCD vigila tu repositorio Git 24/7; en cuanto detecta que cambiaste tag: v1 por tag: v2 en values-prod.yaml, ArgoCD descarga el cambio y actualiza tu Helm Chart automáticamente.

+ **Construir el Pipeline de CI (.github/workflows/ci-cd.yaml):** 
```YAML
.github/workflows/ci-cd.yaml

name: Pipeline CI/CD - Build & Update GitOps

# Cuándo se dispara este pipeline: cada vez que subimos código a la rama main
on:
  push:
    branches: [ "main" ]
    paths:
      - 'main.py'
      - 'requirements.txt'
      - 'Dockerfile'

jobs:
  build-and-push:
    runs-on: ubuntu-latest # Máquina virtual limpia donde corre el proceso
    steps:
      # 1. Descarga tu código del repositorio
      - name: Checkout del código
        uses: actions/checkout@v4

      # 2. Genera una etiqueta única basada en el hash del commit (ej: sha-a1b2c3d)
      - name: Generar tag de versión
        id: vars
        run: echo "TAG=v1.${GITHUB_RUN_NUMBER}" >> $GITHUB_OUTPUT

      # 3. Construye la imagen Docker (aquí se subiría a Docker Hub en producción)
      - name: Build de la imagen Docker
        run: |
          docker build -t mi-app:${{ steps.vars.outputs.TAG }} .
          echo "Imagen mi-app:${{ steps.vars.outputs.TAG }} construida con éxito"

      # 4. Actualiza la versión en el Chart de Helm (Disparador GitOps)
      - name: Actualizar tag en values-prod.yaml
        run: |
          sed -i "s/tag: .*/tag: ${{ steps.vars.outputs.TAG }}/g" values-prod.yaml
          echo "Archivo values-prod.yaml actualizado para ArgoCD"
```
> paths: Si solo editas un README, el pipeline no gasta tiempo compilando Docker. Además, en lugar de sobrescribir siempre v1 o latest, se usa ${{ steps.vars.outputs.TAG }} para que cada versión sea inmutable y rastreable.


+ **Instalar ArgoCD en tu Clúster Local (El Motor GitOps):** Ahora vamos a instalar ArgoCD en tu clúster Kind para que ver cómo funciona un controlador GitOps real.
```bash
# Crea un namespace dedicado y descarga los manifiestos oficiales de ArgoCD:
kubectl create namespace argocd
kubectl apply -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/stable/manifests/install.yaml

# Espera a que los Pods de ArgoCD estén listos (Running):
## Tarda entre 1 y 2 minutos porque instala el servidor web, el controlador de aplicaciones y Redis
kubectl wait --namespace argocd \
     --for=condition=ready pod \
     --selector=app.kubernetes.io/part-of=argocd \
     --timeout=180s

# Obtén la contraseña inicial de administrador que genera ArgoCD:
## usuario: admin
kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath="{.data.password}" | base64 -d; echo

# Accede a la interfaz visual de ArgoCD en tu navegador:
## Abre un túnel temporal hacia el servidor de ArgoCD:
kubectl port-forward svc/argocd-server -n argocd 8081:443
```
> Vemos que está vacío porque no hemos conectado aun nuestro Helm con el repo git  
![](./images/argocd.png)  

+ **Simula el paso de CI (Nueva versión v2 de tu app):**
```bash
# Edita main.py y añade un campo "version": "v2" en el JSON que devuelve @app.get("/").
## Compila mi-app:v2 y cárgala en Kind:
docker build -t mi-app:v2 .
kind load docker-image mi-app:v2 --name k8s-cluster

# Simula el despliegue en Desarrollo primero (como haría el pipeline): Actualiza el archivo values-dev.yaml añadiendo:
image:
  tag: v2

# aplica el cambio solo en Dev (dejando Prod intacto en v1):
helm upgrade mi-app-dev ./mi-app-chart -f values-dev.yaml

# curl -i http://dev.mi-app.local
{"status":"online","message":"¡Hola desde nuestro pod en Kubernetes!","version":"v2","environment":"desarrollo"

## Si falla, reiniciar deployment: kubectl rollout restart deployment mi-app-dev-deployment
```

+ **Conectar Helm con repo GIT**: 
```YAML
argocd-app-prod.yaml

apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: mi-app-prod-gitops
  namespace: argocd               # SIEMPRE debe crearse dentro del namespace argocd
spec:
  project: default
  source:
    repoURL: https://github.com/mamoros-dev/k8s-lab.git # URL de tu repositorio GitHub
    targetRevision: main          # Rama que ArgoCD vigilará 24/7
    path: k8s-lab/mi-app-chart    # Carpeta donde vive tu Chart de Helm
    helm:
      valueFiles:
        - ../values-prod.yaml     # Qué archivo de valores debe aplicar
  destination:
    server: https://kubernetes.default.svc # El clúster local donde corre ArgoCD
    namespace: default            # Namespace donde desplegará los Pods
  syncPolicy:
    automated:                    # Activa el piloto automático (Auto-Sync)
      prune: true                 # Si borras un recurso en Git, ArgoCD lo borra del clúster
      selfHeal: true              # Si alguien modifica algo a mano con kubectl, ArgoCD lo revierte a lo que dice Git
```
> selfHeal: true: Si un compañero entra al clúster a las 2 de la tarde y borra un Service o cambia las réplicas a mano con kubectl, ArgoCD detecta que el clúster ya no coincide con Git (OutOfSync) y en segundos lo restaura automáticamente al estado declarado en el repositorio.  

+ Subimos el código a Github y desplegamos argocd:
```bash
kubectl apply -f argocd-app-prod.yaml
application.argoproj.io/mi-app-prod-gitops created
```

+ ** kubectl rollout restart**: ¿Cómo reinicias una aplicación en Kubernetes sin que los usuarios sufran un corte de servicio?
  - nyecta una anotación de fecha/hora: Cuando ejecutas kubectl rollout restart deployment mi-app-dev-deployment, Kubernetes añade una etiqueta oculta en la plantilla del Pod con la hora exacta (kubectl.kubernetes.io/restartedAt: "2026-12-04T00:34:00Z").
  - Engaña al controlador de cambios: Como la plantilla del Pod cambió (tiene una anotación nueva), Kubernetes cree que hay una versión nueva y activa una estrategia llamada Rolling Update (actualización gradual).
  - El baile del reemplazo sin caída:
    + Primero crea un Pod nuevo con la imagen v2 cargada.
    + Espera a que ese Pod nuevo pase su sonda de salud (/healthz) y esté Ready 1/1.
    + Solo cuando el Pod nuevo ya está recibiendo tráfico del Service, Kubernetes manda la señal de apagado (SIGTERM) al Pod antiguo y lo elimina.
> Conclusión profesional: Nunca borres todos los Pods a la vez con kubectl delete pod --all en producción (provocarías caída total). Usa siempre kubectl rollout restart.  
```bash
kubectl get pods -n argocd
NAME                                                READY   STATUS             RESTARTS       AGE
argocd-application-controller-0                     1/1     Running            0              45m
argocd-applicationset-controller-6bf4f79b48-vpt55   0/1     CrashLoopBackOff   9 (4m1s ago)   45m
argocd-dex-server-7c6cd999b-2zrf7                   1/1     Running            0              45m
argocd-notifications-controller-6996657d7c-bwgd6    1/1     Running            0              45m
argocd-redis-7677869d6-vw55j                        1/1     Running            0              45m
argocd-repo-server-77f94cd5f6-km7vp                 1/1     Running            0              45m
argocd-server-5b5b845674-7pgps                      1/1     Running            0              45m

helm uninstall mi-app-prod
release "mi-app-prod" uninstalled
k8s-lab (main) ❯ kubectl get pods -n argocd
NAME                                                READY   STATUS    RESTARTS         AGE
argocd-application-controller-0                     1/1     Running   0                54m
argocd-applicationset-controller-6bf4f79b48-vpt55   1/1     Running   11 (5m48s ago)   54m
argocd-dex-server-7c6cd999b-2zrf7                   1/1     Running   0                54m
argocd-notifications-controller-6996657d7c-bwgd6    1/1     Running   0                54m
argocd-redis-7677869d6-vw55j                        1/1     Running   0                54m
argocd-repo-server-77f94cd5f6-km7vp                 1/1     Running   0                54m
argocd-server-5b5b845674-7pgps    
                  1/1     Running   0                54m
k8s-lab (main) ❯ kubectl get pods
NAME                                             READY   STATUS    RESTARTS   AGE
mi-app-dev-deployment-84c75b9849-p87j9           1/1     Running   0          36m
mi-app-prod-gitops-deployment-7b6d84b458-2wv85   1/1     Running   0          14m
mi-app-prod-gitops-deployment-7b6d84b458-g675f   1/1     Running   0          14m
mi-app-prod-gitops-deployment-7b6d84b458-qkqf5   1/1     Running   0          14m
```
> Si falla el despliegue es porque lo lanzamos manualmente el entorno prod. Al eliminarlo, argocd detecta nuestro repo y lo vuelvo a lanzar automatico y ahora sí saldrá bien sincronizado y activo.

![](./images/argocd-prod.png)  


## FASE 6: Observabilidad Prometheus y Grafana

+ En Kubernetes, la observabilidad estándar de la industria se apoya en dos herramientas:
  - **Prometheus (El recolector):** Es una base de datos de series temporales. Cada pocos segundos visita todos los componentes del clúster (nodos, Pods, Ingress) y recolecta métricas numéricas (CPU, RAM, tráfico de red, reinicios).
  - **Node Exporter y Kube-State-Metrics (Los sensores):**
    + **node-exporter:** Corre en cada nodo de Kind para medir la salud física del servidor (CPU, disco, red del host).
    + **kube-state-metrics:** Traduce el estado de la API de Kubernetes a métricas (ej. "¿cuántas réplicas desea el Deployment vs. cuántas están listas?").
  - **Grafana (El cuadro de mandos):** Se conecta a Prometheus y transforma esos millones de números en gráficas visuales, paneles de estado y alertas.

+ **Instalación del Stack completo con helm (kube-prometheus-stack)**:
```bash
# Añade el repositorio oficial de Prometheus a Helm y actualiza tu catálogo:
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update

# Crea un namespace dedicado monitoring e instala el stack:
kubectl create namespace monitoring
helm install prometheus prometheus-community/kube-prometheus-stack --namespace monitoring

# Verifica que todos los Pods de monitorización estén corriendo:
kubectl get pods -n monitoring
```

+ Entrar a grafana y ver el cluster en vivo:
```bash
# Obtén la contraseña de administrador de Grafana (el usuario es admin):
kubectl get secret --namespace monitoring prometheus-grafana -o jsonpath="{.data.admin-password}" | base64 -d; echo

# Abre un túnel hacia el Service de Grafana:
kubectl port-forward svc/prometheus-grafana -n monitoring 3000:80
```
> Busca y abre el dashboard Kubernetes / Compute Resources / Namespace (Pods) (o busca default en el filtro de Namespace arriba).  

+ Ver métricas de prueba en grafana:
```bash
# Con Grafana abierto en el dashboard de Pods del namespace default, abre una terminal y genera algo de tráfico continuo contra tu aplicación de producción:
while true; do curl -s http://prod.mi-app.local > /dev/null; sleep 0.2; done

# Mira en Grafana cómo suben las gráficas de CPU Usage, Memory Usage y Network I/O exactamente en tus 3 Pods de mi-app-prod-deployment.

# Cómo ver los logs de tu aplicación desde terminal (el tercer pilar de la observabilidad): Métricas (Prometheus) + Dashboards (Grafana) + Logs:
kubectl logs -l app=mi-app-prod --tail=20 -f
INFO:     10.244.0.5:35366 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35320 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35380 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37248 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37262 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37270 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37280 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37294 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37298 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37302 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37318 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37332 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37342 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:45966 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35388 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35402 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35410 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35366 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35418 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35424 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:35410 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:45968 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:59294 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:59308 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:45978 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:59320 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:59326 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:59332 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.1.1:50618 - "GET /healthz HTTP/1.1" 200 OK
INFO:     10.244.0.5:59338 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.2.1:49402 - "GET /healthz HTTP/1.1" 200 OK
INFO:     10.244.0.5:45982 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:37318 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:45986 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:45966 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:45992 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:45998 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:59294 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:59350 - "GET / HTTP/1.1" 200 OK
INFO:     10.244.0.5:59364 - "GET / HTTP/1.1" 200 OK
failed to create fsnotify watcher: too many open filesfailed to create fsnotify watcher: too many open filesINFO:     10.244.0.5:36182 - "GET / HTTP/1.1" 200 OK
```
> Verás en tiempo real cada petición GET / HTTP/1.1 200 OK que uvicorn registró dentro de tus Pods.  
> `INFO: 10.244.0.5:35366 - "GET / HTTP/1.1" 200 OK:` ¿Quién es la IP 10.244.0.5? Es la IP interna del Pod ingress-nginx-controller que viste antes en k8s-cluster-control-plane. Demuestra que tus peticiones pasan por NGINX y llegan a tus Pods.  
> `INFO: 10.244.1.1:50618 - "GET /healthz HTTP/1.1" 200 OK y 10.244.2.1`: ¿Quiénes son .1.1 y .2.1? Son las IPs de tus dos Worker Nodes (worker y worker2). El agente kubelet de cada nodo llama cada 10 segundos a /healthz para verificar la livenessProbe que definiste en la Fase 2.  
> `failed to create fsnotify watcher: too many open files`: Un error clásico en entornos Kind sobre Linux/WSL. Como ejecutas 3 nodos de Kubernetes dentro de contenedores Docker en un mismo kernel anfitrión, todos comparten el límite de vigilantes de archivos abiertos (inotify) del sistema operativo. Ampliando los límites del kernel con sysctl: `sudo sysctl fs.inotify.max_user_watches=524288 / sudo sysctl fs.inotify.max_user_instances=512`  

+ El namespace monitoring:
  - **prometheus-prometheus-kube-prometheus-prometheus-0 (StatefulSet):** El motor de Prometheus. Se despliega como StatefulSet (no Deployment) porque guarda una base de datos de métricas en disco que debe sobrevivir si el Pod se reinicia.
  - **prometheus-prometheus-node-exporter (3 Pods - DaemonSet):** Fíjate en que hay exactamente 3 copias: una en control-plane, otra en worker y otra en worker2. Es un DaemonSet, un objeto de Kubernetes que garantiza que corra exactamente una copia en cada servidor físico del clúster para medir CPU, RAM y disco del host.
  - **prometheus-kube-state-metrics:** Escucha la API de Kubernetes y traduce estados (ej. Pods en CrashLoopBackOff, Deployments sin réplicas listas) a números que Prometheus pueda graficar.
  - **prometheus-kube-prometheus-operator:** El gestor inteligente que permite configurar Prometheus usando recursos nativos de Kubernetes (ServiceMonitor, PrometheusRule) en lugar de editar archivos de configuración gigantes a mano.
  - **prometheus-grafana:** El servidor visual que consulta los datos a Prometheus.  
```bash
kubectl get pods -n monitoringn filesk8s-lab (main) ❯ 
NAME                                                     READY   STATUS    RESTARTS   AGE
alertmanager-prometheus-kube-prometheus-alertmanager-0   2/2     Running   0          6m21s
prometheus-grafana-54c66d8889-kf646                      3/3     Running   0          6m31s
prometheus-kube-prometheus-operator-8648c4b74d-8w2mp     1/1     Running   0          6m31s
prometheus-kube-state-metrics-86b6cf8664-762bl           1/1     Running   0          6m31s
prometheus-prometheus-kube-prometheus-prometheus-0       2/2     Running   0          6m20s
prometheus-prometheus-node-exporter-2qf9s                1/1     Running   0          6m31s
prometheus-prometheus-node-exporter-wbzp2                1/1     Running   0          6m31s
prometheus-prometheus-node-exporter-zcj2j                1/1     Running   0          6m31s
```

![](./images/grafana.png)  

## Author

+ Miguel — [GitHub](https://github.com/mamoros-dev) · [LinkedIn](https://www.linkedin.com/in/miguel-amoros-moret/)