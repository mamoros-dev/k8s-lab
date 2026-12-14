# TICKET #7

## JIRA Ticket: PLAT-107 — Troubleshooting de emergencia en Producción (me das un escenario roto con CrashLoopBackOff / OOMKilled / ImagePullBackOff para diagnosticar).

+ **Prioridad:** Blocker / P1 (Incidente activo)
+ **Entorno:** Cluster k8s-calico (3 nodos, Kubernetes v1.30.0, Calico CNI) — usaremos un namespace aislado prod-incident-t7 para no interferir con lo que ya tienes desplegado en default.
+ **Contexto operativo:** Tras un despliegue sin ventana de mantenimiento, el equipo de producto reporta errores intermitentes y pods inestables en prod-incident-t7. Varios pods están atrapados en `CrashLoopBackOff, OOMKilled o ImagePullBackOff`.
+ **Reglas de trabajo:** No guardes variables intermedias en bash (VAR=$(...)). Inspecciona primero los recursos y valores reales, pásalos de forma explícita en tus comandos y verifica cada cambio antes de pasar al siguiente paso.

![](status-pods.png)  

## Paso 1: aplicar un escenario roto al cluster

+ Manifiesto para un escenario roto:
```YAML
apiVersion: v1
kind: Namespace
metadata:
  name: ops-t7-orders
---
apiVersion: v1
kind: ConfigMap
metadata:
  name: order-config
  namespace: ops-t7-orders
data:
  APP_ENV: "staging"
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: order-service
  namespace: ops-t7-orders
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
          imagePullPolicy: Never
          ports:
            - containerPort: 8000
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop:
                - ALL
          envFrom:
            - configMapRef:
                name: order-config
            - secretRef:
                name: order-secret
          volumeMounts:
            - name: config-volume
              mountPath: /app/config
              readOnly: true
            - name: secret-volume
              mountPath: /app/secrets
              readOnly: true
          resources:
            requests:
              cpu: "100m"
              memory: "128Mi"
            limits:
              cpu: "500m"
              memory: "256Mi"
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
      volumes:
        - name: config-volume
          configMap:
            name: order-config
        - name: secret-volume
          secret:
            secretName: order-secret
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: order-worker-oom
  namespace: ops-t7-orders
  labels:
    app: order-worker-oom
spec:
  replicas: 1
  selector:
    matchLabels:
      app: order-worker-oom
  template:
    metadata:
      labels:
        app: order-worker-oom
    spec:
      securityContext:
        runAsNonRoot: true
        runAsUser: 10001
        runAsGroup: 10001
      containers:
        - name: worker
          image: order-service:test
          imagePullPolicy: Never
          command: ["python3", "-c"]
          args:
            - |
              payload = []
              while True:
                  payload.append("A" * 20_000_000)
          resources:
            requests:
              cpu: "50m"
              memory: "32Mi"
            limits:
              cpu: "200m"
              memory: "64Mi"
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: order-audit-badimg
  namespace: ops-t7-orders
  labels:
    app: order-audit-badimg
spec:
  replicas: 1
  selector:
    matchLabels:
      app: order-audit-badimg
  template:
    metadata:
      labels:
        app: order-audit-badimg
    spec:
      containers:
        - name: audit
          image: order-service:v999-missing
          imagePullPolicy: IfNotPresent
          command: ["sh", "-c", "sleep 300"]
```
> **Deployment order-service:** representa tu API principal en FastAPI (order-service:test en el puerto 8000) con usuario no-root 10001, límites de recursos y sondas /healthz. Estaba pensado para fallar al arrancar (CrashLoopBackOff) cuando faltara un secreto/configuración obligatoria.  

> **Deployment order-worker-oom:** era un proceso ficticio en Python que consumía memoria en bucle (while True) con un límite pequeño (64Mi) para provocar OOMKilled y que vieras cómo Kubernetes mata al contenedor por exceso de RAM.  

> **Deployment order-audit-badimg:** era un contenedor auxiliar con una etiqueta de imagen inexistente (order-service:v999-missing) para simular ImagePullBackOff.  

## Paso 2: comprobar los pods activos y caidos

