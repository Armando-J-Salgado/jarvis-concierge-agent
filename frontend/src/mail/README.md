# frontend/src/mail

Datos del correo en el dashboard (fase 4, plan § 7; D-082, D-088, D-089).

- `model.ts`: la forma de GET /mail (el último triage, con el evento `panel` `mail`) y de GET /mail/cleanup (cada categoría con su tanda, conteos, aprobación, resultados y lotes; evento `panel` `mail_cleanup`), y de la página de mensajes. Las lecturas son tolerantes: una tanda o un mensaje mal formados se descartan uno a uno. El remitente y el asunto son texto plano.

La vista está en `src/components/CleanupView.tsx` (se abre desde el botón "Inbox cleanup" del dashboard, fuera de los cuatro paneles).

Cómo probar (desde `frontend/`): `npx vitest run src/mail src/components/CleanupView.test.tsx src/components/Dashboard.test.tsx`.
