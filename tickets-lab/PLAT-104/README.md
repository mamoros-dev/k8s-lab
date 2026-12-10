# TICKET #4

## JIRA Ticket: PLAT-104 — Auto-escalado horizontal bajo carga (HPA + Metrics Server) para order-service

+ Tipo: Escalabilidad / Rendimiento
+ Prioridad: Alta
+ Entorno objetivo: Kind (k8s-cluster) / EKS


### Contexto de negocio y problema actual

+ Durante picos de pedidos, las réplicas fijas de order-service pueden saturarse si aumenta la carga de CPU, mientras que en horas valle mantener réplicas de más desperdicia recursos en el clúster. Necesitamos que Kubernetes escale automáticamente el número de pods de order-service según el uso de CPU.

### Requisitos técnicos

+ Asegurar que Metrics Server está instalado y operativo en el clúster Kind (en Kind suele requerir comprobar/ajustar flags como --kubelet-insecure-tls si se instala el manifiesto estándar).
+ Crear un HorizontalPodAutoscaler (autoscaling/v2) apuntando al Deployment order-service, definiendo minReplicas, maxReplicas y una métrica objetivo de utilización media de CPU (averageUtilization).
+ Tener requests.cpu definido en el Deployment de order-service (requisito imprescindible para que el HPA calcule el porcentaje de utilización de CPU).

### Criterios de aceptación (AC)

+ [ ] Metrics Server está Running y kubectl top nodes / kubectl top pods devuelve métricas reales sin errores.
+ [ ] Existe un HorizontalPodAutoscaler (hpa) para order-service con TARGETS mostrando un porcentaje de CPU real (no <unknown>).
+ [ ] Has generado carga sobre order-service y has observado con kubectl get hpa -w y kubectl get pods cómo suben las réplicas y luego bajan al cesar la carga.

## Paso 1: instalar Metrics Server

+ Para usar HPA con métricas de CPU/memoria, necesitas Metrics Server exponiendo la API metrics.k8s.io a partir de los kubelets de los nodos; en Kind suele requerir --kubelet-insecure-tls por los certificados internos de los nodos, mientras que en EKS suele instalarse como add-on gestionado.

![alt text](diagrama.png)  

+ En un clúster local Kind, los certificados TLS del kubelet de cada nodo suelen fallar en la validación estricta si no se ajusta el argumento del contenedor.
```bash
# Despliega Metrics Server
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml

# Añade --kubelet-insecure-tls a los argumentos del contenedor metrics-server (adecuado para laboratorio local en Kind, no para producción):
kubectl patch -n kube-system deployment metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
deployment.apps/metrics-server patched

# Verificacion de los pods de metrics
kubectl get pods -n kube-system -l k8s-app=metrics-server
NAME                              READY   STATUS    RESTARTS   AGE
metrics-server-8567b59bc9-2n9rd   1/1     Running   0          59s

kubectl logs -n kube-system -l k8s-app=metrics-server
I1210 22:32:53.358524       1 configmap_cafile_content.go:205] "Starting controller" name="client-ca::kube-system::extension-apiserver-authentication::client-ca-file"
I1210 22:32:53.358564       1 shared_informer.go:402] "Waiting for caches to sync"
I1210 22:32:53.358610       1 configmap_cafile_content.go:205] "Starting controller" name="client-ca::kube-system::extension-apiserver-authentication::requestheader-client-ca-file"
I1210 22:32:53.359298       1 shared_informer.go:402] "Waiting for caches to sync"
I1210 22:32:53.360316       1 dynamic_serving_content.go:135] "Starting controller" name="serving-cert::/tmp/apiserver.crt::/tmp/apiserver.key"
I1210 22:32:53.361017       1 secure_serving.go:214] Serving securely on [::]:10250
I1210 22:32:53.361089       1 tlsconfig.go:243] "Starting DynamicServingCertificateController"
I1210 22:32:53.458757       1 shared_informer.go:409] "Caches are synced"
I1210 22:32:53.459020       1 shared_informer.go:409] "Caches are synced"
I1210 22:32:53.460258       1 shared_informer.go:409] "Caches are synced"

# Comprueba con comandos los valores reales de CPU y memoria tras arrancar Metrics Server
kubectl top nodes
NAME                        CPU(cores)   CPU(%)   MEMORY(bytes)   MEMORY(%)   
k8s-cluster-control-plane   341m         2%       1290Mi          16%         
k8s-cluster-worker          130m         0%       733Mi           9%          
k8s-cluster-worker2         206m         1%       1419Mi          18%         

kubectl top pods
NAME                                             CPU(cores)   MEMORY(bytes)             
order-service-755757bb7d-7f9xb                   3m           34Mi            
order-service-755757bb7d-jl4xn                   4m           34Mi     
```

