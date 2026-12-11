# TICKET #6

## JIRA Ticket: PLAT-106 — Aislamiento de red interno con NetworkPolicy para orders-db

+ Tipo: Seguridad de Red / Zero-Trust
+ Prioridad: Alta
+ Entorno objetivo: Kind (k8s-cluster) / EKS

![alt text](diagrama.png)  
> El diagrama ilustra el principio de NetworkPolicy: por defecto todos los pods del clúster pueden hablar entre sí sin restricciones; al aplicar una política sobre los pods de destino (podSelector), solo el tráfico de entrada (Ingress) o salida (Egress) explícitamente permitido atraviesa el cortafuegos del CNI.  

### Contexto de negocio y problema actual

+ Actualmente, cualquier pod desplegado en el namespace default puede abrir una conexión TCP al puerto 5432 de orders-db. Si un pod ajeno o comprometido (como un pod de pruebas o un servicio no autorizado) entra en el clúster, tendría acceso directo a la base de datos. Necesitamos aplicar segmentación de red para que únicamente los pods con la etiqueta app: order-service puedan conectarse al puerto 5432 de orders-db.

### Requisitos técnicos

+ Verificar qué CNI está instalado en tu clúster Kind (kindnet por defecto no aplica NetworkPolicy, mientras que Calico o Cilium sí las hacen cumplir). Si el clúster usa kindnet, documentar el comportamiento o desplegar un CNI compatible antes de validar el bloqueo.

+ Crear una NetworkPolicy (networking.k8s.io/v1) llamada allow-order-service-to-db en default que:
    - Seleccione los pods de destino con podSelector.matchLabels: app: orders-db.
    - Defina policyTypes: ["Ingress"].
    - Permita tráfico entrante (ingress) solo desde pods con podSelector.matchLabels: app: order-service hacia el puerto TCP/5432.

+ Validar el aislamiento desde dos orígenes distintos:
    - Un pod sin la etiqueta app: order-service (debe fallar / quedar bloqueado por timeout al intentar conectar al puerto 5432).
    - Un pod con la etiqueta app: order-service (debe lograr conectar al puerto 5432 de orders-db-0 o del Service orders-db-headless).

### Criterios de aceptación (AC)

+ [ ] Has comprobado el CNI activo en kube-system y confirmado que NetworkPolicy se aplica efectivamente en el clúster.
+ [ ] La NetworkPolicy allow-order-service-to-db está aplicada en default y apunta a app: orders-db en el puerto 5432.
+ [ ] Una prueba de conexión desde un pod no autorizado (busybox / nc -zv -w 3 ... 5432) falla por bloqueo de red, mientras que desde un pod con etiqueta app=order-service la conexión TCP al puerto 5432 tiene éxito.

## Paso 1: comprobación de KINDNET

+ Para comprobar si el clúster Kind usa kindnet revisa los pods y DaemonSets en kube-system o la configuración CNI en los nodos. Si el clúster solo tiene kindnet y no hay un controlador de políticas como Calico o Cilium, el objeto NetworkPolicy se crea en la API de Kubernetes, pero ningún componente del dataplane aplica las reglas: todo el tráfico entre pods sigue pasando como si la política no existiera.

![](cni.png)  
> La comparativa muestra cómo plugins como Calico o Cilium programan reglas en el kernel o en eBPF para hacer cumplir el filtrado de red, algo que el plugin básico por defecto de Kind (kindnet) no hace.  

+ Comprobar si el clúster Kind usa kindnet:
```bash
# Revisa los pods de red en kube-system:
kubectl get pods -n kube-system
kindnet-9jzbb                                       1/1     Running   5 (111m ago)   9d
kindnet-ks6n5                                       1/1     Running   5 (111m ago)   9d
kindnet-lt78x                                       1/1     Running   5 (111m ago)   9d

# Inspecciona el DaemonSet o la configuración CNI en un nodo Kind:
kubectl get ds -n kube-system
NAME         DESIRED   CURRENT   READY   UP-TO-DATE   AVAILABLE   NODE SELECTOR            AGE
kindnet      3         3         3       3            3           kubernetes.io/os=linux   9d
kube-proxy   3         3         3       3            3           kubernetes.io/os=linux   9d

ls -la /etc/cni/net.d 2>/dev/null || docker exec k8s-cluster-worker ls -la /etc/cni/net.d
total 16
drwx------ 1 root root 4096 Dec 11 17:25 .
drwxr-xr-x 1 root root 4096 May 13  2024 ..
-rw-r--r-- 1 root root  409 Dec 11 17:25 10-kindnet.conflist
```
> El clúster actual tiene kindnet (kindnet-9jzbb, kindnet-ks6n5, kindnet-lt78x y 10-kindnet.conflist), un plugin CNI básico que comunica pods pero no aplica NetworkPolicy. En empresas reales, si un pod de frontend o un pod comprometido puede hablar libremente con la base de datos o con servicios internos, un simple fallo de aplicación se convierte en un incidente lateral grave; por eso PLAT-106 entrena microsegmentación de red (principio de Zero Trust dentro del clúster).  

