# TICKET #5

## JIRA Ticket: PLAT-105 — Almacenamiento persistente (PersistentVolumeClaim) para una base de datos stateful (orders-db)

+ Tipo: Infraestructura / Persistencia de Datos
+ Prioridad: Alta
+ Entorno objetivo: Kind (k8s-cluster) / EKS

### Contexto de negocio y problema actual

+ order-service necesita persistir datos de pedidos en una base de datos (orders-db, por ejemplo PostgreSQL). Si se despliega sin almacenamiento persistente o usando solo el sistema de archivos efímero del contenedor, cada vez que el pod se reinicie, cambie de nodo o se reprograme, se perderían los datos almacenados en la base de datos.

### Requisitos técnicos

+ Definir un PersistentVolumeClaim (PVC) solicitando almacenamiento persistente (por ejemplo 1Gi o 2Gi con accessModes: [ReadWriteOnce]) usando el StorageClass por defecto de tu clúster Kind (o indicando uno existente).
+ Desplegar una base de datos ligera de prueba (por ejemplo postgres:16-alpine) montando ese PVC en su directorio de datos (/var/lib/postgresql/data) y configurando las credenciales básicas (como POSTGRES_PASSWORD vía Secret).
+ Comprobar que los datos escritos en la base de datos sobreviven al borrar/recrear el pod de base de datos.

### Criterios de aceptación (AC)

+ [ ] Existe un PersistentVolumeClaim en estado Bound (con su PersistentVolume aprovisionado automáticamente o vinculado en Kind).
+ [ ] La base de datos arranca Running y monta el PVC en /var/lib/postgresql/data.
+ [ ] Has insertado o creado un dato de prueba, borrado el pod de la base de datos y verificado tras recrearse que el dato persiste.

## Paso 1: el PVC

+ Revisando qué StorageClass se tiene disponible en tu clúster Kind (`kubectl get sc`):
```bash
kubectl get sc
NAME                 PROVISIONER             RECLAIMPOLICY   VOLUMEBINDINGMODE      ALLOWVOLUMEEXPANSION   AGE
standard (default)   rancher.io/local-path   Delete          WaitForFirstConsumer   false                  9d
```
> standard (default) con provisioner rancher.io/local-path: Kind usa local-path-provisioner, que crea almacenamiento backed por directorios en el nodo del clúster. Al tener (default), si omites storageClassName en el PVC (o pones standard), usará esta clase.  

> RECLAIMPOLICY: Delete: si borras el PVC, el PV y sus datos asociados se eliminan. Si solo borras el Pod, el PVC y el PV se mantienen, por lo que los datos sobreviven.  

> VOLUMEBINDINGMODE: WaitForFirstConsumer: el PV no se crea ni se enlaza (Bound) hasta que exista un Pod que consuma ese PVC y el scheduler elija el nodo donde ubicarlo. No extrañar si el PVC está en Pending justo tras kubectl apply -f pvc.yaml y pasa a Bound al crear el Pod de la base de datos.  

> StorageClass (standard): al tener WaitForFirstConsumer, el PersistentVolume no se crea/vincula hasta que un Pod que use ese PVC sea programado en un nodo. Además, con ReclaimPolicy: Delete, al borrar el PVC se borra también el volumen subyacente.  

+ **pvc.yaml (PersistentVolumeClaim):** Solicita 1Gi de almacenamiento en modo ReadWriteOnce (RWO, lectura/escritura por un único nodo) usando storageClassName: standard:
```YAML
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: orders-db-pvc
  labels:
    app: order-service
    namespace: default
spec:
  accessModes:
    - ReadWriteOnce
  storageClassName: standard # Opcional: especifica la clase de almacenamiento
  resources:
    requests:
      storage: 1Gi
```

![](pvc.png)  

![](pv.png)  

## Paso 2: Crear el deployment de la base de datos

