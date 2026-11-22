# Mineduquito: tutor escolar por WhatsApp

Mineduquito ayuda a estudiantes a resolver dudas después de clases y a orientar investigaciones escolares. Su estilo de tutoría se configura en `SYSTEM_PROMPT` en `main.py`. Puede explicar conceptos y analizar textos que comparta el estudiante; no navega por internet ni se presenta como un canal oficial del Mineduc.

La persona escribe al número de WhatsApp Business y recibe la respuesta en ese chat. Meta transporta los mensajes; el proveedor configurado genera la respuesta. Al modelo solo se envían el texto y hasta cuatro intercambios recientes del contacto, no el número como metadato. Python 3.11+, sin dependencias externas.

## Conectar el número

1. En tu app de Meta for Developers configura WhatsApp. En **WhatsApp → Configuración de la API**, identifica el **ID del número de teléfono** (no el número visible ni el ID de la cuenta de negocio). Si usas el número de prueba, añade y verifica tu teléfono como destinatario de prueba.
2. Configura `OPENAI_BASE_URL=https://api.openai.com/v1` y `OPENAI_API_KEY` con una clave de un proyecto de OpenAI con acceso a `gpt-6.2-sol`. Si usas otro proveedor, comprueba que admita ese identificador y Chat Completions antes de desplegar. Usa las variables de entorno de Render o, solo para desarrollo local, `.env`. No subas claves a GitHub. Añade:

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

Los números autorizados pueden pedir el mismo informe con frases como `dame el informe oficial`, `dame el registro de prompts`, `dame la plantilla de registros del chatbot` o `dame tu registro completo`. También se admiten formas como `¿Me puedes enviar el informe oficial, por favor?`. «Plantilla» entrega el informe con datos, no un archivo vacío.

**Registro en Turso (sin Google ni disco de pago en Render).** Crea una base privada en https://turso.tech/ y copia la URL de la base y un token de esa base con permiso de escritura. En el servicio de Render define `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN` y `REPORT_ADMIN_PHONE` (números internacionales sin `+`, separados por comas). Deja sin configurar `SHEETS_SCRIPT_URL` y `SHEETS_SECRET`. Despliega el código: al arrancar crea las tablas. Los consentimientos y consultas quedan en la base, no en el disco de Render. El comando `dame el informe oficial` adjunta al chat autorizado el Excel completo; no publica un enlace. No importa historiales anteriores automáticamente. Revisa cuotas, copias de seguridad y autorización institucional antes de usar datos reales.

**Alternativa para instalaciones que ya usan Google Drive:**

1. Para el prototipo usa la hoja indicada en `Registro.gs`. Solo esa hoja admite acceso público de edición. Usa datos ficticios: quien tenga el enlace puede alterar o borrar el registro, y el ID del prototipo figura en el código. Para alumnos reales usa una hoja restringida distinta y configura `SPREADSHEET_ID`.
2. En https://script.google.com crea un **proyecto independiente privado** con una cuenta que pueda editar la hoja. Pega `Registro.gs`. No vincules el proyecto a la hoja pública ni compartas el script. En Configuración del proyecto agrega la propiedad `SHEETS_SECRET` con una contraseña aleatoria exclusiva de al menos 32 caracteres.
3. **Implementar → Nueva implementación → Aplicación web**: ejecutar como **yo** y acceso **cualquier persona** para que Render pueda hacer POST sin iniciar sesión. Autoriza el script y copia su URL terminada en `/exec`. Esto habilita el punto de entrada del script, **no comparte la hoja**. El script exige el secreto y solo permite acceso general no privado para la hoja de demostración. Si tu centro bloquea este tipo de implementación, consulta a su administrador. Si editas el código, actualiza la implementación a una versión nueva.
4. En **Render → servicio web → Environment** guarda `SHEETS_SCRIPT_URL` (la URL `/exec`), `SHEETS_SECRET` (la misma contraseña) y `REPORT_ADMIN_PHONE` (los números autorizados separados por comas, internacionales sin `+` ni espacios). Guarda y despliega el código. No envíes la contraseña por chat. No necesitas variables D1 ni `AUDIT_DIR`.
5. Prueba una consulta con consentimiento. Desde un número autorizado escribe **dame el informe oficial**. Se envía el enlace estable a la pestaña **Consultas**; la hoja de demostración conserva los permisos existentes en Drive. El bot crea también **Autorizaciones**. Los mensajes pendientes de confirmación de envío por Meta figuran con `Enviado=no`. No edites las columnas de control. Se aplican las cuotas de Apps Script y Sheets; limita los editores y mantén copias privadas. Los datos de un backend anterior no se importan solos.

Antes de activarla, acuerda con el establecimiento quién puede revisar los mensajes, la autorización necesaria para menores y un plazo de borrado (incluidas copias y exportaciones). No hay eliminación automática. Limita el acceso al disco y a la consola a personal autorizado. No uses el registro como única evidencia para sancionar.

El primer mensaje explica el registro y pide nombre y apellido. Después pregunta el curso (por ejemplo, `7° básico B` o `segundo medio`). A quienes ya tienen nombre registrado solo les pide el curso pendiente. No se requiere confirmación separada. El saludo, el nombre y el curso no se tratan como preguntas. El Excel conserva el historial y muestra **Teléfono, Nombre, Curso, Pregunta y Respuesta**.

Con Google Drive se actualiza una sola hoja y el enlace no cambia. Los modos de almacenamiento anteriores siguen disponibles para instalaciones existentes.

Solo responde a mensajes entrantes recientes. Descarta estados, reacciones, eventos de sistema y mensajes sin fecha válida o de hace más de 10 minutos. La memoria de conversación se pierde al reiniciar, pero la reserva del identificador de envío persiste en el registro compartido. Se prioriza no duplicar: si Meta no confirma el intento de envío o el proceso se corta después de reservarlo, no se vuelve a enviar por ese evento; el alumno puede escribir un mensaje nuevo. En instalaciones con Sheets también hay que publicar la nueva versión de `Registro.gs`. La protección no controla la hora a la que WhatsApp entrega un mensaje ya aceptado. Para producción usa HTTPS estable y almacenamiento compartido. Comprueba las condiciones vigentes de WhatsApp Business antes de abrirlo al público.

Con Turso el servidor atiende hasta ocho solicitudes HTTP en paralelo, sin procesar dos turnos del mismo número al mismo tiempo dentro de una instancia. Una consulta nueva de un alumno ya registrado necesita dos viajes a Turso antes de enviar a Meta (leer perfil y guardar/reservar) y uno después para confirmar. El Excel incluye solo envíos confirmados. Esto no cambia el modelo, las instrucciones, el historial ni los límites del proveedor. En Render, `Respuesta lenta` separa el tiempo del modelo del resto del procesamiento hasta la aceptación de Meta; no mide el arranque en frío ni la entrega al teléfono.

Pruebas locales sin llamadas externas: `python -m unittest -v`.