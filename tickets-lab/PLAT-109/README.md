# TICKET #9

## JIRA Ticket: PLAT-109 — Despliegue avanzado con Helm, sub-chart Redis y hooks

+ **Ticket JIRA:** PLAT-109 — Empaquetar y desplegar order-service con un chart propio de Helm, incluyendo Redis como sub-chart (dependencia) y un hook de Helm (pre-install / post-install) para validar o preparar el entorno antes/después del despliegue.

+ **Por qué se usa esto en empresa:** en vez de mantener decenas de YAML sueltos copiados y pegados por entorno, Helm trata tu aplicación y sus dependencias como un paquete versionado (release) configurable mediante values.yaml. Un sub-chart (como Redis) permite gestionar su instalación y configuración desde las dependencias del chart principal, y un hook ejecuta un Job o pod en un momento concreto del ciclo de vida del release (por ejemplo, comprobar conectividad con Redis antes de dar por bueno el despliegue).

![](helm.png)  

## Paso 1: creamos estructura del chart HELM

+ **Crea el esqueleto del chart:** Ejecuta helm create order-service-chart (en una carpeta dedicada a este ticket, por ejemplo PLAT-109) para generar Chart.yaml, values.yaml y la carpeta templates/.
```bash
helm create order-service-chart
Creating order-service-chart

ls -l order-service-chart/
total 20
-rw-r--r-- 1 miguel miguel 1155 Dec 14 22:43 Chart.yaml
drwxr-xr-x 2 miguel miguel 4096 Dec 14 22:43 charts
drwxr-xr-x 3 miguel miguel 4096 Dec 14 22:43 templates
-rw-r--r-- 1 miguel miguel 5265 Dec 14 22:43 values.yaml
```

## Paso 2: creamos las dependencias en Chart.yaml

