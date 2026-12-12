# Soral — Roadmap controlado

**Estado:** plan para revisión. **Meta inmediata:** `v0.1.0` (adquisición e inventario, sin análisis de phishing).  
**Política:** exactamente **una etapa autorizada por el usuario a la vez**. Una etapa implementada NO equivale a etapa aprobada.

## 1. Máquina de estados

`pending -> authorized -> in_progress -> implemented -> tested -> awaiting_review -> approved`

Ramas alternativas: `blocked`, `changes_requested`, `rejected`. Solo el usuario cambia a `authorized` y `approved` mediante instrucción explícita. Codex puede marcar etapas hasta `awaiting_review`; **no** interpreta un mensaje anterior ni la finalización automática como permiso para continuar.

## 2. Puerta de salida obligatoria por etapa

Para cerrar una etapa como `awaiting_review` el agente debe:

1. Entregar un incremento ejecutable y acotado al objetivo autorizado.
2. Ejecutar pruebas pertinentes; documentar comandos exactos, resultado y restricciones de entorno.
3. Comprobar errores y entradas hostiles, no solo el escenario feliz.
4. Actualizar `PROGRESS.md` (incluidos archivos cambiados, commit/HEAD, bloqueos, pruebas y próxima acción).
5. Registrar decisiones o cambios de contratos en `DECISIONS.md`; sin autoaprobar cambios sustantivos.
6. Informar qué **no** se probó y por qué; nunca reportar pruebas no ejecutadas como aprobadas.
7. Detenerse antes de la siguiente etapa. No generar automáticamente merge ni release.

Las auditorías pueden tener una sesión/orden separada y solo deben revisar el alcance de la etapa y dependencias pertinentes. Hallazgos críticos/altos bloquean aprobación hasta corregirse y reauditarse.

## 3. Etapas de v0.1.0

### E1 — Fundación CLI y contratos de datos

**Estado:** `awaiting_review`  
**Objetivo:** un esqueleto instalable con opciones y formatos verificables; cero solicitudes de red.

**Implementar:**
- Paquete Python `soral` y punto de entrada `soral`.
- `argparse` + configuración TOML (`tomllib`), prioridades CLI > config > defaults.
- `--help`, `version`, `config show/set`, bandera `--format text|json|jsonl` donde aplique.
- Mensaje corto de advertencia en stderr para comandos futuros con red, persistencia de `warning=false`.
- Esquemas iniciales `schema_version`, resultados por objetivo, error tipado y versión del esquema.
- Sanitización de texto recibido de datos no confiables y convenciones de códigos de salida.
- Tests de parsing, configuración, salida JSON/JSONL, stderr y secuencias ANSI.

**Criterios de aceptación:** instalación local funciona; ayuda coherente; JSON y JSONL válidos sin contaminación; configuración persiste de forma segura; ningún comando de prueba hace solicitudes externas; documentación refleja comportamiento real.

**No implementar:** PycURL, red real, parser HTML, análisis de phishing.

### E2 — Motor HTTP seguro + comandos básicos

**Estado:** `pending`  
**Objetivo:** transporte HTTP/HTTPS comprobable y seguro antes del inventario.

**Implementar:**
- Adaptador PycURL/libcurl para GET y HEAD, con gestión de buffers, callbacks, excepciones y recursos.
- Control de protocolos permitidos, validación de URL, destinos/IP especiales, DNS y redirecciones.
- Timeout, límite de bytes en streaming, verificación TLS, mediciones disponibles, respuesta y errores tipados.
- Comandos `check`, `headers` y `fetch` (sin recursos secundarios), con formatos text/json.
- HTTP local de prueba y fixtures para 200/403/404, redirects, IPs restringidas, headers repetidos, timeout, falso `Content-Length`, cuerpo grande, cortes y TLS.

**Criterios de aceptación:** ningún destino prohibido debe conectarse por rutas normales o redirecciones; la salida distingue respuestas HTTP de errores de transporte; se aborta descarga sobre el límite; manejo seguro de archivos y URLs; regresiones automatizadas verdes. Si la validación de IP efectiva no es robusta, detener y elevar decisión en vez de declarar E2 completa.

**No implementar:** HTML inventory, concurrencia Multi, crawling, análisis.

