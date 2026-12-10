# TICKET #2

## JIRA Ticket: PLAT-102 — Configuración y secretos en Kubernetes (ConfigMap y Secret) para order-service

+ Tipo: Configuración / Seguridad
+ Prioridad: Alta
+ Entorno objetivo: Kind / EKS (manifiestos Kubernetes / Helm)

![](diagrama.png)  

### Contexto de negocio y problema actual

+ En tu main.py ya tienes ENVIRONMENT = os.getenv("APP_ENV", "local"). Además, el equipo de Pedidos necesita pasar a order-service configuración no sensible (como el entorno staging/prod y el nivel de log) y credenciales sensibles (como una clave de API externa o conexión de servicio, por ejemplo ORDER_API_KEY) sin hardcodear valores en el código ni en la imagen Docker.

### Requisitos técnicos

+ Definir un ConfigMap para variables de configuración no sensibles (APP_ENV, LOG_LEVEL, etc.).
+ Definir un Secret para datos sensibles (por ejemplo ORDER_API_KEY o DB_PASSWORD).
+ Exponer estos valores dentro del Deployment de order-service (inyectando variables de entorno desde ConfigMap y Secret, y/o montando un volumen donde aplique).
+ Mantener el contexto de seguridad del contenedor (usuario no-root).

### Criterios de aceptación (AC)

+ [ ] Tienes definidos los manifiestos de ConfigMap, Secret y Deployment para order-service.
+ [ ] El contenedor recibe APP_ENV desde el ConfigMap y al menos un valor sensible desde el Secret (sin valores sensibles escritos en plano dentro del Deployment).
+ [ ] Has verificado en tu clúster (Kind/EKS) que los recursos existen y que la variable/secreto llega al pod (p. ej. con kubectl get configmap,secret,deploy,po y comprobando variables o /healthz / /).

## Paso 1: creamos el configmap

+ **ConfigMap:** Datos de configuración no sensibles (entorno, niveles de log, puertos o flags de comportamiento).

+ El fichero:
```YAML
apiVersion: v1
kind: ConfigMap
metadata:
  name: order-config
  namespace: default
data:
  APP_ENV: "production"
  LOG_LEVEL: "info"
  PORT: "8000"
```

## Paso 2: creamos el secret

+ **Secret:** Datos sensibles (claves de API, contraseñas, tokens). Ojo: en Kubernetes un Secret estándar va codificado en Base64 (no cifrado por sí solo salvo que configures cifrado en reposo / KMS), por lo que en repositorios reales se suele usar External Secrets / Sealed Secrets / SOPS, aunque para este ticket crearemos un Secret de Kubernetes y codificaremos sus valores en Base64.

+ Codificar secretos:
```bash
# Codificar la clave de la API
echo -n "mi-clave-secreta-demo-123" | base64
# Resultado: bWktY2xhdmUtc2VjcmV0YS1kZW1vLTEyMw==

# Codificar la contraseña de la base de datos
echo -n "whsec-prueba-456" | base64
# Resultado: d2hzZWMtcHJ1ZWJhLTQ1Ng==
```
> Utiliza siempre el parámetro -n en echo. De lo contrario, se añadirá un salto de línea (\n) al final del texto y la clave codificada incluirá ese carácter extra, provocando errores de autenticación en tu aplicación.

+ El fichero:
```YAML
apiVersion: v1
kind: Secret
metadata:
  name: order-secret
  namespace: default
type: Opaque
data:
  ORDER_API_KEY: xxxxxxxxxxxxxxxxxxxxxxxx
  PAYMENT_WEBHOOK_SECRET: xxxxxxxxxxxxxxxxxxxxxx
```

### Secreto en produccion

+ en AWS Secrets Manager tienes un secreto llamado prod/order-service/credentials con un JSON como:
```bash
{
  "ORDER_API_KEY": "mi-clave-secreta-demo-123",
  "PAYMENT_WEBHOOK_SECRET": "whsec-prueba-456"
}
```

