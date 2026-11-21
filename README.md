## MINIEDUQUITO: aula web independiente

En el mismo dominio de Render, `/` y `/aulia` sirven el aula conectada; `/whatsapp` mantiene su webhook. No existe acceso demo ni máximo diario impuesto por la web. Envía con Enter o el botón; Shift + Enter inserta un salto de línea. El servidor usa `anthropic/claude-sonnet-4.5` para la web y conserva el modelo anterior en WhatsApp. Si el proveedor usa otro identificador para Sonnet, configura `WEB_SONNET_MODEL`. La clave del proveedor necesita acceso al modelo; si falla, el chat identifica la respuesta como respaldo pedagógico.

Para habilitar el aula configura `AULIA_SECRET` (secreto estable de al menos 32 caracteres) y `AULIA_TEACHER_KEY` (solo docentes). El estudiante ingresa con establecimiento, RUT y nombre declarados. La web usa `audit.database()`: en la misma Turso de WhatsApp, `web_named_enrollments` asocia establecimiento, nombre y referencia protegida del RUT; `web_consultations` guarda preguntas, respuestas, origen y fecha con ese registro. Las tablas anteriores y el informe WhatsApp no cambian. No se envían los campos de registro al proveedor del modelo. Las sesiones web antiguas deben volver a ingresar. No publiques estas tablas ni expongas el token de Turso al navegador.

Los datos son declarados, no acreditan identidad ni matrícula. Las políticas docentes siguen siendo del aula general. Antes de abrir el aula masivamente revisa el tratamiento de datos de menores, permisos de lectura, retención y límites globales de tráfico y gasto. El monitor 5M es un diseño de referencia.
# Mineduquito: tutor escolar por WhatsApp

Mineduquito ayuda a estudiantes a resolver dudas después de clases y a orientar investigaciones escolares. Su estilo de tutoría se configura en `SYSTEM_PROMPT` en `main.py`. Puede explicar conceptos y analizar textos que comparta el estudiante; no navega por internet ni se presenta como un canal oficial del Mineduc.

La persona escribe al número de WhatsApp Business y recibe la respuesta en ese chat. Meta transporta los mensajes; el proveedor configurado genera la respuesta. Al modelo solo se envían el texto y hasta cuatro intercambios recientes del contacto, no el número como metadato. Python 3.11+, sin dependencias externas.

## Conectar el número

1. En tu app de Meta for Developers configura WhatsApp. En **WhatsApp → Configuración de la API**, identifica el **ID del número de teléfono** (no el número visible ni el ID de la cuenta de negocio). Si usas el número de prueba, añade y verifica tu teléfono como destinatario de prueba.
2. Junto al script, configura `.env` con una línea `NOMBRE=valor` por variable. Conserva `OPENAI_BASE_URL` y `OPENAI_API_KEY` para Haiku. Añade:

   | Variable | Valor |
   | --- | --- |
   | `META_PHONE_NUMBER_ID` | ID del número emisor |
   | `META_ACCESS_TOKEN` | Token nuevo autorizado para ese número con `whatsapp_business_messaging` |
   | `META_GRAPH_VERSION` | Opcional: si queda vacía se usa `v23.0` |
   | `META_APP_SECRET` | Secreto de la aplicación, en la configuración básica de Meta. Sin él, el servidor permite verificar el webhook pero responde 503 a los POST y no procesa mensajes. Reinicia después de configurarlo. |
   | `META_VERIFY_TOKEN` | Cadena aleatoria privada que eliges tú y repites en el panel al verificar el webhook |

   Revoca cualquier token compartido. Pega el token nuevo justo después de `META_ACCESS_TOKEN=`, sin comillas ni el prefijo `Bearer`. No publiques `.env`.
3. Para alojarlo sin túnel, sube el proyecto a GitHub **sin `.env`**. En Render elige **New → Blueprint** o reutiliza el servicio existente. Configura los secretos anteriores y el almacenamiento privado descrito abajo. El servicio gratuito puede suspenderse por inactividad.
4. Cuando el servicio esté **Live**, copia su URL HTTPS del panel de Render y añade `/whatsapp`. En **WhatsApp → Configuración → Webhook**, pega esa dirección y usa el mismo `META_VERIFY_TOKEN` configurado en Render. Verifica, suscribe el campo **messages** y comprueba que la app esté suscrita a la cuenta de WhatsApp Business del número. Desde un teléfono autorizado escribe «Hola» y luego haz una repregunta.