+ **Qué ocurre si aplicas NetworkPolicy sin Calico ni Cilium:**
    - La API acepta el YAML sin error: kubectl apply -f networkpolicy.yaml creará el recurso NetworkPolicy en default, porque validar y guardar objetos de networking.k8s.io/v1 corresponde al API server de Kubernetes.
    - No hay efecto real de bloqueo: kindnet configura el enrutamiento básico entre nodos y pods, pero ignora los recursos NetworkPolicy. Un pod sin la etiqueta app: order-service podrá seguir conectándose al puerto 5432 de orders-db-0 aunque la NetworkPolicy diga lo contrario.
    - En un clúster real o con Calico/Cilium: el controlador del CNI traduce la NetworkPolicy a reglas reales (por ejemplo iptables/eBPF en el nodo), de modo que el tráfico no autorizado cae por timeout mientras que app: order-service conecta sin problemas.


## Paso 2: instalar Calico

+ Calico:
    - Función de Calico: es un plugin CNI y motor de políticas de red. Asigna IPs a los pods, enruta paquetes entre nodos y programa reglas en el kernel o en eBPF para bloquear o permitir conexiones según etiquetas (podSelector / namespaceSelector), puertos y protocolos.
    - Por qué importa en producción: en entornos reales (EKS, clusters on-premise o multi-equipo), las bases de datos y servicios internos no deben ser accesibles desde cualquier pod del namespace. Limitar orders-db en el puerto 5432 solo a app: order-service reduce drásticamente el radio de explosión ante un contenedor vulnerado o un despliegue erróneo.
    - Matiz clave en Kind: en Kind no conviene "encima" mezclar dos CNIs a la vez sobre un clúster ya arrancado con kindnet; lo limpio es crear un clúster Kind con disableDefaultCNI: true y podSubnet: "192.168.0.0/16" (el rango por defecto de Calico) e instalar Calico encima.

+ Fichero para kind con calico:
```YAML
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
networking:
  disableDefaultCNI: true
  podSubnet: "192.168.0.0/16"
nodes:
  - role: control-plane
  - role: worker
  - role: worker
```

+ Si falla, revisar los limites:
```bash
sysctl fs.inotify.max_user_watches fs.inotify.max_user_instances
docker info --format 'CgroupVersion={{.CgroupVersion}} CgroupDriver={{.CgroupDriver}}'
fs.inotify.max_user_watches = 524288
fs.inotify.max_user_instances = 128

sudo sysctl fs.inotify.max_user_instances=512       
fs.inotify.max_user_instances = 512

sysctl fs.inotify.max_user_watches fs.inotify.max_user_instances
fs.inotify.max_user_watches = 524288
fs.inotify.max_user_instances = 512
```


+ Instalacion:
```bash
kind create cluster --config kind-calico.yaml --name k8s-calico
kubectl cluster-info --context kind-k8s-calico
kubectl apply -f https://raw.githubusercontent.com/projectcalico/calico/v3.32.0/manifests/calico.yaml
kubectl wait --namespace kube-system --for=condition=ready pod --selector=k8s-app=calico-node --timeout=180s
kubectl get nodes
NAME                       STATUS   ROLES           AGE     VERSION
k8s-calico-control-plane   Ready    control-plane   2m53s   v1.30.0
k8s-calico-worker          Ready    <none>          2m34s   v1.30.0
k8s-calico-worker2         Ready    <none>          2m33s   v1.30.0
```

## Paso 3: desplegamos una arquitectura