+ **orders-db.yaml (Secret + Deployment de 1 réplica montando el PVC):** Crea un Secret para las credenciales de PostgreSQL y un Deployment de 1 réplica que monta orders-db-pvc en /var/lib/postgresql/data (con subPath: pgdata):
```YAML
apiVersion: v1
kind: Secret
metadata:
  name: orders-db-secret
  namespace: default
type: Opaque
stringData:
  POSTGRES_USER: orders_user
  POSTGRES_PASSWORD: changeme-lab-password
  POSTGRES_DB: orders_db
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: orders-db
  namespace: default
  labels:
    app: orders-db
spec:
  replicas: 1
  selector:
    matchLabels:
      app: orders-db
  template:
    metadata:
      labels:
        app: orders-db
    spec:
      containers:
        - name: orders-db
          image: postgres:16-alpine
          ports:
            - containerPort: 5432
          envFrom:
            - secretRef:
                name: orders-db-secret
          resources:
            requests:
              cpu: "100m"
              memory: "128Mi"
            limits:
              cpu: "500m"
              memory: "512Mi"
          volumeMounts:
            - name: pgdata-volume
              mountPath: /var/lib/postgresql/data
              subPath: pgdata
      volumes:
        - name: pgdata-volume
          persistentVolumeClaim:
            claimName: orders-db-pvc
```
> Variables de entorno de PostgreSQL: la imagen postgres:16-alpine necesita al menos POSTGRES_PASSWORD (y opcionalmente POSTGRES_USER / POSTGRES_DB) para inicializar la base de datos.  

> Subdirectorio de datos (subPath) en PostgreSQL: al montar un volumen en /var/lib/postgresql/data, en algunos entornos o volúmenes locales conviene usar subPath: pgdata para evitar que PostgreSQL falle si el directorio raíz del montaje contiene metadatos o carpetas como lost+found.  

## Paso 3: despliegue de pvc y bbdd

+ Desplegamos:
```bash
kubectl apply -f pvc.yaml -f orders-db.yaml
persistentvolumeclaim/orders-db-pvc created
secret/orders-db-secret created
deployment.apps/orders-db created
```
> El PV (PersistentVolume) es el recurso de almacenamiento en sí (por ejemplo, un volumen EBS en AWS o un directorio/disco gestionado por local-path en Kind).

> El PVC (PersistentVolumeClaim) es la petición que hace tu aplicación/equipo: "necesito 1Gi de almacenamiento ReadWriteOnce con la StorageClass standard".

> Por qué no se creó el PV a mano: porque tu StorageClass standard (rancher.io/local-path) tiene aprovisionamiento dinámico (provisioner: rancher.io/local-path). Cuando tú creas el PVC y el pod arranca (por tener WaitForFirstConsumer), Kubernetes crea automáticamente el PV (pvc-e54dd3ed-...) y lo ata (Bound) a tu PVC. Así evitas crear PVs manualmente uno a uno.

+ Comprobación:
```bash
kubectl get pvc orders-db-pvc
NAME            STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   VOLUMEATTRIBUTESCLASS   AGE
orders-db-pvc   Bound    pvc-e54dd3ed-0766-4851-89bd-c127afbe72f9   1Gi        RWO            standard       <unset>                 9s

kubectl get pods -l app=orders-db
NAME                         READY   STATUS    RESTARTS   AGE
orders-db-855d945c45-xmspz   1/1     Running   0          15s
```

## Paso 4: creamos registros en la base de datos

+ Creamos una tabla y registros:
```bash
kubectl exec -it orders-db-855d945c45-xmspz -- /bin/bash
orders-db-855d945c45-xmspz:/# psql -U orders_user -d orders_db

CREATE TABLE IF NOT EXISTS test_orders (id SERIAL PRIMARY KEY, item TEXT); INSERT INTO test_orders (item) VALUES ('pedido-persistente-1');
CREATE TABLE
INSERT 0 1
orders_db=# select * from test_orders;
 id |         item         
----+----------------------
  1 | pedido-persistente-1
(1 row)
```

## Paso 5: borramos pod y consultamos persistencia del volumen

+ Borramos pod de la base de datos y vemos que se crea uno nuevo pero se mantiene la persistencia de los datos de la base de datos:
```bash
kubectl delete pod orders-db-855d945c45-xmspz 
pod "orders-db-855d945c45-xmspz" deleted from default namespace

kubectl get pods -w
NAME                                             READY   STATUS    RESTARTS      AGE
orders-db-855d945c45-zf492                       1/1     Running   0             8s

kubectl exec -it orders-db-855d945c45-zf492 -- psql -U orders_user -d orders_db -c "SELECT * FROM test_orders;"
 id |         item         
----+----------------------
  1 | pedido-persistente-1
  2 | pedido-persistente-1
  3 | pedido-persistente-2
(3 rows)
```
> Los resultados confirman que la persistencia funciona de principio a fin: el PersistentVolumeClaim (orders-db-pvc) quedó Bound a un PersistentVolume (pvc-e54dd3ed-0766-4851-89bd-c127afbe72f9) de 1Gi en modo RWO, el pod de PostgreSQL arrancó 1/1 Running, guardaste 3 filas en test_orders, borramos el pod xmspz, el Deployment levantó un pod nuevo zf492 y las 3 filas seguían intactas.


