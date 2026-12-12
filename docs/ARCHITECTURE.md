# Soral — Architecture

**Estado:** propuesta inicial para revisión; no autoriza implementación.  
**Versión objetivo:** `0.1.0`  
**Última revisión:** 2026-11-10  
**Alcance:** CLI de adquisición HTTP e inventario estático de recursos web.

## 1. Propósito y límites

Soral es una herramienta CLI de reconocimiento **activo** HTTP/HTTPS. Hace solicitudes reales a los destinos, recibe respuestas y construye un inventario reproducible de los componentes encontrados. La versión 0.1.0 **no clasifica phishing**, no analiza intenciones del código, no ejecuta JavaScript, no renderiza un DOM dinámico y no imita un navegador.

El objetivo principal es que la misma adquisición sirva para una futura `0.2.0` de análisis estático y correlación **sin repetir las solicitudes cuando hay evidencia guardada**.

### Invariantes

1. **La adquisición es explícita:** ninguna URL hallada en un HTML se solicita automáticamente, excepto al activar una opción de recuperación acotada.
2. **La evidencia no equivale a ejecución:** `referenced`, `fetched`, `saved` y `observed_in_response` son estados diferentes.
3. **Los resultados son datos:** `stdout` contiene resultados; `stderr` contiene advertencias, progreso y diagnóstico.
4. **No hay TUI:** texto plano, JSON y JSONL; no usar Rich, menús interactivos ni barras que reescriban la terminal.
5. **Los límites de seguridad se imponen en código**, no son solo advertencias.
6. **No hay conexión externa en las pruebas automáticas:** usar servidores locales y fixtures sintéticos.
7. **Una etapa autorizada por vez**: los hitos y sus revisiones están en `ROADMAP.md`.

## 2. Arquitectura por capas

```text
CLI / Argument parsing (stdlib argparse)
  ├── Configuration loader (TOML + CLI + defaults)
  ├── Output adapters (text | json | jsonl)
  └── Application use cases (scan | check | headers | fetch)
         ├── URL & network policy
         ├── HTTP transport adapter (PycURL -> libcurl)
         ├── Response classification
         ├── Static HTML inventory (stdlib HTMLParser, inicialmente)
         └── Evidence persistence (JSON + bytes + SHA-256)
```

Separar el cliente HTTP de los casos de uso para que la lógica de negocio **no dependa** de constantes/callbacks PycURL. Un DTO `HttpResponse`/`TransferResult` contendrá URL solicitada y final, historial de redirecciones si corresponde, estado HTTP, encabezados multivalor, tipo de contenido observado, datos limitados, métricas, IP remota cuando se obtenga, error tipado y banderas de truncamiento. Las solicitudes que fallen también producen un resultado estructurado.

### Dependencias

- **Python 3.11+**: tipado, CLI con `argparse`, config TOML con `tomllib`, JSON/CSV, hashing y pruebas con `unittest` (o `pytest` solo como dependencia de desarrollo si se justifica).
- **PycURL + libcurl**: transporte HTTP, seguridad TLS, medidas de transferencia, modo Multi para lotes.
- **Análisis HTML inicial**: `html.parser` de la biblioteca estándar. Si un corpus demuestra limitaciones que afecten resultados, proponer por separado otra biblioteca; no incorporarla por anticipación.

El soporte de HTTP/2, HTTP/3, DoH y ciertas funciones TLS depende de la compilación real de libcurl. La CLI debe exponer sus versiones/capacidades mediante `soral version` (y registrarlas en evidencias), sin dar por sentadas funciones ausentes.

## 3. Contrato HTTP v0.1.0

| Aspecto | Contrato inicial |
| --- | --- |
| Protocolos aceptados | `http` y `https` únicamente; verificar protocolo inicial y en cada redirección |
| Método de `scan`/`fetch` | `GET` |
| Método de `headers` | `HEAD` con señalización de que algunos servidores lo tratan distinto de `GET` |
| Método de `check` | `GET` con cuerpo acotado para distinguir contenido disponible; modo `HEAD` explícito |
| Redirecciones | Deshabilitadas por defecto; opción `--follow` con máximo finito y validación de cada salto |
| TLS | Verificación de certificado y hostname siempre activada por defecto; no agregar `--insecure` en v0.1.0 |
| Timeout | 10 s total por solicitud, con timeout de conexión separado y menor |
| Reintentos | Ninguno automáticamente en v0.1.0 |
| Concurrencia | 5 tareas simultáneas por defecto para lotes; límite superior configurado y documentado |
| User-Agent | Identidad honesta y configurable de Soral; no suplantar navegadores por defecto |
| Recursos secundarios | Solo inventariar referencias; `--fetch-resources` habilita recuperación explícita limitada |
| Cookies | Registrar metadatos `Set-Cookie` con redacción por defecto; no reutilizar sesión entre objetivos por defecto |
| Proxy | Posponer hasta definir semántica segura del proxy y DNS; no prometer protección SSRF tras proxy |
| Almacenamiento | `--save` crea artefactos; salida estructurada a stdout no requiere persistir cuerpos |