## Paso 2: crear manifiesto HPA

+ El diagrama muestra cómo HorizontalPodAutoscaler consulta métricas y modifica el número de réplicas a través del subrecurso scale del controlador (Deployment / ReplicaSet) para crear o reducir Pods según la demanda.

![alt text](hpa.png)  

+ Archivo hpa.yaml apuntando a tu Deployment order-service (por ejemplo con mínimo 2 réplicas, máximo 5 y objetivo del 50% de CPU sobre el request):
```YAML
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: order-service-hpa
  namespace: default
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: order-service
  minReplicas: 2
  maxReplicas: 5
  metrics:
    - type: Resource
      resource:
        name: cpu
        target:
          type: Utilization
          averageUtilization: 50
```

+ Despliegue y comprobocación:
```bash
kubectl apply -f hpa.yaml
horizontalpodautoscaler.autoscaling/order-service-hpa created

kubectl get hpa
NAME                REFERENCE                  TARGETS       MINPODS   MAXPODS   REPLICAS   AGE
order-service-hpa   Deployment/order-service   cpu: 4%/50%   2         5         2          27m      0          4s
```

## Paso 3: test de carga

+ Exponemos el servicio y lanzamos un pod de generador de carga:
    - **Lanza un pod generador de carga (busybox / curl / hey o bucle HTTP):** Primero asegúrate de tener un Service apuntando a app=order-service en el puerto 8000 (por ejemplo kubectl expose deployment order-service --port=8000 --target-port=8000 --name=order-service) y luego lanza peticiones concurrentes desde un pod temporal:
```bash
kubectl expose deployment order-service --port=8000 --target-port=8000 --name=order-service
service/order-service exposed

kubectl run load-gen --rm -it --image=busybox:1.36 -- /bin/sh -c   "while true; do wge
t -q -O- http://order-service:8000/ >/dev/null; done"

kubectl get hpa -w
order-service-hpa   Deployment/order-service   cpu: 4%/50%   2         5         2          27m
order-service-hpa   Deployment/order-service   cpu: 8%/50%   2         5         2          28m
order-service-hpa   Deployment/order-service   cpu: 171%/50%   2         5         2          29m
order-service-hpa   Deployment/order-service   cpu: 198%/50%   2         5         4          29m
order-service-hpa   Deployment/order-service   cpu: 136%/50%   2         5         5          29m
order-service-hpa   Deployment/order-service   cpu: 97%/50%    2         5         5          29m
order-service-hpa   Deployment/order-service   cpu: 80%/50%    2         5         5          30m
order-service-hpa   Deployment/order-service   cpu: 81%/50%    2         5         5          30m
order-service-hpa   Deployment/order-service   cpu: 80%/50%    2         5         5          30m
order-service-hpa   Deployment/order-service   cpu: 79%/50%    2         5         5          30m

kubectl get pods -l app=order-service
NAME                            READY   STATUS    RESTARTS   AGE
order-service-874457cfb-fjr64   1/1     Running   0          4m13s
order-service-874457cfb-tdz7n   1/1     Running   0          4m24s
kubectl get pods -l app=order-service 
NAME                            READY   STATUS    RESTARTS   AGE
order-service-874457cfb-7sbcn   1/1     Running   0          81s
order-service-874457cfb-fjr64   1/1     Running   0          7m28s
order-service-874457cfb-ghsnk   1/1     Running   0          66s
order-service-874457cfb-tdz7n   1/1     Running   0          7m39s
order-service-874457cfb-v8tql   1/1     Running   0          81s
```

![](./pods.png)  