+ **Observamos el estado general y los eventos:** ejecutamos `kubectl get pods -n ops-t7-orders -o wide` y `kubectl get events -n ops-t7-orders --sort-by=.lastTimestamp` para ver qué pods están caídos, en qué nodo corren y qué dice Kubernetes. Verificación: ves los tres grupos de pods (`order-service, order-worker-oom, order-audit-badimg`) y los eventos recientes.
```bash
kubectl get pods -n ops-t7-orders -o wide
NAME                                 READY   STATUS             RESTARTS      AGE   IP                NODE                 NOMINATED NODE   READINESS GATES
order-audit-badimg-58ffb9598-cp74t   0/1     ImagePullBackOff   0             25m   192.168.106.202   k8s-calico-worker2   <none>           <none>
order-service-874457cfb-2g54m        1/1     Running            0             25m   192.168.41.73     k8s-calico-worker    <none>           <none>
order-service-874457cfb-62n52        1/1     Running            0             25m   192.168.106.201   k8s-calico-worker2   <none>           <none>
order-worker-oom-7cd4cb849f-9cs4w    0/1     CrashLoopBackOff   2 (22s ago)   25m   192.168.106.200   k8s-calico-worker2   <none>           <none>

kubectl get deploy -n ops-t7-orders
NAME                 READY   UP-TO-DATE   AVAILABLE   AGE
order-audit-badimg   0/1     1            0           27m
order-service        2/2     2            2           27m
order-worker-oom     0/1     1            0           27m
```
> muestra exactamente los tres fallos clásicos que queríamos practicar en un escenario realista:  
>   - order-service (2/2 Running 1/1 Ready): sano tras crear order-secret en ops-t7-orders y recuperarse la red.  
>   - order-audit-badimg: en ImagePullBackOff.  
>   - order-worker-oom: en CrashLoopBackOff (2 reinicios).  


+ **Inspecciona el detalle de un pod por cada fallo:** usa `kubectl describe pod <nombre-pod> -n ops-t7-orders` y, cuando un contenedor ya haya terminado o reiniciado, `kubectl logs <nombre-pod> -n ops-t7-orders --previous` (sin guardar variables en bash). Verificación: identificas exactamente el Reason, Exit Code y mensaje del contenedor.

**Pod con `ImagePullBackOff`:**
```bash
kubectl describe pod order-audit-badimg-58ffb9598-cp74t -n ops-t7-orders
Name:             order-audit-badimg-58ffb9598-cp74t
Namespace:        ops-t7-orders
Priority:         0
Service Account:  default
Node:             k8s-calico-worker2/172.18.0.7
Start Time:       Mon, 14 Dec 2026 15:55:54 +0100
Labels:           app=order-audit-badimg
                  pod-template-hash=58ffb9598
Annotations:      cni.projectcalico.org/containerID: 2e6f03fe6bb9ea0a7838096ccc2128c57216e01d5620fe6965c163d546fc31e1
                  cni.projectcalico.org/podIP: 192.168.106.202/32
                  cni.projectcalico.org/podIPs: 192.168.106.202/32
Status:           Pending
IP:               192.168.106.202
IPs:
  IP:           192.168.106.202
Controlled By:  ReplicaSet/order-audit-badimg-58ffb9598
Containers:
  audit:
    Container ID:  
    Image:         order-service:v999-missing
    Image ID:      
    Port:          <none>
    Host Port:     <none>
    Command:
      sh
      -c
      sleep 300
    State:          Waiting
      Reason:       ImagePullBackOff
    Ready:          False
    Restart Count:  0
    Environment:    <none>
    Mounts:
      /var/run/secrets/kubernetes.io/serviceaccount from kube-api-access-q8wjb (ro)
Conditions:
  Type                        Status
  PodReadyToStartContainers   True 
  Initialized                 True 
  Ready                       False 
  ContainersReady             False 
  PodScheduled                True 
Volumes:
  kube-api-access-q8wjb:
    Type:                    Projected (a volume that contains injected data from multiple sources)
    TokenExpirationSeconds:  3607
    ConfigMapName:           kube-root-ca.crt
    Optional:                false
    DownwardAPI:             true
QoS Class:                   BestEffort
Node-Selectors:              <none>
Tolerations:                 node.kubernetes.io/not-ready:NoExecute op=Exists for 300s
                             node.kubernetes.io/unreachable:NoExecute op=Exists for 300s
Events:
  Type     Reason                  Age                   From               Message
  ----     ------                  ----                  ----               -------
  Normal   Scheduled               29m                   default-scheduler  Successfully assigned ops-t7-orders/order-audit-badimg-58ffb9598-cp74t to k8s-calico-worker2
  Warning  FailedCreatePodSandBox  27m                   kubelet            Failed to create pod sandbox: rpc error: code = Unknown desc = failed to setup network for sandbox "3a27c7c4c1b97ce273adc19d2d71811dbe1d344c5aa9e8559f564c123e71405d": plugin type="calico" failed (add): error getting ClusterInformation: Get "https://10.96.0.1:443/apis/crd.projectcalico.org/v1/clusterinformations/default": dial tcp 10.96.0.1:443: i/o timeout
  Normal   SandboxChanged          4m58s (x28 over 27m)  kubelet            Pod sandbox changed, it will be killed and re-created.
  Normal   BackOff                 108s (x7 over 3m45s)  kubelet            spec.containers{audit}: Back-off pulling image "order-service:v999-missing"
```
> En order-audit-badimg (ImagePullBackOff): el pod ya tiene IP de Calico (192.168.106.202), pero kubelet entra en Back-off pulling image "order-service:v999-missing" porque esa etiqueta no existe en el registro ni está cargada en el nodo.  

