# Soral â€” Instrucciones internas para agentes

Este documento es privado y operativo. Se aplica cuando el usuario lo autorice y el agente lo haya leÃ­do explÃ­citamente desde la raÃ­z del repositorio (ver `../AGENTS.md`).

## Antes de cualquier trabajo

1. Leer `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/PROGRESS.md` y `docs/DECISIONS.md`.
2. Inspeccionar el estado real de Git, archivos y tests; **no** dar por cierta una afirmaciÃ³n del progreso sin comprobarla.
3. Identificar la Ãºltima etapa `approved` y la etapa **expresamente autorizada** en el pedido actual.
4. Si el usuario pide solo planificar, auditar, documentar o explicar, **no implementar cÃ³digo**.
5. Antes de editar, describir brevemente alcance, riesgos y validaciÃ³n prevista.

## AutorizaciÃ³n y lÃ­mites

- Implementar **una etapa del roadmap por solicitud** y exclusivamente lo requerido. Una instrucciÃ³n para E2 nunca autoriza E3.
- No pasar de `awaiting_review` a `approved`; esa transiciÃ³n corresponde al usuario.
- No mezclar auditorÃ­a y correcciones no solicitadas: en modo auditorÃ­a, reportar hallazgos y propuestas, no modificar cÃ³digo salvo autorizaciÃ³n explÃ­cita.
- No instalar dependencias nuevas, publicar paquetes, desplegar, crear releases, forzar push ni modificar ramas protegidas sin autorizaciÃ³n.
- No ejecutar solicitudes a dominios externos de terceros durante pruebas; utilizar servidor local y fixtures.
- No aÃ±adir ejecuciÃ³n de JavaScript, navegador/headless, interacciÃ³n con formularios ni evasiÃ³n de defensas en v0.1.0.
- Una propuesta de cambio arquitectÃ³nico se documenta en `DECISIONS.md` como `proposed`; no se trata como aprobada.

## Seguridad (prioridad alta)

- Soral **envÃ­a solicitudes HTTP reales**. La advertencia al ejecutar debe ser breve, desactivable, visible solo en comandos activos y enviada a stderr.
- Mantener protocolos HTTP(S), TLS verificado y restricciones explÃ­citas para hosts/IP/redirecciones. No habilitar el acceso a IPs especiales por accidente.
- Nunca confiar solo en DNS antes de conectar; verificar que se controle el destino de conexiÃ³n efectivo para prevenir rebinding y saltos a IPs internas. Si la biblioteca no permite garantizarlo, reportar bloqueo.
- Aplicar lÃ­mites durante el streaming de datos, no solo a `Content-Length`.
- No imprimir valores sensibles de cookies, tokens o credenciales en informes ordinarios; escapar contenido no confiable antes de mostrarlo.
- Evitar path traversal, sobrescritura accidental y problemas con symlinks al guardar evidencia.
- No ocultar fallos ni afirmar que un 403 implica que un sitio fue eliminado.

## EstÃ¡ndares de implementaciÃ³n

- Python 3.11+; CLI `argparse` (stdlib); `PycURL`/libcurl como transporte. No Rich ni TUI.
- Separar transporte, polÃ­tica de red, extracciÃ³n estÃ¡tica, evidencia y presentaciÃ³n.
- Preferir soluciones pequeÃ±as y claras, con errores explÃ­citos y tipado donde mejore comprensiÃ³n.
- `stdout` es para datos, `stderr` para diagnÃ³sticos; JSON/JSONL siempre parseables; no ANSI si stdout no es TTY.
- No cambiar formatos/contratos pÃºblicos en silencio; versionar esquema y registrar decisiÃ³n.
- Commits pequeÃ±os/coherentes dentro de la etapa, sin introducir refactors no relacionados.

## Pruebas, verificaciÃ³n y auditorÃ­a

- Cada capacidad requiere pruebas exitosas y pruebas adversas o de error.
- Para el motor HTTP: validar tambiÃ©n DNS/redirecciones/protocolos, lÃ­mites de tamaÃ±o, timeouts, TLS y respuestas parciales.
- Reportar comandos exactos ejecutados, resultado real y limitaciones. No inventar pruebas ni resultados.
- Una auditorÃ­a debe enumerar hallazgos por gravedad, ubicaciÃ³n, escenario de reproducciÃ³n, impacto y recomendaciÃ³n; tambiÃ©n declarar cobertura no comprobada.
- Antes de solicitar aprobaciÃ³n, detenerse, revisar diff y actualizar documentaciÃ³n.

## Estado persistente obligatorio

Actualizar `docs/PROGRESS.md` al terminar cada sesiÃ³n con cambios o al bloquearse, incluyendo:

- Etapa y estado (`in_progress`, `awaiting_review`, etc.), **sin autoaprobaciÃ³n**.
- Resumen concreto de cambios, rutas de archivos y Ãºltimo commit/HEAD observado.
- Pruebas realizadas, comandos y resultado; pruebas pendientes.
- Hallazgos de seguridad y limitaciones no resueltas.
- PrÃ³ximo paso permitido **dentro de la etapa autorizada** o peticiÃ³n de revisiÃ³n.
- Un apunte pedagÃ³gico breve: conceptos tÃ©cnicos nuevos y cÃ³mo verificarlos.

Actualizar `DECISIONS.md` si surge una decisiÃ³n nueva y `ROADMAP.md` Ãºnicamente para reflejar estados autorizados (sin alterar hitos o requisitos por conveniencia).

## Al finalizar una etapa

Resumir: entrega, pruebas ejecutadas, riesgos pendientes, archivos modificados, estado `awaiting_review` y solicitud de auditorÃ­a. **Detenerse.** No comenzar ni preparar cÃ³digo para la etapa siguiente.

## RecuperaciÃ³n de contexto

En una sesiÃ³n nueva, volver a leer los cuatro documentos y comparar con el repositorio. Si falta documentaciÃ³n privada, seÃ±alarlo; **no reconstruir supuestas decisiones basÃ¡ndose solo en memoria del modelo**. Si una etapa tiene estado dudoso, pedir que el usuario confirme la autorizaciÃ³n antes de editar cÃ³digo.


