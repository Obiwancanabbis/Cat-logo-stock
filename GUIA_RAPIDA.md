# Bodega Clara — inicio rápido

## Lo que recibiste

Una app web instalable para contar repuestos por área/celda, con usuarios, administración, OCR del SKU impreso, funcionamiento sin señal y sincronización a Google Sheets. El código está separado por archivos dentro del ZIP.

No está publicada todavía. El proyecto incluye los pasos completos en `README.md` para publicarla con HTTPS y conectarla a una planilla de la empresa.

## Preparación del encargado

1. Instalar/publicar siguiendo `README.md`. Definir una clave propia para el administrador.
2. Conectar una planilla nueva de Google Sheets mediante una cuenta de servicio.
3. Crear entre 3 y 5 usuarios, cada uno con clave individual.
4. Importar el maestro CSV con las columnas `sku,descripcion`. SKU como texto.
5. Crear áreas con nombre real de estante, descripción y cuadrícula. 1 × 1 si trabajan solo por área.
6. Asignar trabajadores. Preferir áreas distintas; si comparten, repartir celdas antes de entrar.
7. Compartir el enlace HTTPS con usuario y clave.

## Preparación de cada teléfono

1. Abrir el enlace e instalar en la pantalla de inicio.
2. Iniciar sesión con conexión.
3. Pulsar “Preparar OCR sin conexión” y esperar confirmación.
4. Probar una etiqueta real y un registro en modo avión antes de comenzar el conteo.

## Conteo

**Área → Celda → Foto del SKU → Validar descripción → Cantidad adicional → Confirmar.**

Si aparece el mismo SKU después en otra área, vuelve a ingresarlo allí: el resumen suma ambas ubicaciones. Si solo estás corrigiendo la cifra anterior, usa “Corregir”; no hagas otro ingreso adicional.

SKU no encontrado: ingreso manual, pendiente de validación. Se valida al incorporarlo al maestro.

**Sin señal:** se guarda en el teléfono. Al reconectar, abrir la app y revisar que el contador de pendientes llegue a cero. No desinstalar ni borrar datos antes de sincronizar.

## Panel y Excel

Administración permite usuarios/claves, asignaciones, carga de maestro, resumen de stock, auditoría y descarga directa `.xlsx`. Las correcciones se hacen dentro de cada celda.

Sheets se actualiza aproximadamente cada 15 segundos mientras hay conexión y el servicio responde. Tiene Registros, Resumen_SKU, Resumen_Ubicacion y Auditoria. La planilla es una copia: no corregir inventario directamente en ella.

## Antes de empezar con mercadería real

- Probar las etiquetas y cámaras reales; OCR puede confundir caracteres.
- Acordar qué persona cuenta cada celda. La app no distingue si dos personas contaron la misma caja física.
- Confirmar envío a Sheets, corrección y eliminación auditada.
- Crear un respaldo de la base y comprobar que se puede restaurar.
- Este conteo aún no modifica el sistema de stock de la compañía. Esa integración requiere conocer el sistema y aprobar cómo se carga el saldo inicial.
