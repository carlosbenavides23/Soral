# Soral — Progreso persistente

**Última actualización:** 2026-11-10  
**Versión objetivo:** `v0.1.0`  
**Estado general:** E1 implementada y `awaiting_review`; sin etapas aprobadas.  
**Etapa activa:** E1 — `awaiting_review`.  
**Última etapa aprobada:** ninguna.  
**HEAD / commit verificado:** `d3ff932f45856b52d6d5639237c98002b4af2fe0` en `main`, sincronizado con `origin/main`.

## Resumen actual

- Nombre elegido: **Soral**. Nombre previo de trabajo: `hreq` (no utilizarlo en la CLI nueva).
- Producto: CLI HTTP activa, inventario estático de componentes web, sin TUI ni Rich.
- Transporte planificado: PycURL/libcurl. Python 3.11+.
- `v0.1.0` obtiene y estructura evidencia; `v0.2.0` se reservará para análisis tras conocer la cobertura real.
- Documentación privada bajo `internal-docs/` propuesta; reglas raíz de arranque bajo `AGENTS.md`.
- Pendiente: revisión y aprobación de estos documentos; **no iniciar E1 sin autorización explícita**.

## Registro de sesiones

### 2026-11-10 — Creación de especificación inicial

**Tipo:** documentación.  
**Trabajo:** se redactaron `ARCHITECTURE.md`, `ROADMAP.md`, `AGENTS.md`, `PROGRESS.md`, `DECISIONS.md` y un `AGENTS.md` raíz de arranque.  
**Pruebas de código:** ninguna: no hay código Soral implementado.  
**Validación documental:** pendiente de revisión del usuario.  
**Decisiones abiertas:** comprobar viabilidad concreta del control de IP efectiva con PycURL/libcurl; ajustar parámetros de tamaño/timeout/concurrencia con pruebas; confirmar compatibilidad Termux.

## Estado por etapa

| Etapa | Estado | Implementación | Pruebas | Auditoría | Aprobación usuario |
| --- | --- | --- | --- | --- | --- |
| E1 — CLI y contratos | `awaiting_review` | implementada | 4 pruebas OK | pendiente | no |
| E2 — HTTP seguro | `pending` | no iniciada | no ejecutadas | pendiente | no |
| E3 — Inventario HTML | `pending` | no iniciada | no ejecutadas | pendiente | no |
| E4 — Evidencias y offline | `pending` | no iniciada | no ejecutadas | pendiente | no |
| E5 — Lotes y release | `pending` | no iniciada | no ejecutadas | pendiente | no |

## Bloqueos y preguntas abiertas

1. **IP de conexión/DNS:** diseñar una forma demostrable de aplicar políticas de IP antes de realizar conexiones, incluso ante cambios DNS y redirecciones.
2. **Disponibilidad de PycURL:** validar instalación por plataforma y versiones de libcurl sin asumir Termux compatible.
3. **Esquema JSON:** concretar nombres y estructura en E1 y congelar fixtures antes de E2.
4. **Formato de directorio interno:** la carpeta Git-ignored requiere respaldo privado independiente del repositorio.

## Plantilla obligatoria para nuevas entradas

```markdown
### YYYY-MM-DD — [Etapa] [Resumen]
**Sesión / responsable:**
**Autorización del usuario:**
**Estado anterior -> nuevo estado:**
**HEAD antes / después:**
**Archivos modificados:**
**Cambios concretos:**
**Pruebas ejecutadas (comando + resultado):**
**Pruebas NO ejecutadas / motivo:**
**Hallazgos de seguridad y riesgos residuales:**
**Decisiones nuevas / enlace a DECISIONS.md:**
**Qué aprendimos / cómo verificarlo:**
**Próxima acción permitida:**
```

## Regla de integridad

Este documento **no es prueba suficiente** de que una función exista. La sesión que continúe debe contrastar cada afirmación con código, tests, historial Git y artefactos disponibles. No marcar `approved` sin instrucción explícita del usuario.

