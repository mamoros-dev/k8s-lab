# Tickets de ejemplo incidencias de Docker / Kubernetes

## Los 10 tickets deben cubrir progresivamente:

+ **Ticket 1:** Hardening de Dockerfile (multi-stage build + usuario no-root + reducción de tamaño).
+ **Ticket 2:** Gestión de secretos y configuración (ConfigMaps y Secrets inyectados como variables/volúmenes).
+ **Ticket 3:** Estabilidad y recursos (Requests, Limits, ReadinessProbe y LivenessProbe).
+ **Ticket 4:** Auto-escalado bajo carga (Horizontal Pod Autoscaler - HPA + Metrics Server).
+ **Ticket 5:** Almacenamiento persistente (PersistentVolumeClaim para una base de datos stateful).
+ **Ticket 6:** Seguridad de red (NetworkPolicy para aislar el acceso a la base de datos).
+ **Ticket 7:** Troubleshooting de emergencia en Producción (me das un escenario roto con CrashLoopBackOff / OOMKilled / ImagePullBackOff para diagnosticar).
+ **Ticket 8:** Pipeline CI con calidad (GitHub Actions que ejecute tests unitarios con pytest antes de construir la imagen).
+ **Ticket 9:** Despliegue avanzado con Helm (añadir dependencias sub-chart como Redis y hooks).
+ **Ticket 10:** Observabilidad personalizada (exponer /metrics en FastAPI + ServiceMonitor para Prometheus).