+ El yaml seria:
```YAML
apiVersion: external-secrets.io/v1
kind: ClusterSecretStore
metadata:
  name: aws-secretsmanager
spec:
  provider:
    aws:
      service: SecretsManager
      region: eu-west-1
---
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: order-secret
  namespace: default
spec:
  refreshInterval: 1h
  secretStoreRef:
    name: aws-secretsmanager
    kind: ClusterSecretStore
  target:
    name: order-secret
    creationPolicy: Owner
  data:
    - secretKey: ORDER_API_KEY
      remoteRef:
        key: prod/order-service/credentials
        property: ORDER_API_KEY
    - secretKey: PAYMENT_WEBHOOK_SECRET
      remoteRef:
        key: prod/order-service/credentials
        property: PAYMENT_WEBHOOK_SECRET
```
> ClusterSecretStore: define cómo conectarse a AWS Secrets Manager a nivel de clúster (region, service: SecretsManager).  

> ExternalSecret: indica cada cuánto revisa cambios (refreshInterval: 1h), qué clave de AWS lee (remoteRef.key y property dentro del JSON) y qué Secret de Kubernetes debe generar o mantener (target.name: order-secret).  

> Matiz operativo: si rotas un secreto en AWS, ESO actualiza el Secret de Kubernetes, pero las variables de entorno inyectadas al arrancar el contenedor no cambian en caliente hasta reiniciar/renovar pods (o usar un mecanismo de recarga).  