+ **Chart.yaml:** es la "ficha de identidad" del paquete. Indica cómo se llama el chart (order-service), su versión y qué dependencias externas necesita (el sub-chart de Redis).
+ **Define la dependencia del sub-chart de Redis en Chart.yaml:**
En Chart.yaml se declara el bloque dependencies: apuntando al chart oficial de Redis (por ejemplo en [https://charts.bitnami.com/bitnami](https://charts.bitnami.com/bitnami) o el repositorio que uses) y se actualiza con helm dependency update (o helm dependency build).
```YAML
apiVersion: v2
name: order-service
description: Helm chart para order-service (FastAPI) con sub-chart de Redis
type: application
version: 0.1.0
appVersion: "v2"

dependencies:
  - name: redis
    version: "20.6.2"
    repository: "https://charts.bitnami.com/bitnami"
    condition: redis.enabled
```
> apiVersion: v2: formato moderno de Helm 3 que soporta dependencies:.  
> version vs appVersion: version es la versión del chart/paquete Helm (0.1.0); appVersion es la versión de la aplicación desplegada (v2).  
> condition: redis.enabled: enlaza la activación del sub-chart con la clave redis.enabled de values.yaml. (Nota: las versiones de charts en repositorios como Bitnami evolucionan con el tiempo; si al descargar dependencias te indica que esa versión concreta no está disponible en el índice actual del repo, consulta las versiones disponibles con helm search repo bitnami/redis --versions y ajusta version:.)  

## Paso 3: Configuración base de values.yaml para order-service y Redis

+ **values.yaml:** es el archivo de configuración por defecto. Define qué valores se inyectan en las plantillas de Kubernetes (réplicas, imagen, variables de entorno, recursos) y permite ajustar opciones sin tocar las plantillas.
+ values.yaml alineado con el despliegue actual (order-service:test, imagePullPolicy: Never, usuario 10001, puerto 8000, /healthz, requests/limits):
```YAML
replicaCount: 2

image:
  repository: order-service
  tag: test
  pullPolicy: Never

service:
  type: ClusterIP
  port: 8000

securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  runAsGroup: 10001
  allowPrivilegeEscalation: false

env:
  APP_ENV: "staging"
  REDIS_HOST: "order-service-redis-master"
  REDIS_PORT: "6379"

resources:
  requests:
    cpu: "100m"
    memory: "128Mi"
  limits:
    cpu: "500m"
    memory: "256Mi"

probes:
  path: /healthz
  port: 8000

redis:
  enabled: true
  architecture: standalone
  auth:
    enabled: false
  master:
    persistence:
      enabled: false
```
> image.pullPolicy: Never: mantiene tu comportamiento en Kind para usar la imagen cargada localmente sin intentar ir a Internet.  
> redis.auth.enabled: false y redis.master.persistence.enabled: false: en un laboratorio local en Kind evita pedir contraseñas complejas o crear PersistentVolumeClaims extra si no quieres añadir más almacenamiento en este paso; en producción se habilitan ambos.  

## Paso 4: validar los manifiestos

+ **Qué es Redis y qué hace aquí:** Redis es una base de datos/almacén en memoria ultrarrápido (clave-valor) que en una empresa se usa mucho como caché o almacén temporal de datos/sesiones para que order-service responda más rápido o no tenga que consultar siempre un sistema más lento. Incluirlo como sub-chart significa que Helm despliega Redis junto con tu aplicación como parte del mismo paquete.

+ Añadir el repositorio de Bitnami y actualizar dependencias:
```bash
# Añadir el repositorio de Bitnami y actualizar dependencias
helm repo update
Hang tight while we grab the latest from your chart repositories...
...Successfully got an update from the "aws-ebs-csi-driver" chart repository
...Successfully got an update from the "ingress-nginx" chart repository
...Successfully got an update from the "external-secrets" chart repository
...Successfully got an update from the "prometheus-community" chart repository
...Successfully got an update from the "bitnami" chart repository
Update Complete. ⎈Happy Helming!⎈

# actualiza índices
helm dependency build
Hang tight while we grab the latest from your chart repositories...
...Successfully got an update from the "ingress-nginx" chart repository
...Successfully got an update from the "external-secrets" chart repository
...Successfully got an update from the "aws-ebs-csi-driver" chart repository
...Successfully got an update from the "prometheus-community" chart repository
...Successfully got an update from the "bitnami" chart repository
Update Complete. ⎈Happy Helming!⎈
Saving 1 charts

# listado de dependencias
helm dependency list
NAME    VERSION REPOSITORY                              STATUS
redis   20.6.2  https://charts.bitnami.com/bitnami      ok    

# validar sintaxis y valores del chart
helm lint .
==> Linting .
[INFO] Chart.yaml: icon is recommended

1 chart(s) linted, 0 chart(s) failed

# comprobar los manifiestros generados con helm template
helm template order-release .
```
> Ejecuta helm template order-release . para inspeccionar el YAML final que se generaría tanto para order-service como para el sub-chart de Redis. Verification: Ves los manifiestos renderizados sin errores de plantilla y con los valores de values.yaml aplicados.  

## Paso 5: añadir un hook 

+ Un hook en Helm es un manifiesto de Kubernetes (normalmente un Job) marcado con anotaciones helm.sh/hook. Con post-install, Helm crea y espera a que termine ese Job después de que los recursos principales (Deployment, Service, sub-chart de Redis) se hayan creado.
    - helm.sh/hook: post-install: indica que el Job corre tras la instalación inicial.
    - helm.sh/hook-delete-policy: hook-succeeded: borra automáticamente el pod/job del hook si sale bien (0), evitando dejar jobs terminados acumulándose tras cada instalación.

+ Crear templates/post-install-hook.yaml:
```YAML
apiVersion: batch/v1
kind: Job
metadata:
  name: {{ .Release.Name }}-post-install
  annotations:
    "helm.sh/hook": post-install
    "helm.sh/hook-delete-policy": hook-succeeded
spec:
  template:
    spec:
      restartPolicy: Never
      containers:
        - name: smoke-check
          image: curlimages/curl:8.10.1
          command:
            - sh
            - -c
            - |
              set -e
              curl -sf http://order-service:{{ .Values.service.port }}{{ .Values.probes.path }} > /dev/null
              echo "Healthcheck OK"
```

+ Verificamos que sigue todo funcionando:
```bash
helm lint .
==> Linting .
[INFO] Chart.yaml: icon is recommended

1 chart(s) linted, 0 chart(s) failed

helm template order-release .
---
# Source: order-service/charts/redis/templates/networkpolicy.yaml
kind: NetworkPolicy
apiVersion: networking.k8s.io/v1
....
```

+ Creamos un nuevo namespace y desplegamos el chart Helm:
```bash
kubectl create namespace ops-t9-orders 
namespace/ops-t9-orders created

helm install order-release . -n ops-t9-orders.
```

+ Verificar pods, servicios y estado del release en ops-t9-orders:
```bash
helm status order-release -n ops-t9-orders
NAME: order-release
LAST DEPLOYED: Tue Dec 15 00:06:40 2026
NAMESPACE: ops-t9-orders
STATUS: deployed
REVISION: 2

kubectl get pods,svc -n ops-t9-orders -o wide
NAME                                           READY   STATUS    RESTARTS   AGE
order-release-order-service-6767d8b5bb-pqmwh   1/1     Running   0          41s
order-release-order-service-6767d8b5bb-tn5ds   1/1     Running   0          41s

NAME                                  TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)    AGE
service/order-release-order-service   ClusterIP   10.96.227.214   <none>        8000/TCP   3m5s
```

## Paso 6: probar el servicio

+ Abrir port-forward hacia order-release-order-service
```bash
kubectl port-forward svc/order-release-order-service -n ops-t9-orders 8080:8000
Forwarding from 127.0.0.1:8080 -> 8000
Forwarding from [::1]:8080 -> 8000
Handling connection for 8080
Handling connection for 8080

http://localhost:8080/
{
  "status": "online",
  "message": "¡Hola desde nuestro pod en Kubernetes!",
  "version": "v2",
  "environment": "local"
}

curl -i http://127.0.0.1:8080/healthz
HTTP/1.1 200 OK
date: Mon, 14 Dec 2026 23:12:27 GMT
server: uvicorn
content-length: 20
content-type: application/json
```

## Paso 7: limpiar recursos

+ Limpiamos todos los recursos:
```bash
# Desinstalar el release order-release en ops-t9-orders
helm uninstall order-release -n ops-t9-orders
release "order-release" uninstalled

# Eliminar el namespace ops-t9-orders
kubectl delete namespace ops-t9-orders 
namespace "ops-t9-orders" deleted
```

## Resumen

+ **Estructurar el chart:** Configuraste Chart.yaml con la identidad del paquete (apiVersion: v2) y declaraste Redis como sub-chart condicional (condition: redis.enabled), descargando la dependencia con helm dependency build.

+ **Parametrizar y depurar plantillas:** Completaste values.yaml (serviceAccount, ingress, httpRoute, autoscaling) para resolver errores de tipo nil pointer hasta pasar helm lint . y helm template.

+ **Automatizar verificación post-despliegue:** Creaste un hook post-install (Job) apuntando al Service real (order-release-order-service:8000) con limpieza automática mediante helm.sh/hook-delete-policy: hook-succeeded.

+ **Aislar fallos y desplegar:** Desactivaste Redis temporalmente (redis.enabled: false) para desbloquear un ImagePullBackOff en el entorno local Kind, desplegando order-release en ops-t9-orders y verificando /healthz mediante port-forward.

+ **Gestionar ciclo de vida y limpieza:** Probaste actualizaciones con helm upgrade --set replicaCount=1 (pasando de revisión 1 a 2), revisaste el historial con helm history y eliminaste tanto el release (helm uninstall) como el namespace (kubectl delete namespace).