+ **Ahora quitamos el pod generador de carga y vemos como empieza a bajar la carga (Scale Down) y el numero de replicas se estabiliza:** Al parar las peticiones, la CPU baja y tras el periodo de estabilización por defecto de Kubernetes (unos 5 minutos en scale down), el HPA reduce las réplicas de vuelta a minReplicas: 2.
```bash
^CSession ended, resume using 'kubectl attach load-gen -c load-gen -n default -i -t' command
pod "load-gen" deleted from default namespace

kubectl get hpa -w
order-service-hpa   Deployment/order-service   cpu: 80%/50%    2         5         5          34m
order-service-hpa   Deployment/order-service   cpu: 38%/50%    2         5         5          34m
order-service-hpa   Deployment/order-service   cpu: 3%/50%     2         5         5          34m
order-service-hpa   Deployment/order-service   cpu: 3%/50%     2         5         4          39m
order-service-hpa   Deployment/order-service   cpu: 3%/50%     2         5         2          39m
order-service-hpa   Deployment/order-service   cpu: 4%/50%     2         5         2          40m
order-service-hpa   Deployment/order-service   cpu: 3%/50%     2         5         2          41m
order-service-hpa   Deployment/order-service   cpu: 4%/50%     2         5         2          41m
order-service-hpa   Deployment/order-service   cpu: 3%/50%     2         5         2          41m

kubectl get pods -l app=order-service -w
NAME                            READY   STATUS    RESTARTS   AGE
order-service-874457cfb-7sbcn   1/1     Running   0          5m19s
order-service-874457cfb-fjr64   1/1     Running   0          11m
order-service-874457cfb-ghsnk   1/1     Running   0          5m4s
order-service-874457cfb-tdz7n   1/1     Running   0          11m
order-service-874457cfb-v8tql   1/1     Running   0          5m19s
order-service-874457cfb-tdz7n   1/1     Terminating   0          16m
order-service-874457cfb-tdz7n   0/1     Terminating   0          16m
order-service-874457cfb-tdz7n   0/1     Terminating   0          16m
order-service-874457cfb-tdz7n   0/1     Terminating   0          16m
order-service-874457cfb-tdz7n   0/1     Terminating   0          16m
order-service-874457cfb-7sbcn   1/1     Terminating   0          10m
order-service-874457cfb-fjr64   1/1     Terminating   0          16m
order-service-874457cfb-7sbcn   0/1     Terminating   0          10m
order-service-874457cfb-fjr64   0/1     Terminating   0          16m
order-service-874457cfb-fjr64   0/1     Terminating   0          16m
order-service-874457cfb-fjr64   0/1     Terminating   0          16m
order-service-874457cfb-fjr64   0/1     Terminating   0          16m
order-service-874457cfb-7sbcn   0/1     Terminating   0          10m
order-service-874457cfb-7sbcn   0/1     Terminating   0          10m
order-service-874457cfb-7sbcn   0/1     Terminating   0          10m
kubectl get pods -l app=order-service
NAME                            READY   STATUS    RESTARTS   AGE
order-service-874457cfb-ghsnk   1/1     Running   0          13m
order-service-874457cfb-v8tql   1/1     Running   0          13m
```
> kubectl delete pod load-gen --ignore-not-found para borrar el pod generador si quedase algo.  
> kubectl delete svc order-service --ignore-not-found  

## Resumen

+ **Verificación de telemetría con Metrics Server:** comprobamos con kubectl top nodes y kubectl top pods que el clúster ya expone métricas reales de CPU y memoria en tiempo real.

+ **Configuración declarativa del HPA (autoscaling/v2):** vinculamos order-service-hpa al Deployment order-service con rango 2 a 5 réplicas y objetivo del 50% de utilización media de CPU.

+ Los Pods son efímeros y sus IPs cambian al recrearse o al escalar réplicas (2 -> 5). Un Service (order-service) ofrece:
    - Un nombre DNS estable dentro del clúster (order-service o order-service.default.svc.cluster.local) y una IP virtual fija (ClusterIP).
    - Balanceo de carga entre todos los pods Ready que coincidan con el selector (app=order-service), incluyendo los pods nuevos que va creando el HPA.
> Si el pod load-gen apuntara a la IP de un solo pod, no repartiría tráfico entre todas las réplicas ni seguiría un punto de entrada estable al escalar.  

+ **Observación de scale out y scale down:** entendimos cómo el HPA calcula réplicas a partir de requests.cpu, por qué es crítico dimensionar bien requests y cómo las ventanas de estabilización evitan cambios bruscos constantes.

+ **Escalado automático de nodos (Cluster Autoscaler o Karpenter en AWS EKS):** si los pods suben pero en los nodos ya no caben más pods por CPU/memoria (quedan en Pending), el escalador de nodos aprovisiona un nodo nuevo automáticamente en AWS y los pods pendientes pasan a Running.