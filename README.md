# Bodega Clara — aplicación para reorganizar repuestos

Versión inicial funcional, con código por archivos, para 3–5 trabajadores. Incluye PWA, usuarios y claves, administración, áreas y cuadrículas, lectura de SKU impreso con OCR, captura sin señal, sincronización, auditoría, Google Sheets y descarga de Excel.

**Estado de entrega:** probada localmente. No está publicada en internet ni conectada a una cuenta Google de la empresa. Es necesario configurar un servidor, un dominio y las credenciales indicadas abajo. No se incluyen usuarios de producción, claves de Google ni datos reales.

## Decisiones adoptadas

- El encargado crea cada usuario con una clave de al menos 8 caracteres y asigna áreas. El trabajador inicia sesión y ve sus áreas. No hay registro público.
- Cada ingreso **suma unidades adicionales**. Ejemplo: 5 en Área A/A1 y después 3 en Área B/C2 producen 8 unidades totales del SKU, con ambas ubicaciones conservadas.
- Corregir cambia la cantidad total de **un registro**, no la de todo el SKU. Eliminar quita su aporte del resumen y conserva el registro y su auditoría.
- Las etiquetas tienen texto: el lector usa una fotografía enfocada del SKU. No se implementó lector de barras porque se confirmó SKU impreso. “OCR” aparece como método separado de “manual”.
- Siempre hay confirmación humana. No se sustituyen automáticamente O/0, I/1 ni otros caracteres ambiguos.
- Un SKU desconocido requiere confirmación adicional, queda como manual y pendiente. Los resúmenes separan unidades pendientes de las validadas. Al incorporar ese SKU al maestro, se revalida con un evento de auditoría.
- Las áreas pueden tener cuadrícula (ej. 3 × 4 → A1…C4) o 1 × 1 para registrar directamente en un área existente. Sus dimensiones no se modifican después de crearla para no invalidar ubicaciones capturadas sin conexión.
- Este es el **stock contado de una reorganización**, inicialmente vacío. No mezclar campañas ni volver a contar el mismo inventario como si fuera un nuevo ingreso. No hay compras, ventas ni movimientos del ERP incorporados todavía.

## Arquitectura, en palabras simples

| Parte | Tecnología | Para qué sirve |
|---|---|---|
| Pantalla móvil instalable | HTML, CSS, JavaScript y PWA | Abre con un enlace; no necesita tienda. Interfaz en español con controles grandes. |
| Memoria del teléfono | IndexedDB + service worker | Guarda operaciones y la pantalla sin señal. Cada operación tiene un UUID único. |
| Lectura de texto | Tesseract.js 6, archivos locales | Lee la foto en el teléfono. Las fotos no se envían al servidor. Se puede preparar para uso sin conexión. |
| Servidor | Python + FastAPI | Comprueba usuario, área, SKU, cantidad y permisos. |
| Base central | SQLite en modo WAL, transacciones | Conserva registros, versiones e historial. Apropiado para este piloto de 3–5 trabajadores con una sola instancia. |
| Planilla compartida | Google Sheets API | Un único proceso actualiza una copia consistente aproximadamente cada 15 segundos con conexión. |
| Publicación | Docker Compose + Caddy | Sirve la app con HTTPS y mantiene el disco de datos. |

Recomiendo **Google Sheets como vista compartida y exportación**, considerando que probablemente ya lo usan. La confiabilidad al escribir desde varios teléfonos viene de la base central: los trabajadores no escriben directamente en las celdas de Sheets. Un único sincronizador prepara todas las hojas desde la misma versión de la base y las publica en una petición por lote. Repetir el envío no agrega filas duplicadas.

SQLite no se comparte por una carpeta de red y no admite aquí múltiples réplicas de la aplicación. Mantén **un contenedor de app y un proceso Uvicorn**. Para muchos más trabajadores, alta disponibilidad o un volumen grande y continuo, migrar a PostgreSQL y a exportación incremental. No se ha realizado un ensayo de carga de una bodega completa.

## 1. Probar en tu computador

Necesitas Python 3.12 y Node.js 22 o superior. Descomprime el proyecto y abre una terminal en esta carpeta.

