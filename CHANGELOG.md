# Changelog

Cambios relevantes de Inventario Industrial.

## [Sin publicar]
### Agregado
- CIRA: eliminar conversaciones (desde la lista "Retomar" o desde la conversación abierta, con confirmación). Se borran el chat, sus fotos y sus propuestas; lo que ya se confirmó en el inventario se mantiene con su auditoría. "Ver todas" muestra las conversaciones más allá de las 4 recientes.
- Foto de cada artículo (migración `639a3e1f80da`): se carga desde la ficha (archivo, cámara del celular o Ctrl+V) con un recortador cuadrado y un recuadro guía para que todas tengan el mismo encuadre. El servidor la normaliza siempre igual: cuadrada, 800 × 800 px en WebP, transparencias sobre blanco, mínimo 400 px de resolución, más una miniatura de 160 px para la tabla de Inventario. Las unidades muestran la foto de su artículo. Queda registrado quién la cargó.
- CIRA reconoce elementos por foto: se adjuntan hasta 3 fotos por mensaje (botón de foto, que en el celular abre la cámara, o pegando con Ctrl+V), con o sin texto. CIRA lee primero placas, etiquetas, series y modelos para buscar en el inventario, dice qué tan segura está y pregunta si la foto no alcanza. Las fotos se achican en el navegador antes de enviarse, quedan en la conversación (máximo 12 por conversación) y se ven en el chat. Sin migraciones.
- Historial de ubicación de las unidades individuales (migración `f4a9c2e6b1d3`): alta, cambios desde la ficha, salidas a trabajos y devoluciones quedan registrados con fecha y cuenta, y se ven en la ficha de la unidad.
- CIRA da de alta artículos (por cantidad o por unidad, clasificados con las categorías, tipos y características existentes) y unidades individuales, y mueve unidades entre ubicaciones. Antes de crear un artículo busca si ya existe; nunca crea duplicados ni categorías nuevas. El código interno de cada unidad lo asigna el sistema al confirmar.
- Las tarjetas de CIRA se pueden editar antes de confirmar: los datos que faltan (ubicación, cantidad, prefijo, características obligatorias) se marcan, la persona los completa en la tarjeta y el servidor los vuelve a validar. CIRA recibe un aviso con la versión editada.
- Inventario: botón "Valor" (solo cuentas que ven importes) con el valor de lo que está en depósito: total por moneda, reparto entre artículos y unidades, y barras por categoría. Avisa cuántos artículos y unidades no tienen valor cargado, porque quedan fuera del total.
- Inventario: botón "Exportar a Excel" que descarga el inventario actual en un libro con tres hojas (Artículos, Existencias por ubicación y Unidades). Los importes solo se incluyen para cuentas que pueden verlos.
- Asistente CIRA (Control Inteligente de Recursos y Activos), fase 1 de solo consulta: Inicio pasa a ser el chat de CIRA (reemplaza las tarjetas de resumen) y se le pregunta en lenguaje natural por artículos, existencias por ubicación, contenido de una estantería, unidades, proyectos, trabajos (incluidos los demorados) e historial de movimientos. Usa la API de Claude desde el backend con herramientas de lectura que aplican los permisos de la cuenta (una cuenta `user` no recibe importes). Las conversaciones se guardan por cuenta con los tokens consumidos (migración `d7b2e4a6c1f8`). Requiere `ANTHROPIC_API_KEY` en el servidor; sin ella CIRA aparece como no configurado y el resto del sistema funciona igual.
- CIRA registra ingresos, retiros, ajustes por conteo y traslados de artículos por cantidad conversando ("entraron 4 mechas de 7 mm a D1 y pasá 3 de 5.5 de A3 a D1"). Nunca aplica nada sola: muestra una tarjeta con los saldos antes y después y la persona elige Confirmar o Cancelar. Al confirmar se vuelven a validar las existencias y se aplica todo junto o nada, con la cuenta que confirmó y la nota "vía CIRA" (migración `e8c3f5a7d2b9`).
- CIRA lee las asociaciones entre unidades (controlador y SmartPad de cada robot).
- La personalidad, reglas y estilo de CIRA se editan en `backend/app/cira_instrucciones.md`. Al cambiarlas, las conversaciones anteriores quedan de solo lectura y se pide empezar una nueva.

### Corregido
- CIRA: adjuntar fotos fallaba con "crypto.randomUUID is not a function" al usar el sistema por `http://` en la red de la empresa.

