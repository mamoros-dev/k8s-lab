# TICKET #3

## JIRA Ticket: PLAT-103 — Estabilidad y recursos (requests, limits, readinessProbe y livenessProbe) en order-service

+ Tipo: Fiabilidad / Optimización de Plataforma
+ Prioridad: Alta
+ Entorno objetivo: Kind / EKS (Deployment de order-service)

### Contexto de negocio y problema actual

+ order-service ya se ejecuta en el clúster, pero sin recursos definidos (requests / limits) ni sondas de salud (readinessProbe / livenessProbe). En producción esto provoca dos riesgos:
    - Un pod puede consumir memoria o CPU sin control y afectar al nodo o a otros workloads, o el scheduler no tiene señales claras para ubicarlo bien.
    - Kubernetes marca el pod como Ready en cuanto arranca el proceso, aunque la app aún no esté lista para atender tráfico, o no reinicia automáticamente un contenedor colgado/bloqueado que deje de responder.

### Requisitos técnicos

+ Añadir resources.requests y resources.limits (CPU y memoria) coherentes para order-service en el Deployment.
+ Configurar una readinessProbe apuntando al endpoint de salud (/healthz) para que solo reciba tráfico cuando esté lista.
+ Configurar una livenessProbe apuntando al endpoint de salud (/healthz) para reiniciar el contenedor si el proceso deja de responder.

### Criterios de aceptación (AC)

+ [ ] El Deployment de order-service incluye requests y limits de cpu y memory, además de readinessProbe y livenessProbe.
+ [ ] Tras aplicar con kubectl apply, los pods están Running y 1/1 READY sin reinicios inesperados.
+ [ ] Has verificado con kubectl describe pod (o kubectl get pods) que las sondas y límites/requests están activos y me pegas aquí tu manifiesto y las salidas.

## Paso 1: definimos los limites y requests:

+ El fichero deployment con los limites y requests quedaría:
    + Añadir resources.requests y resources.limits (CPU y memoria) coherentes para order-service en el Deployment.
    + Configurar una readinessProbe apuntando al endpoint de salud (/healthz) para que solo reciba tráfico cuando esté lista.
    + Configurar una livenessProbe apuntando al endpoint de salud (/healthz) para reiniciar el contenedor si el proceso deja de responder.
```YAML
apiVersion: apps/v1
kind: Deployment
metadata:
  name: order-service
  labels:
    app: order-service
spec:
  replicas: 2
  selector:
    matchLabels:
      app: order-service
  template:
    metadata:
      labels:
        app: order-service
    spec:
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        runAsGroup: 10001
      containers:
        - name: order-service
          image: order-service:test
          imagePullPolicy: Never # No busques en internet; usa la imagen cargada en el nodo
          ports:
            - containerPort: 8000
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
                - ALL
          # 1. Variables de entorno (Inyección masiva desde ConfigMap y Secret)
          envFrom:
            - configMapRef:
                name: order-config
            - secretRef:
                name: order-secret
          # 2. Montaje de archivos desde volúmenes
          volumeMounts:
            - name: config-volume
              mountPath: /app/config
              readOnly: true
            - name: secret-volume
              mountPath: /app/secrets
              readOnly: true
              
          # 3. Configuración de recursos (requests y limits)
          resources:
            requests:
              cpu: "100m"      # 0.1 vCPU garantizada para scheduling
              memory: "128Mi"  # 128 MiB de memoria base
            limits:
              cpu: "500m"      # hasta 0.5 vCPU (throttled si se supera, sin matar el pod)
              memory: "256Mi"  # hasta 256 MiB (OOMKilled si se supera)
          
          # 4. Configuración de probes de salud
          readinessProbe:
            httpGet:
              path: /healthz
              port: 8000
            initialDelaySeconds: 5
            periodSeconds: 5
            timeoutSeconds: 2
            failureThreshold: 3
            successThreshold: 1

          livenessProbe:
            httpGet:
              path: /healthz
              port: 8000
            initialDelaySeconds: 15
            periodSeconds: 10
            timeoutSeconds: 2
            failureThreshold: 3
      # Definición de los volúmenes enlazados a ConfigMap y Secret
      volumes:
        - name: config-volume
          configMap:
            name: order-config
        - name: secret-volume
          secret:
            secretName: order-secret
```
> httpGet.path y httpGet.port: ruta HTTP (/healthz) y puerto (8000) que consultará el kubelet dentro del pod. Cualquier código HTTP 200 a 399 se considera éxito.  

> initialDelaySeconds: segundos de espera tras arrancar el contenedor antes de ejecutar la primera comprobación. Evita falsos fallos mientras Python y Uvicorn levantan.  

> periodSeconds: frecuencia en segundos con la que se repite la comprobación (por defecto 10).  

> timeoutSeconds: tiempo máximo en segundos que espera Kubernetes una respuesta HTTP antes de dar ese intento por fallido (por defecto 1; conviene subirlo a 2 o 3 si la app tarda algo en responder bajo carga).  

> failureThreshold: número de fallos consecutivos necesarios para cambiar el estado (por defecto 3). Si falla readinessProbe, el pod pasa a NotReady y sale de los endpoints del Service; si falla livenessProbe, el kubelet reinicia el contenedor.  

> successThreshold: número de comprobaciones correctas consecutivas tras un fallo para volver a marcar el pod como listo (en livenessProbe siempre debe ser 1; en readinessProbe suele ser 1 o 2).  