+ Desplegamos misma arquitectura que ticket anterior:
```bash
kubectl create secret generic orders-db-secret \
  --from-literal=POSTGRES_USER=orders_user \
  --from-literal=POSTGRES_PASSWORD=changeme-lab-password \
  --from-literal=POSTGRES_DB=orders_db
secret/orders-db-secret created

kubectl apply -f orders-db.yaml
service/orders-db-headless created
statefulset.apps/orders-db created

NAME              READY   STATUS    RESTARTS   AGE
pod/orders-db-0   1/1     Running   0          3m44s
pod/orders-db-1   1/1     Running   0          25s

NAME                                                        CAPACITY   ACCESS MODES   RECLAIM POLICY   STATUS   CLAIM                        STORAGECLASS   VOLUMEATTRIBUTESCLASS   REASON   AGE
persistentvolume/pvc-6c4251d1-76d8-4d5f-887a-30c080ecef97   1Gi        RWO            Delete           Bound    default/pgdata-orders-db-0   standard       <unset>                          3m38s
persistentvolume/pvc-ed97b72a-c656-4bef-9baf-e881620a1800   1Gi        RWO            Delete           Bound    default/pgdata-orders-db-1   standard       <unset>                          21s

NAME                                       STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   VOLUMEATTRIBUTESCLASS   AGE
persistentvolumeclaim/pgdata-orders-db-0   Bound    pvc-6c4251d1-76d8-4d5f-887a-30c080ecef97   1Gi        RWO            standard       <unset>                 3m44s
persistentvolumeclaim/pgdata-orders-db-1   Bound    pvc-ed97b72a-c656-4bef-9baf-e881620a1800   1Gi        RWO            standard       <unset>                 25s

NAME                         READY   AGE
statefulset.apps/orders-db   2/2     3m45s
```

## Paso 4: Aplicar la NetworkPolicy

+ **Aplicar la NetworkPolicy allow-order-service-to-db:** Esta política selecciona todos los pods con etiqueta app: orders-db, activa el filtrado de entrada (Ingress) y permite conexiones TCP al puerto 5432 únicamente desde pods que tengan la etiqueta app: order-service. Todo otro pod que intente entrar al puerto 5432 de orders-db quedará bloqueado.  

+ Archivo networkpolicy.yaml:
```YAML
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: allow-order-service-to-db
  namespace: default
spec:
  podSelector:
    matchLabels:
      app: orders-db
  policyTypes:
    - Ingress
  ingress:
    - from:
        - podSelector:
            matchLabels:
              app: order-service
      ports:
        - protocol: TCP
          port: 5432
```

+ Desplegamos:
```bash
kubectl apply -f networkpolicy.yaml
networkpolicy.networking.k8s.io/allow-order-service-to-db created

kubectl get networkpolicy allow-order-service-to-db
NAME                        POD-SELECTOR    AGE
allow-order-service-to-db   app=orders-db   10s
```
> Verification: kubectl get networkpolicy allow-order-service-to-db muestra la política creada en default con POD-SELECTOR app=orders-db.  

## Paso 5: prueba bloqueo de pods no autorizados

+ Usaremos la IP del pod orders-db-0 (o el nombre DNS orders-db-0.orders-db-headless.default.svc.cluster.local) para probar el puerto 5432 con nc (netcat) desde dos pods distintos.
```bash
# ver la IP primero
kubectl get pod orders-db-0 -o wide
NAME          READY   STATUS    RESTARTS   AGE   IP                NODE                 NOMINATED NODE   READINESS GATES
orders-db-0   1/1     Running   0          22m   192.168.106.194   k8s-calico-worker2   <none>           <none>

kubectl get pod orders-db-1 -o wide
NAME          READY   STATUS    RESTARTS   AGE   IP              NODE                NOMINATED NODE   READINESS GATES
orders-db-1   1/1     Running   0          18m   192.168.41.70   k8s-calico-worker   <none>           <none>
```

