# TICKET #10

## JIRA Ticket: PLAT-110 — Observabilidad personalizada (exponer /metrics en FastAPI + ServiceMonitor para Prometheus)

+ Visibilidad del clúster: Explorar dashboards preconfigurados de nodos, pods y workloads en Grafana.   
+ Métricas de aplicación: Exponer un endpoint /metrics en order-service (o un ServiceMonitor) para que Prometheus raspee las métricas del servicio.
+ Alertas y reglas: Revisar o definir reglas de alerta con PrometheusRule. 


## Paso 1: Añadir el repositorio y preparar monitoring

+ Para empezar el Ticket 10 de observabilidad en tu clúster Kind (k8s-calico), lo estándar es desplegar kube-prometheus-stack mediante Helm en un namespace dedicado (como monitoring), verificar que los pods de Prometheus y Grafana suben limpios, y acceder a Grafana con port-forward

+ Registra el repositorio oficial de prometheus-community, actualiza los índices y crea el namespace monitoring:
```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
kubectl create namespace monitoring
```

## Paso 2: instalar kube-prometheus-stack adaptado a Kind

+ En un clúster local Kind (3 nodos), conviene desactivar Alertmanager si no lo vas a usar aún y limitar retención/recursos para no saturar la memoria de WSL2. Guarda un archivo values-kind.yaml o lanza la instalación directa:
```bash
helm install kube-stack prometheus-community/kube-prometheus-stack \
  -n monitoring \
  --set alertmanager.enabled=false \
  --set prometheus.prometheusSpec.retention=2h \
  --wait --timeout 5m
```

+ Comprobamos los pods funcionando:
```bash
![alt text](image.png)
```

## Paso 3: entrar a Grafana

+ Entramos con el usuario admin y el password lo conseguimos con el siguiente comando:
```bash
kubectl get secret -n monitoring kube-stack-grafana \
  -o jsonpath="{.data.admin-password}" | base64 --decode ; echo
kubectl port-forward -n monitoring svc/kube-stack-grafana 3000:80
```

![](grafana.png)  
![](grafana2.png)  

## Paso 4: crear y ver métricas

![](explore.png)  

![](metrics.png)  
![](metrics2.png)  

+ Para conectar las métricas de order-service a Prometheus y crear una regla de alerta en tu clúster con kube-prometheus-stack, necesitas tres piezas: que order-service exponga /metrics en su Service (puerto 8000), un recurso ServiceMonitor para que Prometheus Operator lo raspee, y un PrometheusRule que evalúe la condición de alerta.

+ La idea general es esta: Prometheus ya está dentro de tu clúster recogiendo datos. Para vigilar order-service y crear una alerta, solo hay dos caminos: vigilarlo desde fuera (sin tocar tu código Python, mirando si el pod/servicio está vivo) o añadir un endpoint /metrics dentro de tu app FastAPI si el ticket te pide métricas propias de la aplicación.

+ Retocamos nuestra app:
```bash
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
```
> docker build -t order-service:v3 .  

+ Vemos la imagen:
```bash
docker images order-service

IMAGE                ID             DISK USAGE   CONTENT SIZE   EXTRA
order-service:test   8f72dded07d6        247MB         58.6MB        
order-service:v3     05cab7621352        248MB         58.8MB        
```

+ Desplegamos el nuevo deployment con la nueva version de la app:
```bash
kubectl get deploy -n monitoring
NAME            READY   UP-TO-DATE   AVAILABLE   AGE
order-service   2/2     2            2           11s

kubectl get pods -n monitoring
NAME                             READY   STATUS    RESTARTS   AGE
order-service-6754d75f8c-7bvcd   1/1     Running   0          16s
order-service-6754d75f8c-tqrnp   1/1     Running   0          16s
```

+ Creamos un servicemonitor:
```YAML
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: order-service-monitor
  namespace: monitoring
  labels:
    release: kube-stack
spec:
  namespaceSelector:
    matchNames:
      - monitoring
  selector:
    matchLabels:
      app.kubernetes.io/name: order-service
  endpoints:
    - port: http
      path: /metrics
      interval: 15s
```

+ Creamos una regla de prometheus:
```YAML
apiVersion: monitoring.coreos.com/v1
kind: PrometheusRule
metadata:
  name: order-service-alerts
  namespace: monitoring
  labels:
    release: kube-stack
spec:
  groups:
    - name: order-service.rules
      rules:
        - alert: OrderServiceDown
          expr: up{namespace="monitoring", job="order-service-monitor"} == 0
          for: 1m
          labels:
            severity: warning
          annotations:
            summary: "order-service no responde al scraping de Prometheus"
            description: "El target de order-service en ops-t9-orders lleva más de 1 minuto con up == 0."
```

+ Exponemos el servicio:
```bash

kubectl expose deployment order-service -n monitoring --name=order-service --port=8000 --target-port=8000 --protocol=TCP
service/order-service exposed

kubectl get svc order-service -n monitoring
NAME            TYPE        CLUSTER-IP      EXTERNAL-IP   PORT(S)    AGE
order-service   ClusterIP   10.96.140.195   <none>        8000/TCP   7s

kubectl get endpoints order-service -n monitoring
NAME            ENDPOINTS                                 AGE
order-service   192.168.106.233:8000,192.168.41.84:8000   50s
```

![](grafana-rule.png)  
![](grafana-rule2.png)  
![](grafana-rule3.png)  


## Resumen

+ **Instrumentación en FastAPI:** Añadiste prometheus-fastapi-instrumentator a main.py (Instrumentator().instrument(app).expose(app)) y reconstruiste/cargaste la imagen order-service:v3 en Kind para exponer /metrics.

+ **Exposición y scraping:** Creaste el Service order-service en monitoring, nombraste su puerto http (8000) y alineaste ServiceMonitor (namespaceSelector y selector) para que Prometheus recolectara las métricas y mostrara up == 1.