### 2026-11-10 — E1 iniciada
**Autorización:** solicitud actual; solo E1. **Estado:** `in_progress`. Sin etapa aprobada.  
**Comprobación inicial:** directorio sin Git ni código, Python 3.13.15; gh autenticado como carlosbenavides23; consulta del repositorio devolvió 404.  
**Objetivo:** CLI offline instalable, configuración, contratos y pruebas. No se implementará transporte HTTP. **Riesgos:** rutas de configuración y datos no confiables; se probarán errores y secuencias de control. **HEAD:** aún inexistente. Sin pruebas ejecutadas todavía.

### 2026-11-10 — E1 implementación y validación inicial
**Estado:** `in_progress`; HEAD aún inexistente. **Archivos:** `.gitignore`, `pyproject.toml`, `README.md`, `src/soral/`, `tests/test_cli.py`; documentación interna actualizada.  
**Implementado:** CLI offline, configuración TOML `warning`, versión, formatos, contrato inicial y sanitización. **Validación:** `python -m pip install -e .` correcto (setuptools aislado de compilación); `python -m unittest discover -s tests -v`: 4 pruebas OK; `soral --help`, `soral --version`, `soral version --format json | python -m json.tool` correctos; `soral bad`: código 2, stdout vacío y stderr con diagnóstico. `git check-ignore -v AGENTS.md internal-docs/AGENTS.md internal-docs/PROGRESS.md`: ignorados. Pruebas usan bloqueo simulado de conexiones; no se realizaron solicitudes HTTP a objetivos.  
**Riesgos:** configuración requiere directorio confiable y escrituras simultáneas pueden perder cambios; esquema inicial requiere auditoría antes de E2. **Pendiente:** revisar staging, commit, remoto y sincronización. **Aprendizaje:** `src/` separa código instalable; `argparse` gestiona errores con salida 2; `tomllib` lee TOML y el reemplazo atómico evita archivos parcialmente escritos. Comprobar con `soral config show --format json`.


### 2026-11-10 — E1 entregada para revisión
**Autorización:** pedido actual de E1. **Estado anterior -> nuevo:** `in_progress` -> `awaiting_review`; no aprobada. **HEAD:** inicial sin commits -> `d3ff932f45856b52d6d5639237c98002b4af2fe0`.  
**Archivos versionados:** `.gitignore`, `.gitignore.example`, `README.md`, `pyproject.toml`, `src/soral/__init__.py`, `__main__.py`, `cli.py`, `config.py`, `contracts.py`, `tests/test_cli.py`. Documentación operativa local actualizada: `PROGRESS.md`, `ROADMAP.md`, `DECISIONS.md`.  
**Pruebas:** instalación editable, cuatro pruebas unittest, ayuda, versión, JSON, argumentos inválidos y exclusión Git, según entrada previa; `git diff --cached --check` y revisión del diff preparados correctos. `git ls-files` confirma exclusión de `AGENTS.md` e `internal-docs/`. `git push -u origin main` correcto; GitHub privado `https://github.com/carlosbenavides23/soral`, rama principal `main`, árbol limpio.  
**Pendiente de auditoría:** pruebas en otros sistemas/Python; ataques de carrera/symlink en directorios no confiables; cobertura completa de ausencia de red a nivel sistema; esquema y aviso para futuros comandos activos. No se implementó HTTP ni se hicieron pruebas contra sitios objetivo. Escrituras concurrentes de configuración pueden perder cambios. D-011 documenta contratos propuestos.  
**Aprendizaje:** `git check-ignore -v` muestra la regla que excluye un archivo; `git ls-files` muestra lo realmente versionado. La instalación editable enlaza el código de `src/` al comando `soral`.  
**Próxima acción permitida:** solicitar auditoría y revisión de E1; no iniciar E2 sin autorización explícita.