**Límites propuestos para revisar en la implementación**, no constantes irrevocables: HTML principal 2 MiB, recurso secundario 5 MiB, 20 recursos por objetivo, 2 redirecciones solo con `--follow`, tamaño agregado 25 MiB por objetivo. Aplicar límites durante la transferencia mediante callbacks/contador de bytes, incluso si no hay `Content-Length`; truncar explícitamente y reportar `truncated=true`. Controlar también timeouts y volumen total por lote; no persistir cuerpos parciales como completos.

### DNS, redirecciones y SSRF

- Rechazar esquemas distintos a HTTP(S), credenciales embebidas en URL y direcciones ambiguas no soportadas.
- Bloquear por defecto loopback, enlaces locales, rangos privados, multicast, no especificados y rangos especiales según política explícita IPv4/IPv6. El modo de laboratorio para objetivos locales, si se añade, requerirá una opción clara y **no** abrirá automáticamente todos los destinos prohibidos.
- La verificación del hostname antes del request por sí sola es insuficiente por DNS rebinding y cambios de resolución. El adaptador debe controlar/validar la IP **efectiva elegida para conectar**, incluyendo cada salto de redirección y familia IPv4/IPv6. Si no puede garantizarlo de manera segura, bloquear esa ruta o posponer la funcionalidad. Probarlo explícitamente.
- Deshabilitar redirecciones automáticas de libcurl cuando impidan validar cada salto; alternativamente, ejecutar saltos manualmente con validación intermedia.
- Evitar que proxies omitan la política de destinos en la primera versión.
- Definir y probar si una URL contiene credenciales, fragmentos, Unicode en hostname, puertos raros o IPv6 entre corchetes.
- No usar automáticamente robots/sitemap ni sondear rutas no mencionadas; accesos adicionales requieren bandera explícita.

### Descargas y tipos

No asumir que `Content-Type` representa fielmente los bytes. Registrar valor declarado y, de ser útil, una clasificación limitada del contenido sin tratarlo como prueba absoluta. Distinguir `timeout`, `dns_error`, `tls_error`, `connection_error`, `blocked_by_policy`, `http_response`, `size_limit`, `parse_error` y `unsupported_content`. Un HTTP 403 significa **acceso denegado en esa solicitud**, no que el dominio fue eliminado.

## 4. Contrato del inventario

### Categorías v0.1.0

- Documento principal: URL original/efectiva, título HTML, codificación declarada/detectada cuando sea posible, meta y encabezados relevantes.
- JavaScript: `script src`, scripts inline (ubicación, tamaño o hash si se recuperan como bytes); atributos `type`, `async`, `defer`, `integrity` cuando existan.
- CSS: `link rel=stylesheet`, `style` inline y URLs referenciadas por CSS si se analizan explícitamente.
- Formularios: `method`, `action`, nombres/tipos de controles, sin enviar formularios ni registrar valores sensibles.
- Enlaces: `a href`, referencias a `link`, canonical y otros links señalados con contexto.
- Recursos: `img`, `source`, `video`, `audio`, `iframe`, `object`, iconos, manifests y fuentes solo si aparecen en HTML/CSS recibido.
- Cookies: nombres y atributos de `Set-Cookie`; **no** valores de sesión en resultados comunes.
- Seguridad/transporte: código HTTP, encabezados, ubicación de redirección, timings y TLS según capacidades disponibles.

### Modelo de estados por artefacto

| Estado | Significado | Qué NO demuestra |
| --- | --- | --- |
| `referenced` | URL/ruta mencionada en contenido recibido | Que se realizó una solicitud |
| `fetched` | Se efectuó una solicitud y se recibió respuesta/cuerpo según registro | Que un navegador ejecutó el recurso |
| `saved` | Bytes conservados localmente, con hash e integridad verificables | Que el recurso sea malicioso |
| `unavailable` | Error, bloqueo, límite, falta de dato o recurso fuera de cobertura | Que el recurso no exista |

No inferir `executed` ni `observed_browser_request` en v0.1.0. Para scripts inline usar `observed_in_response` y registrar origen `html_inline` en lugar de una falsa descarga independiente.

### Campos mínimos para cada recurso

`id`, `category`, `source_artifact_id`, `source_location`, `raw_reference`, `resolved_url` (si resoluble), `origin_relation` (same-origin/cross-origin/unknown), `state`, `request_id` (si se solicitó), `declared_mime`, `observed_mime` (si procede), `size_bytes` (si recuperado), `sha256` (si bytes disponibles y completos), `saved_path` (ruta relativa solo si guardado), `error` y `truncated`.

