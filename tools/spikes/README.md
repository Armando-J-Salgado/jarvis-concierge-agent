# spikes

Pruebas técnicas **desechables** de la fase 0. No son código de producción y no pasan por los linters del backend. Sus conclusiones viven en `DECISIONS.md` (sección "Resultados de spikes"). Los resultados crudos van a `results/`, ignorada por Git porque puede contener datos personales.

## brain/ — spike del cerebro (D-029 a D-033)

Cada script es un script de uv con dependencias inline. Se corre desde `tools/spikes/brain/` con `uv run --python 3.12 <script>`. Los scripts abortan si `ANTHROPIC_API_KEY` está definida y fijan `CLAUDE_CONFIG_DIR` a la cuenta personal.

| Script | Pregunta |
| --- | --- |
| `sdk_probe.py` | ¿Suscripción? ¿Qué carga el `init` (skills, agentes, plugins, MCP)? ¿Datos de cuota? Con `--cwd <dir> --only-project` prueba un runtime fuera del repo |
| `isolation_probe.py` | Runtime con `setting_sources=[]` y skills como plugin local |
| `connector_probe.py [config…]` | Prueba funcional: ¿el cerebro llama a Calendar (`list_events`) en cada configuración de aislamiento? |
| `block_probe.py [caso…]` | Bloqueo de herramientas: callback, `disallowed_tools`, hook `PreToolUse` y callback junto con `allowed_tools` |
| `read_probe.py` | Lectura mínima de Gmail y Notion; ¿qué workspace de Notion está conectado? |

`runtime_probe/` es el `cwd` de prueba y `runtime_plugin/` el plugin local con el skill trivial `ping`.

**Seguridad:** solo se usan herramientas de lectura. El bloqueo se prueba con Calendar `list_events`, nunca con herramientas de envío.

## voice/ — spike de voz

Llega con la feature "Spike de voz".