## Paso 6: eliminación limpia de recursos

+ kubectl delete pvc orders-db-pvc (o kubectl delete -f pvc.yaml):
    - Borra el PersistentVolumeClaim orders-db-pvc.
    - Como tu StorageClass standard tiene ReclaimPolicy: Delete, al borrar el PVC Kubernetes también elimina automáticamente el PV (pvc-e54dd3ed-...) y los datos asociados en Kind. (Ojo: si hay un pod montando ese PVC, Kubernetes puede esperar a que el pod deje de usarlo antes de completar el borrado).

+ **kubectl delete -f orders-db.yaml y kubectl delete -f pvc.yaml:**
    - Elimina primero el Deployment y el Secret de orders-db (liberando el montaje del pod) y después elimina el PVC (y con él el PV por Delete). Es el orden más limpio si quieres evitar esperas mientras el pod suelta el volumen.

```bash
kubectl delete -f orders-db.yaml
kubectl get pods -l app=orders-db
No resources found in default namespace.

kubectl delete -f pvc.yaml
kubectl get pvc,pv
No resources found
```
> Verificación: kubectl get pods -l app=orders-db no devuelve pods activos.  
> Verificación: kubectl get pvc,pv confirma que orders-db-pvc y su PV asociado ya no existen.  

## Paso 7: lanzar todo con método STATEFULSET

+ En este laboratorio usamos un Deployment de 1 réplica para orders-db porque era una prueba rápida de un solo pod con un PVC ya creado. En producción, cuando una base de datos o sistema con estado necesita réplicas o mayor rigor operativo, se suele usar un StatefulSet por tres razones principales:
    - **Identidad de red y nombre estable (-0, -1, -2):** en un Deployment los pods tienen nombres aleatorios y cambian al recrearse. En un StatefulSet cada réplica conserva un nombre predecible (orders-db-0, orders-db-1) y un DNS estable.
    - **Un PVC dedicado por réplica (volumeClaimTemplates):** si tienes 3 réplicas en un StatefulSet, cada pod (0, 1, 2) obtiene su propio PVC y su propio disco (ReadWriteOnce), evitando que varias réplicas escriban a la vez en el mismo disco y corrompan los datos.
    - **Orden de arranque y parada:** StatefulSet crea y escala réplicas de forma ordenada (0 antes que 1, 1 antes que 2), algo clave en arquitecturas primario/réplica o clústeres con estado.

![](statefulset.png)  
> En el esquema se ve cómo cada réplica del StatefulSet (pod-0, pod-1) tiene su propio PersistentVolumeClaim y PersistentVolume enlazado, mientras un Headless Service expone las identidades de red de los pods.  

+ Fichero stateful-orders-db.yaml:
```YAML
apiVersion: v1
kind: Service
metadata:
  name: orders-db-headless
  namespace: default
spec:
  clusterIP: None
  selector:
    app: orders-db
  ports:
    - name: postgres
      port: 5432
      targetPort: 5432
---
apiVersion: apps/v1
kind: StatefulSet
metadata:
  name: orders-db
  namespace: default
spec:
  serviceName: orders-db-headless
  replicas: 2
  selector:
    matchLabels:
      app: orders-db
  template:
    metadata:
      labels:
        app: orders-db
    spec:
      containers:
        - name: orders-db
          image: postgres:16-alpine
          ports:
            - containerPort: 5432
              name: postgres
          envFrom:
            - secretRef:
                name: orders-db-secret
          resources:
            requests:
              cpu: "100m"
              memory: "128Mi"
            limits:
              cpu: "500m"
              memory: "512Mi"
          volumeMounts:
            - name: pgdata
              mountPath: /var/lib/postgresql/data
              subPath: pgdata
  volumeClaimTemplates:
    - metadata:
        name: pgdata
      spec:
        accessModes:
          - ReadWriteOnce
        storageClassName: standard
        resources:
          requests:
            storage: 1Gi
```
> serviceName: orders-db-headless + clusterIP: None: un Headless Service no asigna IP virtual de balanceo sino que registra las direcciones de los pods. Con ello cada pod obtiene un DNS predecible del tipo orders-db-0.orders-db-headless.default.svc.cluster.local.  