**Windows PowerShell:**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
npm ci --ignore-scripts
npm run assets
$env:ADMIN_USER="admin"
$env:ADMIN_PASSWORD="Escribe-aqui-tu-clave-propia"
$env:COOKIE_SECURE="false"
python -m uvicorn server:app --host 127.0.0.1 --port 8000 --workers 1
```

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
npm ci --ignore-scripts
npm run assets
export ADMIN_USER=admin
export ADMIN_PASSWORD='Escribe-aqui-tu-clave-propia'
export COOKIE_SECURE=false
python -m uvicorn server:app --host 127.0.0.1 --port 8000 --workers 1
```

Abre `http://localhost:8000`. Entra con `admin` y la clave que definiste. El administrador inicial solo se crea cuando la base está vacía; cambiar la variable después **no cambia** su clave. Usa “Usuarios y acceso” para cambiarla.

Esta dirección funciona solamente en tu computador. Para los teléfonos usa el despliegue HTTPS siguiente: una IP local por HTTP normalmente no permite la PWA y las funciones offline del navegador. `COOKIE_SECURE=false` es únicamente para la prueba en localhost.

## 2. Publicar para los trabajadores

Necesitas un servidor Linux con Docker y el complemento Docker Compose, disco persistente y un dominio/subdominio de la empresa. Como punto de partida para el piloto: 1–2 CPU y 2 GB de RAM; verificar rendimiento con el maestro real. El OCR se ejecuta en los teléfonos.

1. Copia esta carpeta al servidor, por ejemplo `/opt/bodega-app`. No publiques `.env`, `secrets` ni la base en una web o repositorio público.
2. En el DNS del dominio crea un registro **A** para `bodega.tuempresa.cl` con la IP pública del servidor. Si usas AAAA, debe apuntar también a ese servidor con IPv6 operativo.
3. Permite conexiones entrantes a los puertos 80 y 443. No expongas el 8000 a internet.
4. Desde la carpeta del proyecto:

```bash
mkdir -p secrets
cp .env.example .env
```

5. Edita `.env`: reemplaza `DOMAIN` por el dominio real y `ADMIN_PASSWORD` por una clave privada. Deja `GOOGLE_SHEET_ID` vacío hasta configurar Google. El archivo `.env` se usa automáticamente con Docker Compose; la ejecución Python local no lo lee por sí sola.
6. Inicia:

```bash
docker compose up -d --build
docker compose logs --tail=50 app caddy
```

7. Abre `https://bodega.tuempresa.cl`. Caddy solicita el certificado HTTPS automáticamente cuando el DNS y los puertos están correctos. Entra como administrador.
8. Comprueba que puedes recargar, ingresar datos y volver a entrar. Prueba con dos teléfonos antes de usar stock real.

Los registros sobreviven a un reinicio/reconstrucción gracias al volumen `bodega_data`. **No ejecutes `docker compose down -v`: elimina los volúmenes.** No ejecutes la misma instalación con múltiples réplicas ni dos sincronizadores hacia la misma planilla.

## 3. Conectar Google Sheets

La app funciona y permite descargar `.xlsx` aunque Sheets aún no esté configurado. Para el requisito de planilla compartida automática, completa estos pasos:

1. En [Google Cloud Console](https://console.cloud.google.com/), crea o elige un proyecto de la empresa.
2. Activa **Google Sheets API** en “APIs y servicios”.
3. En “IAM y administración → Cuentas de servicio”, crea una cuenta para esta aplicación. No necesita ser administrador del proyecto ni tener un rol amplio.
4. En esa cuenta, “Claves → Agregar clave → Crear clave nueva → JSON”. Guarda el archivo como `secrets/google-service-account.json`. Si la política de tu organización bloquea claves JSON, pide al administrador de Google Cloud un mecanismo autorizado; no desactives esa política para este piloto.
5. Crea una **planilla nueva dedicada a Bodega Clara** en Google Sheets.
6. Comparte esa planilla como **Editor** con el correo `client_email` del JSON. Compartir con esa cuenta técnica no la hace pública. Comparte con los encargados humanos como lectores para que no alteren la copia.
7. Copia el ID de la URL: en `https://docs.google.com/spreadsheets/d/ID_AQUI/edit`, toma solo `ID_AQUI`.
8. Pon ese valor en `GOOGLE_SHEET_ID` dentro de `.env`.
9. El contenedor corre como UID 10001. En Linux concede acceso solo a ese usuario:

```bash
sudo chown -R 10001:10001 secrets
sudo chmod 700 secrets
sudo chmod 600 secrets/google-service-account.json
docker compose up -d --force-recreate app
```

10. Registra un producto. En el panel, pulsa “Actualizar” después de unos 15–30 segundos. Debe indicar “sincronizado” y mostrar una fecha de último envío.
11. Comprueba las hojas **Registros**, **Resumen_SKU**, **Resumen_Ubicacion** y **Auditoria**.

El sincronizador controla completamente esas cuatro hojas: **sus ediciones manuales serán reemplazadas**. Usa otras pestañas o una planilla separada para análisis propios. No cambies los nombres de las cuatro hojas.

Los SKU se escriben como texto, conservando ceros iniciales. Los valores nunca se interpretan como fórmulas, incluso si una observación empieza por `=`. Los resúmenes excluyen registros eliminados. Registros conserva la marca “Eliminado” y la versión.

Para exportar: usa **Descargar Excel** en el panel, o en Google Sheets, **Archivo → Descargar → Microsoft Excel (.xlsx)**. La descarga desde la app refleja la base central actual, incluso si Google está temporalmente atrasado. Ninguna descarga incluye operaciones que todavía estén solo en un teléfono.

Si Google falla, la base sigue recibiendo conteos. Se reintenta con espera creciente hasta 5 minutos. Revisa ID, API habilitada, permisos de la cuenta técnica y lectura del archivo JSON. La sincronización reconstruye una instantánea completa; con muchos registros o auditoría extensa habrá que pasar a actualizaciones incrementales, no aumentar indefinidamente el tamaño del lote.

## 4. Cargar el maestro, crear usuarios y áreas

1. Entra al panel **Administración**.
2. Abre **Crear usuario**. Escribe nombre, usuario simple (`joaquin`, `operario2`) y clave de al menos 8 caracteres. Elige “Trabajador”. Reserva “Administrador” para encargados.
3. En tu Excel de productos deja dos columnas con encabezados exactos: `sku` y `descripcion`, en ese orden. Guarda como **CSV UTF-8** con comas o punto y coma.
4. Formatea SKU como **texto antes de cargar los códigos**. Si Excel ya eliminó los ceros, exportarlo no los recupera.
5. Abre **Cargar maestro de productos**, selecciona el CSV e importa. Hay un ejemplo descargable y también `examples/maestro.csv`. La importación es atómica: un SKU duplicado o fila inválida rechaza el archivo completo sin dejarlo a medias.
6. El maestro acepta hasta 50.000 productos / 8 MB por archivo, SKU de hasta 80 caracteres con letras, números, punto, guion, guion bajo y barra. Se convierten letras a mayúsculas y se conservan ceros y separadores. Si su catálogo distingue mayúsculas/minúsculas o usa otros caracteres, debe adaptarse antes del uso real.
7. En **Crear área y cuadrícula**, ingresa el nombre real del estante/área, una descripción, filas y columnas y los trabajadores. Máximo 26 filas × 30 columnas. Si no requieren subdivisiones, usa 1 × 1.
8. En **Asignar trabajadores a áreas** puedes cambiar asignaciones. Sincroniza los teléfonos afectados antes del cambio: si llega después un registro de un área revocada, quedará pendiente con un error visible; se puede devolver la asignación para enviarlo.

Las áreas pueden tener varios trabajadores. La aplicación muestra una advertencia cuando esto ocurre. La práctica recomendada es un trabajador por área, o acordar celdas distintas si comparten un área.

## 5. Compartir e instalar en los celulares

1. Entrega el enlace HTTPS y el usuario/clave individual a cada trabajador por el canal interno de la empresa.
2. Android/Chrome: menú del navegador → “Instalar aplicación” o “Agregar a pantalla principal”.
3. iPhone/Safari: botón Compartir → “Agregar a pantalla de inicio”. El texto exacto del menú depende de la versión del teléfono.
4. Haz el primer login con conexión. Comprueba que aparecen el maestro y las áreas.
5. Pulsa **Preparar OCR sin conexión** y espera el mensaje de confirmación. Descarga unos 33 MB de recursos sin comprimir; el espacio final puede variar. Hazlo por Wi-Fi en cada teléfono.
6. Mantén bloqueo de pantalla en los equipos. La sesión dura 7 días; una sesión ya abierta puede seguir capturando localmente sin señal. Renovar sesión, crear usuarios, importar y administrar requieren conexión. Desactivar un usuario impide enviar sus operaciones; no puede borrar remotamente información de un teléfono que está offline.
7. Antes de trabajar, prueba modo avión: entra en una celda, lee una etiqueta, guarda, cierra/abre la app y confirma que sigue en “Pendientes”. Vuelve a conectar y espera que desaparezca de pendientes y aparezca en la planilla.

No se garantiza el envío en segundo plano con la app cerrada, especialmente en iPhone. Al reconectar, **abre la app**: intenta sincronizar cada 15 segundos y al volver a primer plano. No se requiere instalar una app desde una tienda.

## 6. Operación diaria

1. El trabajador entra y elige su área y celda.
2. Fotografía solo el SKU, con buena luz y sin reflejos. La app propone la coincidencia exacta encontrada en el maestro. Con varios códigos o lectura incierta, pide revisión manual.
3. Comprueba SKU y descripción, ingresa las **unidades adicionales** y confirma la casilla.
4. Pulsa “Confirmar y guardar”. Primero se guarda en IndexedDB; después se envía. El indicador superior muestra cuántas operaciones quedan pendientes.
5. Sigue con el próximo producto o cambia de celda. Si el SKU ya existe, aparece una confirmación de que las unidades son adicionales.
6. En la celda puedes corregir cantidad o eliminar un registro, explicando el motivo. El trabajador puede cambiar los propios; administración puede cambiar cualquiera entrando en esa área/celda.
7. Si la cantidad/SKU/ubicación original está mal: la cantidad puede corregirse. Para SKU o ubicación incorrectos, elimina el registro equivocado con motivo y crea uno correcto. Son dos operaciones separadas: verifica que ambas se sincronicen. No vuelvas a sumar unidades ya contadas al trasladarlas.
8. Antes de salir, revisa “Pendientes”. No cierres sesión ni borres datos del navegador mientras queden ingresos locales. La app bloquea el cierre de sesión con pendientes.

“Pendientes” permite descargar un JSON de respaldo. No hay importación automática de ese respaldo: está destinado a recuperación asistida por un técnico, comprobando los UUID contra la base antes de reenviar. No subas ese JSON como maestro de SKU.

Verde en la cuadrícula significa **tiene registros**, no “conteo terminado”. No se asumió una política de cierre de celdas ni campañas; no están implementadas.

## Riesgos y controles

| Riesgo | Control implementado | Límite real |
|---|---|---|
| Se corta la conexión después de guardar en el servidor | UUID de operación, resultado persistido y transacción | Reintentar la misma operación no suma otra vez. |
| Dos envíos simultáneos de diferentes trabajadores | Registros independientes y escritura transaccional | Se suman todas las unidades confirmadas. |
| Dos personas cuentan la misma caja | Asignaciones, advertencia de área compartida y aviso de SKU repetido | Un SKU identifica el producto, no una caja única. No se puede deducir doble conteo físico. Acordar áreas/celdas antes de trabajar. |
| Dos correcciones sobre el mismo registro | Versión obligatoria, conflicto 409 | La segunda queda pendiente para revisar; no sobrescribe silenciosamente. |
| OCR confunde caracteres | Validación exacta + confirmación de descripción + entrada manual | Hay que probar etiquetas reales, luz y teléfonos; no se promete precisión del 100 %. |
| SKU desconocido | Manual, estado pendiente, separación en resumen y revalidación auditada | No integrarlo a stock oficial hasta validarlo. |
| Teléfono sin señal | Cola persistente y reintentos con app abierta | No hay tiempo real mientras no exista conexión. |
| Se borra el almacenamiento o se pierde el teléfono | Solicitud de persistencia y respaldo JSON | El navegador puede limpiar almacenamiento; unidades no enviadas pueden perderse. Sincronizar al final de cada tramo. |
| Falla Google Sheets | Base central independiente; reconstrucción de hojas y reintentos | La planilla puede estar atrasada. El panel indica versión y último envío. |
| Falla el servidor/disco | Volumen persistente y respaldo consistente | Un solo servidor no es alta disponibilidad. Debe haber copias externas y ensayo de restauración. |
| Usuarios comparten una contraseña | Usuarios individuales, permisos y contraseñas con scrypt | Compartir claves destruye atribución personal. |
| Abrir varias pestañas en el mismo teléfono | UUID protege reenvíos de la misma operación | Cada nueva confirmación genera un ingreso distinto; usar una sola sesión/pestaña por teléfono. |

## Respaldos y recuperación

Haz una copia diaria y antes de actualizar. SQLite usa WAL: no copies solo el archivo de base mientras está activo. Usa la API de backup:

**Instalación Python local:**

```bash
python scripts/backup.py data/bodega.sqlite3 backup-2026-12-17.sqlite3
```

**Docker (elige un nombre nuevo para cada copia):**

```bash
mkdir -p backups
docker compose exec -T app python -c "import sqlite3; s=sqlite3.connect('/data/bodega.sqlite3'); d=sqlite3.connect('/data/backup.sqlite3'); s.backup(d); d.close(); s.close()"
docker compose cp app:/data/backup.sqlite3 backups/bodega-respaldo.sqlite3
```

Guarda una copia cifrada fuera del servidor. Restringe acceso: contiene inventario y hashes de claves. Para restaurar, un técnico debe detener la app, guardar el estado actual, sustituir la base por el respaldo y retirar los archivos `-wal`/`-shm` anteriores antes de reiniciar. La restauración pierde cambios posteriores al respaldo y vuelve a replicar el estado restaurado hacia Sheets al generar una nueva modificación. No usar Sheets como sustituto de un backup de la base y su auditoría.

## Enlace futuro con el stock de la compañía

La app ya conserva ID de registro, ID de operación, trabajador, ubicación, fecha de captura, fecha de recepción y versión. La auditoría tiene secuencia ordenada. Eso permite construir un conector sin depender de números de fila de Excel.

La conexión con el sistema de la empresa **no está implementada**: falta saber qué sistema/base usan y su API. Antes de escribir stock oficial deben acordarse:

1. Si el primer conteo reemplaza un saldo inicial aprobado o genera un ajuste; **no sumar todo el Excel encima de un stock preexistente**.
2. Cómo representan las ubicaciones y si el SKU coincide exactamente con el del sistema.
3. Quién autoriza el cierre del conteo y cómo se manejan ventas/entradas mientras se cuenta.
4. Un conector con permisos mínimos, IDs idempotentes y control de versión. Debe excluir pendientes y procesar correcciones/eliminaciones, no solo nuevas filas.

Se recomienda que esa integración lea la base/API y use Sheets como vista. Si la empresa exige leer Excel/Sheets, también debe usar ID, versión y la marca de eliminación; importar cantidades de cada fila repetidamente duplicaría stock.

## Archivos y pruebas

- `server.py`: API, permisos, transacciones, auditoría, exportación y sincronización.
- `web/`: pantalla móvil, OCR, almacenamiento, PWA e iconos.
- `scripts/assets.cjs`: reconstruye recursos OCR locales con versiones fijadas.
- `tests/test_server.py`: pruebas de datos, permisos, concurrencia y exportación.
- `tests/browser/flow.spec.cjs`: prueba móvil en Chromium, OCR sintético offline y reenvío.
- `Dockerfile`, `compose.yaml`, `Caddyfile`: despliegue HTTPS de una sola instancia.
- `requirements.txt`, `package-lock.json`: dependencias.

Ejecutar:

```bash
python -m pytest -q
npm ci --ignore-scripts
npm run assets
npx playwright install chromium
npx playwright test
```

El test de navegador levanta su propia base temporal y servidor en el puerto 8001. Las claves de prueba están únicamente en pruebas; no se crean en la instalación real.

Validado: 10 pruebas del backend y un flujo de navegador que lee una imagen sintética, registra sin señal, recarga offline, reconecta y comprueba una sola suma. También se prueba respuesta perdida del sincronizador de Sheets mediante transporte simulado. **No se probó contra una planilla Google real ni contra cámaras Android/iPhone reales**. Antes de producción: probar 20–30 etiquetas reales, cinco trabajadores, pérdida de señal, restauración de backup y una planilla de prueba.

## Referencias oficiales

- Tesseract.js, API y archivos locales: https://github.com/naptha/tesseract.js/blob/master/docs/api.md
- Google Sheets, operaciones en lote: https://developers.google.com/workspace/sheets/api/guides/batch
- Google Sheets, actualización de celdas: https://developers.google.com/workspace/sheets/api/reference/rest/v4/spreadsheets/request#UpdateCellsRequest
- Google Sheets, escritura de valores: https://developers.google.com/workspace/sheets/api/guides/values

Las dependencias conservan sus licencias respectivas. Los recursos de OCR incluidos corresponden a las versiones del archivo de bloqueo. Actualiza y vuelve a probar las dependencias antes de mantener esta aplicación a largo plazo.