![](./probes.png)  

## Paso 2: desplegamos de nuevo el deployment

+ Desplegamos y vemos los cambios:
```bash
kubectl apply -f deployment.yaml
deployment.apps/order-service configured

kubectl get pods -w
NAME                                             READY   STATUS    RESTARTS      AGE
order-service-755757bb7d-7f9xb                   0/1     Running   0             3s
order-service-755757bb7d-jl4xn                   1/1     Running   0             13s
order-service-7f59fc4d6c-zdxl2                   1/1     Running   0             19m
order-service-755757bb7d-7f9xb                   1/1     Running   0             6s
order-service-7f59fc4d6c-zdxl2                   1/1     Terminating   0             19m
order-service-7f59fc4d6c-zdxl2                   0/1     Terminating   0             19m
order-service-7f59fc4d6c-zdxl2                   0/1     Terminating   0             19m
order-service-7f59fc4d6c-zdxl2                   0/1     Terminating   0             19m
order-service-7f59fc4d6c-zdxl2  
                 0/1     Terminating   0             19m
kubectl get pods
NAME                                             READY   STATUS    RESTARTS      AGE
order-service-755757bb7d-7f9xb                   1/1     Running   0             19s
order-service-755757bb7d-jl4xn                   1/1     Running   0             29s

kubectl get pods,deploy
NAME                                                 READY   STATUS    RESTARTS      AGE
pod/order-service-755757bb7d-7f9xb                   1/1     Running   0             48s
pod/order-service-755757bb7d-jl4xn                   1/1     Running   0             58s

NAME                                            READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/mi-app-dev-deployment           1/1     1            1           6d23h
deployment.apps/mi-app-prod-gitops-deployment   3/3     3            3           6d22h
deployment.apps/order-service                   2/2     2            2           19m

kubectl get pods -l app=order-service
NAME                             READY   STATUS    RESTARTS   AGE
order-service-755757bb7d-7f9xb   1/1     Running   0          26m
order-service-755757bb7d-jl4xn   1/1     Running   0          26m
```

+ Inspecciona los detalles del probe y los recursos asignados en un pod:
```bash
kubectl describe pod order-service-874457cfb-tdz7n | grep -E "Liveness:|Readiness:|Lim
its:|Requests:|Events:" -A 8
    Limits:
      cpu:     500m
      memory:  256Mi
    Requests:
      cpu:      100m
      memory:   128Mi
    Liveness:   http-get http://:8000/healthz delay=15s timeout=2s period=10s #success=1 #failure=3
    Readiness:  http-get http://:8000/healthz delay=5s timeout=2s period=5s #success=1 #failure=3
    Environment Variables from:
      order-config  ConfigMap  Optional: false
      order-secret  Secret     Optional: false
    Environment:    <none>
    Mounts:
      /app/config from config-volume (ro)
      /app/secrets from secret-volume (ro)
      /var/run/secrets/kubernetes.io/serviceaccount from kube-api-access-cvm6w (ro)
--
Events:
  Type    Reason     Age    From               Message
  ----    ------     ----   ----               -------
  Normal  Scheduled  3m12s  default-scheduler  Successfully assigned default/order-service-874457cfb-tdz7n to k8s-cluster-worker
  Normal  Pulled     3m11s  kubelet            spec.containers{order-service}: Container image "order-service:test" already present on machine
  Normal  Created    3m11s  kubelet            spec.containers{order-service}: Created container order-service
  Normal  Started    3m11s  kubelet            spec.containers{order-service}: Started container order-service
```


## Resumen

+ **requests:** es lo que Kubernetes reserva/tiene en cuenta al programar el pod en un nodo.
+ **limits:** es el techo máximo de consumo permitido para el contenedor (memory mata con OOMKilled; cpu aplica throttling).
+ **readinessProbe:** indica si el pod está listo para recibir tráfico del Service (si falla, sale de los endpoints sin reiniciarse).
+ **livenessProbe:** indica si el proceso sigue vivo y sano (si falla failureThreshold veces, kubelet reinicia el contenedor; conviene darle más margen inicial que a readinessProbe).

+ Ejemplo que suelen pedir para un microservicio ligero en Python / FastAPI:
```YAML
resources:
  requests:
    cpu: "100m"      # 0.1 vCPU garantizada para scheduling
    memory: "128Mi"  # 128 MiB de memoria base
  limits:
    cpu: "500m"      # hasta 0.5 vCPU (throttled si se supera, sin matar el pod)
    memory: "256Mi"  # hasta 256 MiB (OOMKilled si se supera)
```
> cpu (100m / 500m): 1000m (1 core / vCPU). Si el contenedor supera limits.cpu, Kubernetes limita/estrangula (CPU throttling) el tiempo de CPU que recibe, pero no reinicia el contenedor.  

> memory (128Mi / 256Mi): Mi son mebibytes (1024 KiB). Si el contenedor supera limits.memory, el kernel de Linux mata el proceso por falta de memoria y Kubernetes lo marca como OOMKilled (lo cual suele derivar en CrashLoopBackOff si ocurre repetidamente).  

> Regla práctica: asegurar de que requests sea menor o igual que limits (requests <= limits) y de que quepan en tus nodos de Kind. En tu salida actual de kubectl describe pod no aparecen líneas Limits: ni Requests:, así que recuerda añadir resources en tu Deployment si quieres dejarlo completo antes de cerrar PLAT-103.  