### Cambiado
- Nueva pantalla de CIRA en naranja (#FF8000): saludo personalizado con entrada animada, logo triangular que se dibuja al aparecer, respira en reposo, se recorre con un trazo de luz al pensar y destella en verde (cambios aplicados) o rojo (error), mensajes que aparecen con un fundido, y tarjetas de cambios cuyos saldos avanzan hasta el valor nuevo al confirmar. Las animaciones se desactivan si el sistema pide reducir el movimiento. Se quitan las preguntas de ejemplo.
- La lógica de movimientos y traslados pasa a `common.py` (`apply_stock_movement`, `apply_stock_transfer`) para que la pantalla de Movimientos y CIRA apliquen las mismas reglas.

## [0.5.3] — 2026-11-19
### Agregado
- Selector de ubicación con búsqueda (actualizar existencias, traslados y formulario de unidad): al escribir "d1" o "d" se filtran y priorizan las estanterías cuyo nombre empieza así. Cada opción muestra cuántas unidades del artículo hay en esa ubicación.

### Cambiado
- Se quitan títulos y textos explicativos que no aportaban ("Gestión de existencias" en los modales, notas fijas en formularios, la ficha de artículo y Trabajos).

### Corregido
- Proyectos: la tabla de robots y equipos muestra el valor de cada unidad con su moneda (e indica cuando se usa el valor del modelo), así se ve con qué moneda suma al valor acumulado.
- Formularios de artículo y unidad: el valor y la moneda forman un solo campo, para que la moneda no quede olvidada en el valor por defecto.
- Se quita un texto innecesario del formulario de asignación de materiales.

## [0.5.2] — 2026-11-18
### Cambiado
- Ya no se exige un "conteo inicial" por ubicación: una ubicación sin registro tiene 0 unidades. Se puede ingresar o trasladar a cualquier estantería directamente, y los artículos sin existencias muestran "0 uds." en lugar de "Pendiente de conteo". Se quita la tarjeta "Conteos pendientes" del inicio.

### Corregido
- Los traslados entre ubicaciones fallaban con error 500 desde la versión 0.5.0 (no se recibía la cuenta para la auditoría). Se agregó un test que cubre el traslado.

## [0.5.1] — 2026-11-18
### Agregado
- Ficha de artículo: botón "Ver ubicaciones" con las existencias (o unidades) en cada ubicación.

## [0.5.0] — 2026-11-17
### Agregado
- Auditoría: cada movimiento, traslado, despacho, devolución y cierre de trabajo registra la cuenta que lo hizo (migración `a3c7e1d9b5f2`) y se muestra en el historial.
- Direcciones por pantalla con React Router (`/inventario`, `/proyectos?id=…`, etc.): se puede recargar, usar "atrás" y compartir links.
- Principios de producto y reglas de interfaz para el desarrollo (`CLAUDE.md`, `.claude/rules/ux.md`).
- Despliegue en servidor Linux con Docker (`docker-compose.prod.yml`, Caddy, `deploy/deploy.sh`) y respaldo diario automático.
- Integración continua en GitHub Actions: tests, lint y build en cada push.

### Corregido
- Los 16 errores de lint existentes (estado actualizado dentro de efectos, `Date.now()` durante el render, exportaciones mixtas).
- El formulario de artículo ya no valida ni envía características de un tipo anterior cuando se quita el tipo.

## [0.4.0] — 2026-11-17
### Cambiado
- Cuentas personales con columna `role` (`master`, `admin`, `user`). El rol `master` solo se otorga por consola; desde la web un master crea y administra cuentas `admin` y `user`.
- El backend se divide en routers por recurso (`backend/app/routers/`). Las URLs no cambian.
- Los permisos se declaran en cada endpoint con dependencias en lugar de expresiones regulares sobre la URL.
- Paginación opcional (`limit` / `offset`) en los listados de productos, activos y movimientos.
- Documentación unificada en `README.md`.
### Eliminado
- Archivos de la plantilla de Vite sin uso (`App.css`, `hero.png`, `react.svg`, `vite.svg`, `favicon.svg`, `icons.svg`).

## V5 — Autenticación y normalización (2026-11-13)
- Login obligatorio con las cuentas `master`, `admin` y `user`; sesión en cookie HttpOnly con 30 minutos de inactividad.
- Los valores económicos solo los modifica `master`; `user` no los recibe de la API.
- Estados heredados `under_repair` y `out_of_service` normalizados a `unverified`.

## V4 — Trabajos dentro de proyectos (2026-11-10 a 2026-11-13)
- Trabajos con preparación, salida, devoluciones parciales y cierre con conciliación (consumido o perdido).
- PDF de salida y de devolución final; valoración de materiales consumidos.
- V4.1: una sola columna de existencias, buscador completo en la preparación. V4.2: monedas PYG/USD, modo oscuro, favicon.

## V3 — Búsqueda, proyectos y asociaciones (2026-11-10)
- Búsqueda por varios términos sin distinguir mayúsculas ni tildes; filtro por tipo de componente.
- Asignación de activos y artículos a proyectos por lotes, de forma transaccional.

## V2 — Traslados y limpieza visual (2026-11-06 a 2026-11-10)
- Traslado de cantidades entre ubicaciones.
- Interfaz simplificada y estanterías desplegables en Ubicaciones.

## V1 — API propia y PostgreSQL (2026-11-05 a 2026-11-06)
- Backend FastAPI + PostgreSQL independiente de InvenTree; importación del catálogo auditado desde Excel.
- Conteo inicial, ingresos, extracciones y ajustes de existencias por ubicación.