+ **Probar conexión desde un pod SIN etiqueta app=order-service (debe fallar):** Lanza un pod temporal llamado rogue-client sin la etiqueta app=order-service y prueba conectar al puerto 5432 con un timeout de 3 segundos:
```bash
kubectl run rogue-client --rm -it --image=busybox:1.36 --restart=Never -- nc -zv -w 3 192.168.106.194 5432
All commands and output from this session will be recorded in container logs, including credentials and sensitive information passed through the command prompt.
If you don't see a command prompt, try pressing enter.
nc: 192.168.106.194 (192.168.106.194:5432): Connection timed out
Session ended, resume using 'kubectl attach rogue-client -c rogue-client -n default -i -t' command
pod "rogue-client" deleted from default namespace
pod default/rogue-client terminated (Error)
```
> Verification: El comando no conecta y termina con error o timeout (sin open ni succeeded), porque rogue-client no tiene app: order-service.  

+ **Probar conexión desde un pod CON etiqueta app=order-service (debe funcionar):** Lanza un pod temporal llamado authorized-client con la etiqueta app=order-service y prueba conectar al mismo puerto 5432:
```bash
kubectl run rogue-client --rm -it --image=busybox:1.36 --restart=Never --labels="app=order-service" -- nc 
-zv -w 3 192.168.106.194 5432
192.168.106.194 (192.168.106.194:5432) open
pod "rogue-client" deleted from default namespace
```
> Verification: La conexión TCP al puerto 5432 tiene éxito (muestra open o succeeded y sale con código 0).  
> kubectl run <nombre>: crea un pod temporal para hacer una prueba rápida.  
> --rm -it: borra el pod automáticamente al terminar y conecta tu terminal interactiva a él.  
> --image=busybox:1.36: usa una imagen ligera de Linux que incluye utilidades básicas de red como nc.  
> --restart=Never: indica que es un pod de prueba único y no un controlador que deba reiniciarlo en bucle.  
> --labels="app=order-service": añade esa etiqueta al pod para que coincida con el from.podSelector de tu NetworkPolicy.  
> -- nc -zv -w 3 <IP> 5432: ejecuta nc (netcat) tras el -- para probar si el puerto 5432 está abierto (-z solo escanea sin enviar datos, -v da salida detallada, -w 3 espera máximo 3 segundos).  

## Paso 6: limpiar recursos

+ Limpiar recursos:
```bash
# Borrar la NetworkPolicy, el StatefulSet y el Headless Service
kubectl delete networkpolicy allow-order-service-to-db
kubectl delete statefulset orders-db
kubectl delete svc orders-db-headless
kubectl get networkpolicy,statefulset,svc

# Borrar el PVC y el Secret de orders-db si no los reutilizarás
kubectl delete pvc pgdata-orders-db-0
kubectl delete secret orders-db-secret
kubectl get pvc,pv,secret

# los nodos y los pods de Calico siguen Ready / Running para no tener que recrear el clúster
kubectl get nodes
NAME                       STATUS   ROLES           AGE    VERSION
k8s-calico-control-plane   Ready    control-plane   111m   v1.30.0
k8s-calico-worker          Ready    <none>          111m   v1.30.0
k8s-calico-worker2         Ready    <none>          111m   v1.30.0

kubectl get pods -n kube-system
NAME                                               READY   STATUS    RESTARTS   AGE
calico-kube-controllers-c574b4956-khgzz            1/1     Running   0          109m
calico-node-jdj6q                                  1/1     Running   0          109m
calico-node-qrfzh                                  1/1     Running   0          109m
calico-node-twjfm                                  1/1     Running   0          109m
```

## Resumen

+ Levantamos la base de datos orders-db (StatefulSet con su pod orders-db-0 escuchando en el puerto 5432), aplicamos una NetworkPolicy que solo deja pasar al puerto 5432 a los pods con la etiqueta app: order-service, y probamos con dos pods temporales: rogue-client (sin esa etiqueta, bloqueado con Connection timed out) y authorized-client (con --labels="app=order-service", conectado con open).

+ Pruebas:
    - **Paso 1 (rogue-client sin etiqueta):** intentó abrir una conexión TCP al puerto 5432 de 192.168.106.194 (la IP del pod orders-db-0). Como rogue-client no tiene app: order-service, Calico descartó los paquetes y tras 3 segundos (-w 3) devolvió Connection timed out. Luego --rm borró el pod temporal.
    - **Paso 2 (authorized-client con --labels="app=order-service"):** intentó lo mismo hacia 192.168.106.194:5432. Como sí tenía la etiqueta app: order-service, Calico permitió el tráfico y nc respondió open. Después --rm borró también este pod temporal.