> Nombre del pod (orders-db-0): a diferencia de un Deployment (hash aleatorio), el primer pod siempre se llama orders-db-0, el segundo orders-db-1, etc.  

> volumeClaimTemplates: en lugar de apuntar a un único PVC compartido como en el Deployment anterior, StatefulSet usa esta plantilla para crear automáticamente un PVC por réplica llamado <template.metadata.name>-<pod-name> (en este caso pgdata-orders-db-0).  

> Qué pasa al escalar o borrar: si borras el pod orders-db-0, Kubernetes crea otro pod llamado orders-db-0 y le vuelve a montar exactamente su PVC pgdata-orders-db-0. Si borras el StatefulSet, los PVC creados por volumeClaimTemplates no se borran automáticamente por seguridad de datos (tendrías que borrarlos tú explícitamente si quieres liberar el disco).  

+ Despliegue y comprobación:
```bash
kubectl get statefulset,po,pvc -l app=orders-db
NAME              READY   STATUS                       RESTARTS   AGE
pod/orders-db-0   0/1     CreateContainerConfigError   0          48s

NAME                                       STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   VOLUMEATTRIBUTESCLASS   AGE
persistentvolumeclaim/pgdata-orders-db-0   Bound    pvc-98d81139-c33d-4af1-86f7-aa3db3492b87   1Gi        RWO            standard       <unset>                 48s

# creamos el secreto manualmente para el funcionamiento
kubectl create secret generic orders-db-secret \
  --from-literal=POSTGRES_USER=orders_user \
  --from-literal=POSTGRES_PASSWORD=changeme-lab-password \
  --from-literal=POSTGRES_DB=orders_db

kubectl apply -f statefulset-orders-db.yaml
kubectl get statefulset,pods,pvc -l app=orders-db
NAME              READY   STATUS    RESTARTS   AGE
pod/orders-db-0   1/1     Running   0          6m34s
pod/orders-db-1   1/1     Running   0          75s

NAME                                       STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   VOLUMEATTRIBUTESCLASS   AGE
persistentvolumeclaim/pgdata-orders-db-0   Bound    pvc-98d81139-c33d-4af1-86f7-aa3db3492b87   1Gi        RWO            standard       <unset>                 6m34s
persistentvolumeclaim/pgdata-orders-db-1   Bound    pvc-3b3b252e-1061-478c-881b-9cc4ac4b76be   1Gi        RWO            standard       <unset>                 75s
```
> El PersistentVolumeClaim pgdata-orders-db-0 ya se creó y quedó Bound a un PersistentVolume de 1Gi (RWO), pero pod/orders-db-0 está en CreateContainerConfigError. Ese estado ocurre cuando Kubernetes no puede preparar la configuración del contenedor antes de arrancarlo —casi siempre porque falta el Secret orders-db-secret (porque se borró al hacer kubectl delete -f orders-db.yaml en el paso anterior) o porque hay un error de referencia/clave en envFrom.  

![](statefulset2.png)  
> En el diagrama se ve la diferencia clave: en un StatefulSet, cada pod (-0, -1, -2) tiene identidad fija y su propio PVC y PV aislados.  

+ En un StatefulSet: en lugar de volumes: persistentVolumeClaim:, defines volumeClaimTemplates dentro del propio StatefulSet. Esa plantilla actúa como una "fábrica de PVCs":
    - Para orders-db-0 crea el PVC pgdata-orders-db-0 (1Gi).
    - Para orders-db-1 crea el PVC pgdata-orders-db-1 (1Gi).
    - Si orders-db-1 muere y vuelve a nacer, Kubernetes lo vuelve a llamar orders-db-1 y lo vuelve a conectar a pgdata-orders-db-1, nunca al disco de orders-db-0.

+ Vemos como al borrar un pod la persistencia se mantiene:
```bash
kubectl exec -it orders-db-0 -- psql -U orders_user -d orders_db -c \
  "CREATE TABLE demo (id INT, origen TEXT); INSERT INTO demo VALUES (1, 'desde-pod-0');"
CREATE TABLE
INSERT 0 1

kubectl delete pod orders-db-0
pod "orders-db-0" deleted from default namespace

kubectl get pods -l app=orders-db -w
NAME          READY   STATUS    RESTARTS   AGE
orders-db-0   1/1     Running   0          4s
orders-db-1   1/1     Running   0          3m14s

kubectl exec -it orders-db-0 -- psql -U orders_user -d orders_db -c "SELECT * FROM demo;"
 id |   origen    
----+-------------
  1 | desde-pod-0
(1 row)
```