Evitar incluir credenciales, tokens, cookies completas o datos personales sin redacción. Escapar/normalizar caracteres de control y secuencias ANSI antes de imprimir cadenas recibidas de red.

## 5. Salida y CLI

Comandos objetivo (la etapa correspondiente determina cuándo existen):

```text
soral scan URL [-f FILE] [--fetch-resources] [--save] [--format text|json|jsonl]
soral check URL [-f FILE] [--method GET|HEAD] [--format text|json|jsonl]
soral headers URL [--format text|json]
soral fetch URL [--save] [--output PATH] [--format text|json]
soral config show|set KEY VALUE
soral version
```

`URL` y `-f FILE` deben tener reglas inequívocas de exclusión o combinación. Los ejemplos de arriba son **contrato deseado**, no comandos implementados.

- Texto simple y legible, sin tablas que requieran ancho de terminal fijo. Ningún renderizador externo obligatorio.
- JSON: un único documento válido sin banner o progreso en stdout.
- JSONL: un objeto por línea para lotes; errores por destino se representan también como objetos.
- `--quiet` elimina mensajes de diagnóstico no críticos, **no** transforma el formato semántico.
- Advertencia al iniciar un comando que genere tráfico, una vez, en stderr: `hreq` no debe aparecer en ningún mensaje; usar `soral`. Texto breve: `Soral makes real HTTP requests; servers may log your activity.` e instrucción para desactivarla mediante `soral config set warning false`.
- Los comandos offline no muestran advertencia de red ni crean conexiones.
- Códigos de salida por definir y congelar antes de finalizar la etapa 1: éxito; error de uso/config; error general; éxito parcial en lote. No usar el código HTTP (403/404) como código de salida del proceso por defecto.
- Para pipelines, cualquier error de permiso/archivo/config debe salir por stderr; si falla una entrada en un lote, no corromper el JSON/JSONL.

## 6. Evidencias: esquema inicial

Guardado explícito dentro de un directorio de investigación controlado, por ejemplo:

```text
soral-output/<run-id>/
  manifest.json
  targets/<target-id>/
    response.bin
    response.headers.json
    inventory.json
    resources/<resource-id>.bin
```

`run-id`/`target-id` no deben construirse de forma insegura con cadenas de URL. Usar nombres estables/saneados e identificadores independientes para impedir traversal, colisiones o sobrescritura. Escribir archivos de forma segura (preferir creación exclusiva/atómica), y no seguir symlinks inesperados en rutas de salida.

`manifest.json` deberá contener `schema_version`, `tool_version`, `libcurl_version`, timestamp UTC, parámetros efectivos sin secretos, estado de completitud, identificadores de objetivos y errores. Registrar artefactos binarios con tamaño, SHA-256 y relación a la respuesta original. Los cuerpos truncados tendrán hash si se desea comprobar los bytes parciales, pero `complete=false`; no confundir su hash con el recurso completo.

El esquema exacto de JSON v1 se debe congelar en etapa 1/2 con fixtures de contrato; cambios incompatibles requieren nuevo `schema_version`.

## 7. Pruebas y criterios de diseño

- Unit tests para parser, normalización, sanitización y salidas.
- HTTP local controlado para redirecciones, TLS de prueba cuando corresponda, `Content-Length` falso/ausente, respuestas chunked, recursos enormes, errores, cookies, codificación, múltiples encabezados y URLs malformadas.
- Fixtures HTML estáticos realistas, incluyendo páginas vacías tipo SPA; no atribuirles elementos generados por JS.
- Pruebas de seguridad para DNS rebinding o simulación de resolución/conexión; no aceptar seguridad de destino basada solo en una resolución previa.
- Pruebas de integración offline para persistencia, carga y reproducción del inventario.
- Comprobar que stdout JSON/JSONL es válido al redirigirlo, y que stderr no se mezcla.
- Auditorías separadas del agente implementador con hallazgos categorizados por gravedad, evidencia, impacto y reproducción.

## 8. Fuera de alcance en v0.1.0

Detección de phishing, atribución de operadores, ejecución de JavaScript, navegador sin interfaz, screenshots, interacción con formularios, envío de credenciales, crawling profundo, bypass de WAF/CAPTCHA, pruebas ofensivas, evasión, extracción de secretos, análisis dinámico y motores de reglas de amenaza. `v0.2.0` solo se diseñará con evidencia real de los límites y artefactos de v0.1.0.

## 9. Referencias técnicas

- libcurl documentation: https://curl.se/libcurl/
- libcurl security: https://curl.se/docs/security.html
- PycURL: https://pycurl.io/docs/latest/
- Codex project instructions: https://learn.chatgpt.com/docs/agent-configuration/agents-md
