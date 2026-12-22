# jarvis.mail

Triage de correo (fase 4, D-079, D-080, D-084). Este paquete es el núcleo sin efectos: los mensajes que devuelve Gmail, las reglas de `reglas-correo.yaml` evaluadas en código, y la **pasada de correo** que registra qué mensajes observó Jarvis para que una escritura de Gmail en production sea posible. No llama a ningún conector ni al modelo. El servicio de triage, la clasificación con Haiku y la API `POST /mail/triage` son del paso 2b.

## Archivos clave

- `model.py`: `MailMessage` (inmutable, sin cuerpo): `id`, `thread_id`, `sender` (dirección en minúsculas), `sender_domain`, `display_name`, `subject`, `snippet` (una línea, máx. 300 caracteres), `date` (con zona), `label_ids`, y las propiedades `unread` (`UNREAD`), `in_inbox` (`INBOX`) y `category` (la etiqueta `CATEGORY_*` o `None`). `is_system_label` dice si un nombre es de Gmail (sistema o categoría); una regla nunca puede usarlo.
- `rules.py`: `evaluate(message, rules) -> RuleVerdict(klass, labels, matched)`. Puro y determinista.
  - `klass` es `important`, `informational`, `junk` o `None`. Precedencia: `always_important` > `junk` > `informational_only` > `offers_of_interest` (informativo).
  - `labels` son las etiquetas propias que coinciden, sin repetir (D-084). Son aparte de la clase.
  - `matched` nombra las reglas que coincidieron (`junk[0]`, `labels[1]`); nunca el contenido.
  - Remitente: dirección exacta o `@dominio` (dominio exacto, no sufijo), sin distinguir mayúsculas. Asunto: el texto está contenido, sin distinguir mayúsculas. `pattern`: regex sobre `asunto + " " + fragmento`. Una regla con varios campos exige todos.
- `passes.py`: `MailPass` y `MailPasses`, la pasada de correo (ver abajo).
- Esquema de las reglas: `config/schemas.py` (`MailRule`, `LabelRule`, `MailRules.labels`). La validación de patrones, remitentes y etiquetas ocurre al cargar; un error indica la ruta y el campo (D-040).
- Lectores de Gmail: `tools/responses.py` (`gmail_messages_read`, `gmail_messages`, `gmail_message`, `gmail_next_page`, `gmail_labels`).

## La pasada de correo (D-079)

Una escritura de Gmail en production solo pasa si el mensaje lo leyó una pasada abierta. El servicio de triage (paso 2b) es el dueño del ciclo:

```python
passes = MailPasses()  # en api/app.py, junto al registro y la procedencia
mail_pass = passes.open(
    rule_label_names
)  # abre la pasada; rule_label_names: nombres de las reglas `labels`
# ... las lecturas de la pasada: search_threads y get_message llenan la pasada
#     (el hook de procedencia lo hace en production); list_labels resuelve las etiquetas propias
mail_pass.observe(messages)  # opcional: el servicio también puede registrar lecturas
passes.close()  # al terminar; una pasada cerrada no registra ni escribe
```

Reglas de la pasada:

- **Una sola pasada abierta.** `open` lanza `PassAlreadyOpenError` si hay otra.
- **Primera lectura gana.** Un mensaje guarda los `labelIds` de su primera lectura en la pasada. Una lectura posterior (tras una escritura) no cambia esa foto, así que la inversa de una papelera sigue siendo exacta (D-085).
- **Etiquetas propias por nombre.** `resolve_labels(mapa nombre→id de list_labels)` conserva solo los nombres de las reglas. Una etiqueta de regla que Gmail no tiene queda sin id, y no se escribe (D-080).
- **Cerrar limpia.** `close()` vacía la pasada. Fuera de una pasada abierta, toda escritura de Gmail en production se rechaza (`tools/mail_production.py`).
- `MailPasses.labels_before(message_id)` da la foto de un mensaje para la inversa de la papelera; sin pasada abierta o sin lectura del mensaje, no hay foto y la papelera no es deshacible.

El filtro consulta la pasada a través de `Provenance.open_mail_pass()`. El registro de acciones la usa para la foto (`ActionsRegistry(previous_labels=passes.labels_before)`).

## Qué escribe production

Solo lo que `tools/mail_production.py` admite, y solo sobre mensajes observados en la pasada abierta: `trash_message`, `untrash_message`, `update_message_labels` (quitar `UNREAD`; poner `UNREAD`, o poner `INBOX` como segunda llamada de una deshacer), y `label_message`/`unlabel_message` con etiquetas propias de las reglas. `create_label`, las escrituras de hilo y las etiquetas del sistema o de categoría se rechazan.

## Pendiente conocido

- **Deshacer fuera de una pasada.** La regla de D-079 rechaza toda escritura de production sin pasada abierta, y el deshacer de una papelera es una escritura. Un deshacer hecho días después de la pasada se rechaza con `profile`. Sigue abierto cómo admitirlo sin debilitar la regla (ver el reporte de la feature 2).

## Cómo probar

Desde `backend/`:

```powershell
uv run pytest tests/test_mail_responses.py tests/test_mail_rules.py tests/test_mail_passes.py
uv run pytest tests/test_mail_observation.py tests/test_mail_production.py tests/test_mail_injection.py tests/test_mail_undo.py
```

Los lectores usan la captura de la fase 4 (`tests/fixtures/gmail/search_threads.json`, con datos de ejemplo). Las pruebas corren contra el filtro real y el FakeBrain, nunca contra Gmail (D-012).
