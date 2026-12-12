# Soral — Registro de decisiones (ADR ligero)

**Estado:** decisiones de diseño preliminares sujetas a aprobación antes de implementar.  
**Formato:** `ID`, fecha, estado, decisión, motivo, consecuencias y alternativas.

## D-001 — Nombre del producto

- **Fecha:** 2026-11-10
- **Estado:** agreed
- **Decisión:** utilizar **Soral** como nombre público y `soral` como ejecutable. `hreq` es solo nombre histórico de trabajo.
- **Motivo:** mejor ergonomía y preferencia de nombre.
- **Consecuencia:** CLI, paquete y documentos usan Soral. Disponibilidad definitiva de nombre de distribución en PyPI no garantizada hasta publicarlo.

## D-002 — Separación adquisición / análisis

- **Fecha:** 2026-11-10
- **Estado:** agreed
- **Decisión:** `0.1.0` recopila e inventaría respuestas HTTP; análisis e inferencias se posponen a `0.2.0`.
- **Motivo:** conocer antes la cobertura empírica y evitar clasificaciones no justificadas.
- **Consecuencia:** conservar procedencia, cobertura y estados de evidencia desde el inicio.

## D-003 — CLI tradicional, sin Rich ni TUI

- **Fecha:** 2026-11-10
- **Estado:** agreed
- **Decisión:** texto plano legible por defecto y JSON/JSONL para automatización; `stdout` datos y `stderr` diagnóstico.
- **Motivo:** compatibilidad con pipelines, bajo costo de mantenimiento y simplicidad.
- **Alternativas descartadas:** Rich como dependencia y UI interactiva.

## D-004 — Motor de red maduro

- **Fecha:** 2026-11-10
- **Estado:** agreed in principle
- **Decisión:** PycURL/libcurl detrás de un adaptador, sin codificar directamente lógica de negocio contra sus callbacks.
- **Motivo:** reutilizar implementación HTTP/TLS madura.
- **Riesgo abierto:** validar control robusto de conexiones a IPs efectivas, compatibilidad por entorno y manejo de redirecciones.
- **Consecuencia:** si la seguridad no puede demostrarse en E2, reconsiderar el adaptador en una decisión aparte.

## D-005 — Advertencia sobre solicitudes activas

- **Fecha:** 2026-11-10
- **Estado:** agreed
- **Decisión:** aviso breve al iniciar comandos con red; una vez por proceso, en `stderr`, desactivable de forma persistente y temporal. Sin avisos en operaciones offline.
- **Motivo:** evitar confundir adquisición HTTP con investigación pasiva sin obstaculizar flujos de trabajo.
- **Consecuencia:** desactivar aviso nunca desactiva límites de seguridad.

## D-006 — Etapas y auditoría

- **Fecha:** 2026-11-10
- **Estado:** agreed
- **Decisión:** una etapa por autorización, criterios de aceptación previos, pruebas y auditoría, pausa obligatoria antes de la siguiente.
- **Motivo:** diffs auditables, detectar fallos temprano, evitar desarrollo de todo el roadmap en un único paso.

## D-007 — Estado persistente fuera del contexto de IA

- **Fecha:** 2026-11-10
- **Estado:** agreed
- **Decisión:** `PROGRESS.md` registra cambios, commits, pruebas, bloqueos y siguiente acción; Git/código/tests son verificaciones independientes.
- **Motivo:** poder cambiar de sesión/agente sin perder decisiones y avances.

## D-008 — Documentación privada ignorada por Git

- **Fecha:** 2026-11-10
- **Estado:** agreed
- **Decisión:** documentos operativos en `internal-docs/`, ignorados por Git, con `AGENTS.md` raíz también ignorado que obligue a leerlos.
- **Motivo:** decidir después qué documentación se publica.
- **Riesgos:** la carpeta no viaja con clones ni existe en CI; `gitignore` no protege secretos, no cifra ni respalda; debe tener un respaldo privado separado. Nada sensible debe ir a Git, logs o salida de agentes.

## D-009 — Defaults operativos

- **Fecha:** 2026-11-10
- **Estado:** proposed; verify in E2
- **Decisión provisional:** HTTP(S), GET predeterminado, redirecciones no seguidas, TLS verificado, 10 s por solicitud, sin reintentos automáticos, 5 concurrentes en lotes, recursos secundarios solo con opt-in.
- **Motivo:** seguridad y comportamiento predecible.
- **Pendiente:** validar límites finales y su semántica mediante pruebas.

## D-010 — Dependencias mínimas

- **Fecha:** 2026-11-10
- **Estado:** proposed; verify in E1/E3
- **Decisión provisional:** Python 3.11+, `argparse`/`tomllib`/`html.parser` de stdlib y PycURL para transporte.
- **Motivo:** no añadir bibliotecas cuando la stdlib alcanza para el alcance actual.
- **Alternativa:** evaluar parser HTML adicional si los fixtures exhiben limitaciones importantes.

## Próximas decisiones

- Definir códigos de salida y JSON schema v1.
- Definir semántica exacta de `--save`, `--output` y archivos parciales.
- Definir qué condiciones habilitan acceso a destinos locales de laboratorio.
- Confirmar versión mínima de PycURL/libcurl y plataformas probadas.

## Plantilla para nuevas decisiones

```markdown
## D-NNN — Título
- **Fecha:** YYYY-MM-DD
- **Estado:** proposed | agreed | rejected | superseded
- **Contexto:**
- **Decisión:**
- **Alternativas:**
- **Riesgos / consecuencias:**
- **Aprobación / referencia:**
```

## D-011 — Contrato inicial E1
- **Fecha:** 2026-11-10
- **Estado:** proposed; pendiente de auditoría del usuario.
- **Decisión:** versión de esquema `1`; resultado inicial por objetivo con `target`, `error` tipado opcional (`code`, `message`) y `schema_version`. Códigos de proceso 0 éxito, 1 fallo general reservado, 2 uso/configuración y 3 éxito parcial reservado. La configuración admite `warning` booleano; JSONL emite un objeto por línea.
- **Consecuencias:** aún no existen resultados de red; ampliar o cambiar el contrato requiere revisión y control de versiones. La configuración debe guardarse en un directorio confiable; escrituras simultáneas pueden perder cambios.
