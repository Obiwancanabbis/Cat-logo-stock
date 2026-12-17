# Validación de entrega — 17 de diciembre de 2026

Resultado: **10 pruebas de backend aprobadas y 1 flujo de navegador aprobado**.

Backend:

1. Reenvío idempotente y suma del mismo SKU en distintas ubicaciones.
2. Cinco peticiones concurrentes repetidas y cinco ingresos independientes.
3. Corrección, conflicto de versión, eliminación lógica y auditoría.
4. SKU desconocido, ingreso manual y revalidación al importar maestro.
5. Permisos de administrador/trabajador, asignación y edición de registros ajenos.
6. Cantidad/celda inválidas e importación atómica de maestro con duplicados.
7. Excel conserva ceros iniciales y textos; payload de Sheets evita fórmulas.
8. Límite de intentos de login y protección de peticiones de escritura.
9. Exportación a Sheets con timeout simulado, reintento y cambios durante envío.
10. Archivo CSV vacío y fecha de captura sin zona horaria rechazados.

Navegador Chromium, viewport 390 × 844:

- Login y carga de área/maestro.
- Preparación local de recursos OCR.
- Lectura de SKU ABC-123 desde una imagen sintética estando offline.
- Guardado de 7 unidades, recarga sin red y conservación de la cola.
- Reconexión, envío y reenvío: queda un único registro de 7 unidades, método OCR.
- Apertura de administración sin desbordamiento horizontal ni errores de JavaScript.

El comando `npm audit --omit=dev` no informó vulnerabilidades de dependencias de ejecución en esta comprobación. Esto no sustituye una auditoría de seguridad del sistema.

No verificado: autenticación real en Google Cloud, entrega a una planilla real, despliegue Docker/HTTPS en un servidor público, cámaras/teléfonos físicos Android e iPhone, precisión sobre las etiquetas reales de la empresa, carga de miles de registros, restauración operativa de backups e integración con el sistema de stock corporativo.

Los ensayos Google usan transporte simulado, no credenciales de la empresa. El test OCR comprueba funcionamiento y recursos offline con una imagen clara; no mide precisión o velocidad en terreno.