**Pod con `CrashLoopBackOff`:**  
```bash
PLAT-107 (main) ❯ kubectl describe pod order-worker-oom -n ops-t7-orders
Name:             order-worker-oom-7cd4cb849f-9cs4w
Namespace:        ops-t7-orders
Priority:         0
Service Account:  default
Node:             k8s-calico-worker2/172.18.0.7
Start Time:       Mon, 14 Dec 2026 15:55:54 +0100
Labels:           app=order-worker-oom
                  pod-template-hash=7cd4cb849f
Annotations:      cni.projectcalico.org/containerID: 199d5536689f0f886116c506271a4341c31ec64ed1896c6ec00a1080917db0e1
                  cni.projectcalico.org/podIP: 192.168.106.200/32
                  cni.projectcalico.org/podIPs: 192.168.106.200/32
Status:           Running
IP:               192.168.106.200
IPs:
  IP:           192.168.106.200
Controlled By:  ReplicaSet/order-worker-oom-7cd4cb849f
Containers:
  worker:
    Container ID:  containerd://18bc016274608da350ec17c49cc81615c11af6471d3a7968a77af079565b74e2
    Image:         order-service:test
    Image ID:      docker.io/library/import-2026-12-14@sha256:8f72dded07d6c8ab750ec3ecd55090f4fe0fd3a3fa80b3419011b9438c428d1f
    Port:          <none>
    Host Port:     <none>
    Command:
      python3
      -c
    Args:
      payload = []
      while True:
          payload.append("A" * 20_000_000)
      
    State:          Waiting
      Reason:       CrashLoopBackOff
    Last State:     Terminated
      Reason:       OOMKilled
      Exit Code:    137
      Started:      Mon, 14 Dec 2026 16:24:05 +0100
      Finished:     Mon, 14 Dec 2026 16:24:06 +0100
    Ready:          False
    Restart Count:  5
    Limits:
      cpu:     200m
      memory:  64Mi
    Requests:
      cpu:        50m
      memory:     32Mi
    Environment:  <none>
    Mounts:
      /var/run/secrets/kubernetes.io/serviceaccount from kube-api-access-vkj9j (ro)
Conditions:
  Type                        Status
  PodReadyToStartContainers   True 
  Initialized                 True 
  Ready                       False 
  ContainersReady             False 
  PodScheduled                True 
Volumes:
  kube-api-access-vkj9j:
    Type:                    Projected (a volume that contains injected data from multiple sources)
    TokenExpirationSeconds:  3607
    ConfigMapName:           kube-root-ca.crt
    Optional:                false
    DownwardAPI:             true
QoS Class:                   Burstable
Node-Selectors:              <none>
Tolerations:                 node.kubernetes.io/not-ready:NoExecute op=Exists for 300s
                             node.kubernetes.io/unreachable:NoExecute op=Exists for 300s
```
> En order-worker-oom (CrashLoopBackOff -> Last State: Terminated, Reason: OOMKilled, Exit Code: 137): el contenedor arranca y muere en ~1 segundo (16:24:05 a 16:24:06) al superar limits.memory: 64Mi (Restart Count: 5). Como muere en bucle, Kubernetes aplica el backoff de reinicio (CrashLoopBackOff), pero la causa raíz es OOMKilled (Exit Code 137).  

## Paso 3: explicación a fallos