+ Paso a paso para configurarlo en AWS:
    - Crear el secreto en AWS Secrets Manager: crea el secreto (por ejemplo prod/order-service/credentials) con sus pares clave-valor JSON y clave KMS (por defecto usa la clave gestionada de Secrets Manager o una KMS propia).
    - Crear política y rol IAM con mínimo privilegio: crea una política IAM que permita leer únicamente ese secreto (secretsmanager:GetSecretValue y secretsmanager:DescribeSecret acotados al ARN del secreto prod/order-service/*) y asóciala a un rol IAM.
    - Vincular identidad al pod de ESO en EKS: en producción en EKS se usa IRSA (IAM Roles for Service Accounts) o EKS Pod Identity para que el ServiceAccount del controlador de ESO asuma el rol IAM sin guardar AWS_ACCESS_KEY_ID ni AWS_SECRET_ACCESS_KEY estáticos en el clúster. (En un lab local en Kind sin IRSA, a veces se prueban credenciales temporales de lab, pero en producción siempre se evita credenciales estáticas).
    - Instalar External Secrets Operator en el clúster: se instala mediante Helm (o gestionado vía ArgoCD) y se comprueba que sus pods y CRDs (ClusterSecretStore, ExternalSecret) estén activos.
    - Aplicar ClusterSecretStore y ExternalSecret: al aplicarlos, ESO consulta AWS Secrets Manager, crea el Secret order-secret en default y lo mantiene sincronizado; puedes verificarlo con kubectl get externalsecret,secret y kubectl describe externalsecret order-secret.


## Paso 3: creamos el deployment inyectando configmap y secret

+ Piénsalo como tener una unidad o fuente de datos a nivel de Pod (volumes) y luego enchufarla/montarla dentro de un contenedor concreto en una ruta (volumeMounts):
    - volumes (a nivel de Pod: spec.template.spec.volumes): Declaras qué volumen existe en el Pod y de dónde saca sus datos (por ejemplo, de order-config o de order-secret). Le das un nombre, como config-volume o secret-volume.
    - volumeMounts (a nivel de contenedor: spec.template.spec.containers[].volumeMounts): Le dices al contenedor order-service que tome el volumen llamado config-volume y lo haga visible dentro del sistema de archivos del contenedor en mountPath: /app/config (y secret-volume en mountPath: /app/secrets).
    - ¿Qué aparece dentro de /app/config y /app/secrets? Cada clave del ConfigMap o del Secret aparece como un archivo (por ejemplo /app/config/APP_ENV con el texto production, o /app/secrets/ORDER_API_KEY). Con readOnly: true evitas que el proceso del contenedor modifique esos archivos.

+ En Kubernetes puedes poner securityContext:
    - A nivel de Pod (spec.securityContext): afecta a todo el Pod (por ejemplo runAsNonRoot: true, runAsUser: 10001, runAsGroup: 10001).
    - A nivel de contenedor (spec.containers[].securityContext): afecta a ese contenedor concreto (por ejemplo allowPrivilegeEscalation: false, capabilities: { drop: ["ALL"] }).

+ Fichero deployment.yaml:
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
      # Definición de los volúmenes enlazados a ConfigMap y Secret
      volumes:
        - name: config-volume
          configMap:
            name: order-config
        - name: secret-volume
          secret:
            secretName: order-secret
```
> runAsNonRoot: true: obliga a Kubernetes a rechazar o no arrancar el contenedor si el usuario final efectivo tiene UID 0 (root). Si la imagen no define un usuario no-root y no pones runAsUser, el pod no arranca.  

> runAsUser: 10001 y runAsGroup: 10001: fijan de forma explícita el UID y el GID numérico con el que corre el proceso. Coinciden con 10001 que creaste en el Dockerfile (appuser / appgroup), para que no haya dudas ni desajustes.  

> allowPrivilegeEscalation: false: impide que un proceso hijo dentro del contenedor adquiera más privilegios de los que tenía al arrancar (por ejemplo, bloqueando binarios setuid que intenten escalar permisos).  

> capabilities: drop: ["ALL"]: en Linux, el privilegio root se divide en capabilities (como NET_ADMIN, SYS_TIME, CHOWN, etc.). Quitar ALL reduce drásticamente lo que puede hacer el contenedor si sufre una vulnerabilidad; solo añadirías alguna puntual si la app lo exige.  

![](deployment.png)  


## Paso 4: desplegarlo en el cluster kind

+ Desplegamos los ficheros:
```bash
kubectl apply -f configmap.yaml -f secret.yaml -f deployment.yaml
configmap/order-config created
secret/order-secret created
deployment.apps/order-service created

kubectl get configmap,secret,deploy,po
NAME                         DATA   AGE
configmap/order-config       3      8s

NAME                                      TYPE                 DATA   AGE
secret/order-secret                       Opaque               2      8s

NAME                                            READY   UP-TO-DATE   AVAILABLE   AGE
deployment.apps/order-service                   2/2     2            2           8s

NAME                                                 READY   STATUS    RESTARTS        AGE
pod/order-service-7f59fc4d6c-b9m2l                   1/1     Running   0               8s
pod/order-service-7f59fc4d6c-bwxmd                   1/1     Running   0               8s
```

![](deployment.png)  
> metadata.labels (en el Deployment): etiqueta al propio objeto Deployment (útil para filtrar o agrupar deployments, por ejemplo kubectl get deploy -l app=order-service).  

> spec.selector.matchLabels: es la regla que usa el controlador del Deployment (a través de su ReplicaSet) para saber qué pods le pertenecen y contar cuántas réplicas hay vivas. Es inmutable una vez creado el Deployment y debe coincidir con las etiquetas del template.  

> spec.template.metadata.labels: son las etiquetas que se ponen a cada Pod creado a partir de esa plantilla. Tienen que cumplir matchLabels (y también sirven para que un Service o una NetworkPolicy seleccionen esos pods).  

## Resumen

+ Configuración no sensible (ConfigMap): creaste order-config (APP_ENV, LOG_LEVEL, PORT) para separar configuración de entorno del código y la imagen.

+ Datos sensibles (Secret): creaste order-secret (ORDER_API_KEY, PAYMENT_WEBHOOK_SECRET) codificados en Base64 (sin saltos de línea extra) y entendiste por qué en producción se delega a gestores externos o cifrado en Git en vez de dejar Base64 en el repo.

+ Despliegue y hardening en Kind: desplegaste order-service (2 réplicas) usando order-service:test con imagePullPolicy: Never, inyectaste variables vía envFrom, montaste volúmenes en /app/config y /app/secrets (readOnly: true), y aplicaste securityContext no-root (10001:10001, runAsNonRoot: true, allowPrivilegeEscalation: false, capabilities.drop: ["ALL"]).

+ Verificación: comprobaste 2/2 pods Running, valores inyectados en variables de entorno (printenv) y archivos montados (ls -la /app/config /app/secrets).