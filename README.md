# Mineduquito: tutor escolar por WhatsApp con Claude Haiku

Mineduquito ayuda a estudiantes a resolver dudas después de clases y a orientar investigaciones escolares. Su estilo de tutoría se configura en `SYSTEM_PROMPT` en `main.py`. Puede explicar conceptos y analizar textos que comparta el estudiante; no navega por internet ni se presenta como un canal oficial del Mineduc.

La persona escribe al número de WhatsApp Business y recibe la respuesta en ese chat. Meta transporta los mensajes; el endpoint compatible con OpenAI de IET Chile genera la respuesta con `anthropic/claude-haiku-4.5`. Al modelo solo se envían el texto y hasta cuatro intercambios recientes del contacto, no el número como metadato. Python 3.11+, sin dependencias externas.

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
3. Para alojarlo sin túnel, sube el proyecto a tu repositorio de GitHub **sin `.env`**. En Render elige **New → Blueprint**, conecta el repositorio y selecciona la rama que contiene `render.yaml`. Rellena en Render las seis variables solicitadas con los valores privados del bot y despliega. No necesitas ejecutar Python ni dejar encendido el PC. El plan gratuito puede suspenderse por inactividad y tardar en contestar el primer mensaje.
4. Cuando el servicio esté **Live**, copia su URL HTTPS del panel de Render y añade `/whatsapp`. En **WhatsApp → Configuración → Webhook**, pega esa dirección y usa el mismo `META_VERIFY_TOKEN` configurado en Render. Verifica, suscribe el campo **messages** y comprueba que la app esté suscrita a la cuenta de WhatsApp Business del número. Desde un teléfono autorizado escribe «Hola» y luego haz una repregunta.

## Alcance

### Registro obligatorio para usar el tutor

Para recibir el Excel por WhatsApp, configura `REPORT_ADMIN_PHONE` en el entorno del servidor con el único número autorizado (código de país y dígitos, sin `+` ni espacios). Desde esa cuenta escribe **dame el informe oficial**. Se usa el remitente del evento firmado por Meta, nunca un número escrito en el chat. Sin número configurado se deniega a todos. El registro `AUDIT_DIR` debe estar activo. El XLSX se adjunta sin crear una URL pública; protege el teléfono y sus copias de seguridad.

Antes de activarla, acuerda con el establecimiento quién puede revisar los mensajes, la autorización necesaria para menores y un plazo de borrado (incluidas copias y exportaciones). No hay eliminación automática. Limita el acceso al disco y a la consola a personal autorizado. No uses el registro como única evidencia para sancionar.

Antes de desplegar en Render, monta un disco persistente privado en `/var/data` (requiere un plan compatible, no el gratuito). Si ya tienes datos, conserva el disco y la misma ruta de `AUDIT_DIR`. Si no defines la variable, se detecta el montaje `/var/data` y se usa `/var/data/private-audit`. Para otro montaje, define `AUDIT_DIR` dentro de ese disco. Localmente se usa `private-audit` junto al código por defecto. Si no puede abrir el registro, el servicio no arranca: consulta el error en Logs. No apuntes a una carpeta efímera.

El primer mensaje recibe el aviso, incluso si dice `CONFIRMO`. Antes de aceptar se conserva únicamente el número y el estado pendiente, no las consultas. `NO` explica que el tutor requiere autorización; otra pregunta repite el aviso. Después del aviso, `CONFIRMO` o `ACEPTO` habilitan el tutor desde la siguiente consulta. La decisión se guarda por número en SQLite y sobrevive a reinicios. Las aceptaciones de versiones anteriores estaban en memoria: esos usuarios deberán confirmar una vez tras la actualización.

En `AUDIT_DIR`, `mensajes.sqlite3` conserva el historial y `informe-oficial.xlsx` es el único libro oficial. Después de cada respuesta registrada cuyo envío acepta Meta, el bot actualiza ese mismo libro con todas las filas, sin duplicar reintentos. No edites el Excel manualmente: se reconstruye desde SQLite. WhatsApp entrega una copia al momento de pedirla, no un documento sincronizado. Conserva el mismo disco entre despliegues y configura copias de seguridad privadas de la base para poder recuperarte de un fallo del almacenamiento.

Solo responde a mensajes entrantes, no inicia conversaciones. Esta versión local procesa los mensajes en serie; el historial y la deduplicación son limitados y se pierden al reiniciar. Para producción usa HTTPS estable, una cola persistente para confirmar los webhooks rápidamente y almacenamiento compartido. Comprueba que el uso previsto de IA esté permitido por las condiciones vigentes de WhatsApp Business antes de abrirlo al público.

Pruebas locales sin llamadas externas: `python -m unittest -v`.