+ Borramos recursos:
```bash
kubectl delete -f statefulset-orders-db.yaml
kubectl delete pvc pgdata-orders-db-0 pgdata-orders-db-1
kubectl delete secrets orders-db-secret
```

## Resumen

![](diagrama.png)  
> El diagrama muestra cómo el pod no habla directamente con el disco físico, sino que pide almacenamiento mediante un PVC, y Kubernetes enlaza ese PVC con un PV respaldado por el almacenamiento real.  

+ Vemos el reclamo de PV y PVC:
```bash
kubectl get sc
NAME                 PROVISIONER             RECLAIMPOLICY   VOLUMEBINDINGMODE      ALLOWVOLUMEEXPANSION   AGE
standard (default)   rancher.io/local-path   Delete          WaitForFirstConsumer   false                  9d

kubectl get pvc
NAME            STATUS   VOLUME                                     CAPACITY   ACCESS MODES   STORAGECLASS   VOLUMEATTRIBUTESCLASS   AGE
orders-db-pvc   Bound    pvc-e54dd3ed-0766-4851-89bd-c127afbe72f9   1Gi        RWO            standard       <unset>                 17m

kubectl get pv
NAME                                       CAPACITY   ACCESS MODES   RECLAIM POLICY   STATUS   CLAIM                   STORAGECLASS   VOLUMEATTRIBUTESCLASS   REASON   AGE
pvc-e54dd3ed-0766-4851-89bd-c127afbe72f9   1Gi        RWO            Delete           Bound    default/orders-db-pvc   standard       <unset>                          20m
```
> ReclaimPolicy: Delete: significa que si borras el PVC (kubectl delete pvc orders-db-pvc), Kubernetes borrará también el PV y los datos asociados (en Kind, el directorio de datos local del nodo). En cambio, borrar el Pod (kubectl delete pod ...) NO borra el PVC ni el PV, por eso tus datos sobrevivieron.  

> ReclaimPolicy: Retain: si en algún entorno usas un PV o StorageClass con Retain, al borrar el PVC el PV no se elimina automáticamente y los datos se conservan (pero el PV queda en Released y requiere intervención manual de un administrador para limpiarlo o reutilizarlo).  

> VolumeBindingMode: WaitForFirstConsumer: retrasa la creación/vinculación del PV hasta que exista un Pod que use el PVC y el scheduler elija en qué nodo ubicarlo. Esto es crucial para volúmenes ligados a un nodo o a una zona de disponibilidad (AZ) concreta en AWS EBS, para que el pod y el disco queden en la misma AZ.  

> AccessModes (RWO vs RWX): ReadWriteOnce (RWO) permite montaje de lectura/escritura en un único nodo (típico de discos de bloque como AWS EBS o local-path). Si necesitas que varios pods en distintos nodos lean y escriban a la vez, se usan sistemas de archivos compartidos en red (como EFS en AWS) con ReadWriteMany (RWX).  

+ Comprobación del montaje dentro del pod de PostgreSQL:
```bash
kubectl exec -it orders-db-855d945c45-zf492 -- df -h /var/lib/postgresql/data
Filesystem                Size      Used Available Use% Mounted on
/dev/sdd               1006.9G     53.7G    901.9G   6% /etc/hosts
```

+ Diferencia entre el volumen de orders-db y los volúmenes de order-service:
    - **Volúmenes en order-service (config-volume y secret-volume):**
        + Están respaldados por objetos de configuración de Kubernetes (ConfigMap y Secret), no por un disco persistente.
        + Se montan con readOnly: true para entregar archivos de configuración o secretos al contenedor.
        + Si borras los pods, no hay datos de usuario que perder porque la fuente de verdad está en el ConfigMap/Secret (o en la app/base de datos).
    - **Volumen en orders-db (pgdata-volume -> orders-db-pvc):**
        + Está respaldado por un PersistentVolumeClaim (PVC) enlazado a un PersistentVolume (PV) de 1Gi (ReadWriteOnce).
        + Es almacenamiento de bloque/datos de lectura y escritura para PostgreSQL (/var/lib/postgresql/data).
        + Su ciclo de vida es independiente del Pod: si el pod de orders-db muere o se recrea, el PVC y su PV siguen existiendo y conservan las tablas y filas.