### E3 — Inventario estático de página

**Estado:** `pending`  
**Objetivo:** `scan URL` devuelve inventario confiable de lo observado en HTML **sin descargar recursos secundarios**.

**Implementar:**
- Extracción de título, metadatos, scripts externos/inline, CSS, formularios y controles, enlaces, imágenes, iframes y otros recursos declarados.
- Resolución de URLs relativas con la URL base efectiva y `base href`, sin tratar referencias como conexiones.
- Estados `referenced`, `observed_in_response`, `unavailable` y procedencia del hallazgo.
- Compatibilidad con HTML malformed, encodings documentados, fragmentos y páginas tipo SPA.
- Salida `text/json`; fixtures con resultados esperados por componente.

**Criterios de aceptación:** inventario determinista sobre fixtures; scripts inline no aparecen como archivos descargados; ningún formulario se envía; el número de solicitudes del `scan` por defecto es uno (salvo si se habilitaron redirecciones explícitas); no se afirma ejecución de JavaScript.

**No implementar:** análisis de riesgos, descarga automática de dependencias, interpretación del comportamiento JS.

### E4 — Adquisición de recursos + persistencia offline

**Estado:** `pending`  
**Objetivo:** conservar HTML y recursos seleccionados con procedencia y hashes.

**Implementar:**
- `--fetch-resources` explícito, límites por archivo/objetivo y tipos de recursos admitidos; sin seguir enlaces de navegación.
- `--save` con `manifest.json`, artefactos y hashes SHA-256; esquema versionado.
- Gestión segura de nombres y rutas; escritura atómica o exclusiva; redacción por defecto de datos sensibles.
- Lectura y verificación offline de un inventario guardado; reproducibilidad sin tráfico.
- Pruebas de referencias duplicadas, fallas parciales, límites, recursos cruzados, rutas y symlinks.

**Criterios de aceptación:** hashes corresponden a bytes guardados; los artefactos truncados se identifican; modo offline no usa red; un fallo parcial no corrompe evidencia; los recursos extra no se solicitan si no se habilitan.

**No implementar:** correlación o clasificación de amenazas.

### E5 — Lotes, concurrencia, endurecimiento y release candidato

**Estado:** `pending`  
**Objetivo:** correr inventarios repetibles a escala moderada de forma controlada.

**Implementar:**
- `-f urls.txt`, validación/deduplicación documentada, `--format jsonl` y éxito parcial por destino.
- Adaptador Multi de libcurl; concurrencia y tasa máximas; cancelación, manejo de Ctrl+C y cleanup.
- Pruebas de salida redirigida, orden de resultados/documentación del orden, memoria/carga y fallos aislados.
- Verificación de empaquetado, documentación de uso y auditoría independiente de seguridad.

**Criterios de aceptación:** no exceder límites configurados; lote con fallos conserva otros resultados; JSONL es parseable línea por línea; pruebas offline reproducibles; todos los hallazgos críticos/altos resueltos; revisión manual y aprobación del usuario.

**No implementar:** v0.2.0 ni funcionalidades añadidas por oportunidad.

## 4. Política de auditorías

Al concluir cada etapa: (a) revisar diff contra estado aprobado anterior; (b) revisar contratos de entrada/salida; (c) comprobar pruebas negativas; (d) ejecutar comandos de validación manual; (e) crear lista de hallazgos; (f) corregir en la misma etapa si se aprueban cambios; (g) repetir pruebas y solicitar nueva revisión. El agente auditor debe intentar refutar las garantías, no limitarse a enumerar éxitos. No confiar solamente en el reporte del implementador.

## 5. Posible v0.2.0 (NO autorizada)

Con datos empíricos de v0.1.0: investigación de cobertura y errores, especificación de reglas, análisis estático JS, correlación entre recursos/hashes y reportes, con distinción entre hecho observado e inferencia. Diseñar recién después de revisar casos reales y falsos positivos.

## 6. Control de alcance

Si la implementación encuentra una decisión crítica no resuelta: **registrar el bloqueo, proponer alternativas, explicar riesgos y detener el punto afectado**. Puede avanzar en actividades independientes dentro de la etapa autorizada; no inventar una política silenciosamente.