- Errores posibles que nos podemos encontrar y su razón:
    + **OOMKilled (Exit Code 137) en order-worker-oom:** el código rellena una lista en memoria sin límite (while True) hasta superar los 64Mi de limits.memory. El kernel/cgroup mata el contenedor de inmediato con SIGKILL, y luego Kubernetes lo reintenta entrando en CrashLoopBackOff si sigue fallando. En producción, o corriges la fuga/consumo de memoria en la aplicación o ajustas limits.memory si el consumo legítimo es mayor.

    + **ImagePullBackOff en order-audit-badimg:** el pod especifica una imagen/etiqueta que no existe o no está disponible (order-service:v999-missing), o bien falta imagePullSecret en registries privados. En producción se corrige desplegando la etiqueta de imagen válida (order-service:test en nuestro caso) y verificando el rollout.

    + **CrashLoopBackOff en general:** no es un error del código en sí, sino el espera exponencial (backoff) de kubelet cuando un contenedor arranca y muere repetidamente (Exit Code != 0). Siempre empieza mirando kubectl describe (Last State y Exit Code) y kubectl logs --previous.


## Paso 4: solución a los fallos

+ Actualizar la imagen de order-audit-badimg a order-service:test: `kubectl set image deployment/order-audit-badimg audit=order-service:test -n ops-t7-orders`  
```bash
# actualizamos la imagen
kubectl set image deployment/order-audit-badimg audit=order-service:test -n ops-t7-orders
deployment.apps/order-audit-badimg image updated

# Revisamos estado de pods
kubectl get pods -n ops-t7-orders -o wide
NAME                                  READY   STATUS             RESTARTS      AGE   IP                NODE                 NOMINATED NODE   READINESS GATES
order-audit-badimg-59775c645b-psd7v   1/1     Running            0             16s   192.168.106.203   k8s-calico-worker2   <none>           <none>
order-service-874457cfb-2g54m         1/1     Running            0             37m   192.168.41.73     k8s-calico-worker    <none>           <none>
order-service-874457cfb-62n52         1/1     Running            0             37m   192.168.106.201   k8s-calico-worker2   <none>           <none>
order-worker-oom-7cd4cb849f-9cs4w     0/1     CrashLoopBackOff   7 (77s ago)   37m   192.168.106.200   k8s-calico-worker2   <none>           <none>

# Revisión de los deploy
kubectl get deploy -n ops-t7-orders -o wide
NAME                 READY   UP-TO-DATE   AVAILABLE   AGE   CONTAINERS      IMAGES               SELECTOR
order-audit-badimg   1/1     1            1           37m   audit           order-service:test   app=order-audit-badimg
order-service        2/2     2            2           37m   order-service   order-service:test   app=order-service
order-worker-oom     0/1     1            0           37m   worker          order-service:test   app=order-worker-oom
```

+ Corregir el consumo de memoria o el límite de order-worker-oom:
```bash
# Ajustamos el consumo
kubectl set resources deployment/order-worker-oom -n ops-t7-orders --limits=memory=256Mi

kubectl get pods -n ops-t7-orders
NAME                                  READY   STATUS    RESTARTS   AGE
order-audit-badimg-59775c645b-psd7v   1/1     Running   0          3m21s
order-service-874457cfb-2g54m         1/1     Running   0          40m
order-service-874457cfb-62n52         1/1     Running   0          40m
order-worker-oom-b5dc85cf6-wfmgf      1/1     Running   0          2s
```

## Paso 5: borramos los recursos

+ Borramos todos los recursos que cuelgan del namespace creado para este ticket:
```bash
kubectl delete namespace ops-t7-orders
namespace "ops-t7-orders" deleted

kubectl get nodes
NAME                       STATUS   ROLES           AGE     VERSION
k8s-calico-control-plane   Ready    control-plane   2d20h   v1.30.0
k8s-calico-worker          Ready    <none>          2d20h   v1.30.0
k8s-calico-worker2         Ready    <none>          2d20h   v1.30.0

kubectl get pods -n kube-system 
NAME                                               READY   STATUS    RESTARTS       AGE
calico-kube-controllers-c574b4956-khgzz            1/1     Running   1 (67m ago)    2d20h
calico-node-55g76                                  1/1     Running   0              18m
calico-node-jdj6q                                  1/1     Running   3 (18m ago)    2d20h
calico-node-qrfzh                                  1/1     Running   1 (67m ago)    2d20h
```