## Alcance

### Registro obligatorio para usar el tutor

**Registro en Turso (sin Google ni disco de pago en Render).** Crea una base privada en https://turso.tech/ y copia la URL de la base y un token de esa base con permiso de escritura. En el servicio de Render define `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN` y `REPORT_ADMIN_PHONE` (números internacionales sin `+`, separados por comas). Deja sin configurar `SHEETS_SCRIPT_URL` y `SHEETS_SECRET`. Despliega el código: al arrancar crea las tablas. Los consentimientos y consultas quedan en la base, no en el disco de Render. El comando `dame el informe oficial` adjunta al chat autorizado el Excel completo; no publica un enlace. No importa historiales anteriores automáticamente. Revisa cuotas, copias de seguridad y autorización institucional antes de usar datos reales.

**Alternativa para instalaciones que ya usan Google Drive:**

1. Para el prototipo usa la hoja indicada en `Registro.gs`. Solo esa hoja admite acceso público de edición. Usa datos ficticios: quien tenga el enlace puede alterar o borrar el registro, y el ID del prototipo figura en el código. Para alumnos reales usa una hoja restringida distinta y configura `SPREADSHEET_ID`.
2. En https://script.google.com crea un **proyecto independiente privado** con una cuenta que pueda editar la hoja. Pega `Registro.gs`. No vincules el proyecto a la hoja pública ni compartas el script. En Configuración del proyecto agrega la propiedad `SHEETS_SECRET` con una contraseña aleatoria exclusiva de al menos 32 caracteres.
3. **Implementar → Nueva implementación → Aplicación web**: ejecutar como **yo** y acceso **cualquier persona** para que Render pueda hacer POST sin iniciar sesión. Autoriza el script y copia su URL terminada en `/exec`. Esto habilita el punto de entrada del script, **no comparte la hoja**. El script exige el secreto y solo permite acceso general no privado para la hoja de demostración. Si tu centro bloquea este tipo de implementación, consulta a su administrador. Si editas el código, actualiza la implementación a una versión nueva.
4. En **Render → servicio web → Environment** guarda `SHEETS_SCRIPT_URL` (la URL `/exec`), `SHEETS_SECRET` (la misma contraseña) y `REPORT_ADMIN_PHONE` (los números autorizados separados por comas, internacionales sin `+` ni espacios). Guarda y despliega el código. No envíes la contraseña por chat. No necesitas variables D1 ni `AUDIT_DIR`.
5. Prueba una consulta con consentimiento. Desde un número autorizado escribe **dame el informe oficial**. Se envía el enlace estable a la pestaña **Consultas**; la hoja de demostración conserva los permisos existentes en Drive. El bot crea también **Autorizaciones**. Los mensajes pendientes de confirmación de envío por Meta figuran con `Enviado=no`. No edites las columnas de control. Se aplican las cuotas de Apps Script y Sheets; limita los editores y mantén copias privadas. Los datos de un backend anterior no se importan solos.

Antes de activarla, acuerda con el establecimiento quién puede revisar los mensajes, la autorización necesaria para menores y un plazo de borrado (incluidas copias y exportaciones). No hay eliminación automática. Limita el acceso al disco y a la consola a personal autorizado. No uses el registro como única evidencia para sancionar.

El primer mensaje explica el registro y pide nombre y apellido. Después pregunta el curso (por ejemplo, `7° básico B` o `segundo medio`). A quienes ya tienen nombre registrado solo les pide el curso pendiente. No se requiere confirmación separada. El saludo, el nombre y el curso no se tratan como preguntas. El Excel conserva el historial y muestra **Teléfono, Nombre, Curso y Pregunta**.

Con Google Drive se actualiza una sola hoja y el enlace no cambia. Los modos de almacenamiento anteriores siguen disponibles para instalaciones existentes.

Solo responde a mensajes entrantes, no inicia conversaciones. Esta versión local procesa los mensajes en serie; el historial y la deduplicación son limitados y se pierden al reiniciar. Para producción usa HTTPS estable, una cola persistente para confirmar los webhooks rápidamente y almacenamiento compartido. Comprueba que el uso previsto de IA esté permitido por las condiciones vigentes de WhatsApp Business antes de abrirlo al público.

Pruebas locales sin llamadas externas: `python -m unittest -v`.