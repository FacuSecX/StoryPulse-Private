# StoryPulse Private v4

<p align="center">
<img src="http://imgfz.com/i/DsjXu86.png" title="StoryPulse">
</p>
<br></br>




<p align="center">
<a href="https://github.com/FacuSecX"><img title="Autor" src="https://img.shields.io/badge/Author-Facu%20-blue?style=for-the-badge&logo=github"></a>
<a href=""><img title="Version" src="https://img.shields.io/badge/Version-3.0-red?style=for-the-badge&logo="></a>
</p>

<p align="center">
<a href=""><img title="System" src="https://img.shields.io/badge/Supported%20OS-Linux-orange?style=for-the-badge&logo=linux"></a>
<a href="https://paypal.me/FacuSecX"><img title="Paypal" src="https://img.shields.io/badge/Donate-PayPal-green.svg?style=for-the-badge&logo=paypal"></a>
</p>

<p align="center">
<a href="mailto:facusex@gmail.com"><img title="Correo" src="https://img.shields.io/badge/Correo-facusecX@gmail.com-blueviolet?style=for-the-badge&logo=gmai"></a>
<a href="https://t.me/FacuSecX"><img title="Chat" src="https://img.shields.io/badge/CHAT-TELEGRAM-blue?style=for-thjlje-badge&logo=telegram"></a>
</p>

**StoryPulse Private** es un bot de Telegram para realizar consultas automatizadas a Instagram mediante sesiones web independientes y previamente autenticadas.

Permite monitorear perfiles públicos y también perfiles privados a los que la cuenta de Instagram utilizada para la autenticación tenga acceso, realizar revisiones automáticas, descargar Stories, publicaciones e historias destacadas, almacenar el contenido localmente y mantener un registro persistente para evitar duplicados.

Está pensado principalmente para ejecutarse de forma continua en un servidor o VPS.

---

## Vista previa en Telegram

Ejemplo de una historia recibida con su fecha, hora y Story ID.

<p align="left">
  <img src="http://imgfz.com/i/uHT24Aw.png"
       alt="Ejemplo de una historia recibida con StoryPulse en Telegram"
       width="300">
</p>

---


## Funcionalidades

- 👤 Consulta de perfiles públicos y privados accesibles por la cuenta autenticada.
- ⏰ Programación de revisiones automáticas mediante intervalos de tiempo o mediante horarios específicos.
- 📸 Consulta y descarga automática de Stories.
- 🆔 Identificación de cada Story mediante su **Story ID / PK original de Instagram**.
- 🔁 Sistema antirepetición que evita descargar o reenviar Stories previamente procesadas.
- 🕒 Obtención de la fecha y hora original de publicación de cada Story.
- 👥 Gestión de cuentas directamente desde Telegram.
- 🔐 Verificación de acceso antes de agregar perfiles privados.
- 📥 Descarga completa de publicaciones de perfiles.
- 🖼 Soporte para fotografías, videos y carruseles con múltiples archivos.
- 💾 Almacenamiento local de Stories y publicaciones en el servidor.
- 📅 Conservación de metadatos básicos, IDs y fechas de publicación.
- 📋 Programaciones persistentes almacenadas en SQLite.
- 🔔 Notificaciones automáticas cuando se detectan Stories nuevas.
- 🌐 Integración opcional con un panel web para visualizar el contenido almacenado.
- 🩺 Verificación del feed autenticado de cada sesión de Instagram desde Telegram.
- 🔄 Comprobación manual del estado actual de las sesiones.
- 🚫 No abre deliberadamente el visor convencional de Stories ni ejecuta llamadas destinadas específicamente a marcarlas como vistas.
 - 🔐 **Sistema multi-autenticación:** varias cuentas de Instagram con sus propias sesiones; si falla una consulta, se intenta con otra sesión habilitada que tenga acceso registrado al mismo perfil.
- 🔄 **Programaciones variables entre sesiones:** elección de una o varias sesiones con acceso confirmado y rotación entre ellas en las revisiones automáticas, tanto por intervalos como por horarios específicos.
- ✨ **Descarga de Highlights o historias destacadas:** imágenes y videos organizados por perfil y carrusel, con progreso y resumen desde Telegram.
- 🎯 **Sesión preferida para cada cuenta monitoreada:** selección desde Telegram; la preferencia manual se conserva aunque una consulta necesite una alternativa autorizada.
- 🛡️ **Antirepetición mejorada:** control persistente por IDs, compartido entre sesiones, filtrado de elementos repetidos y protección frente a revisiones manuales y automáticas simultáneas.
- 🧹 **Reinicio selectivo de la antirepetición:** por perfil y por tipo de contenido —Stories, publicaciones o destacadas—, o de todos sus registros, con confirmación desde Telegram.
- 🧩 **Actualizar sesiones:** comprobación de una sesión nueva contra los perfiles agregados para incorporarla como respaldo donde tenga acceso, conservando las preferencias y el avance de la comprobación.
- ⭐ **Cuentas favoritas:** permite destacar perfiles en los menus
- 👤 **Crear Grupos de perfiles:** permite crear/eliminar y modificar grupos de perfiles ya añadidos para hacer revisiones rapidas
-  🎯 **Activar o desactivar Multimedia:** permite elegir si queremos que las historias se envien al chat de telegram
- 💾 **Sesiones independientes y persistentes:** cada cuenta conserva su archivo de autenticación, su estado y sus asociaciones entre reinicios.




## 🆕 Mejoras v4

Se añadió una modalidad de programación para perfiles individuales y grupos que **aleatoriza los horarios de ejecución** y, en las revisiones grupales, **el orden en que se consultan los perfiles**. Esto busca reducir los patrones repetitivos que Instagram puede identificar como comportamiento automático.

El bot también dispone de **tres métodos para obtener los datos**: si el primero falla, puede continuar con el segundo y luego con el tercero.

En conjunto, estas mejoras buscan darle **mayor autonomía al bot**, ayudándolo a recuperarse de fallos y a mantener las sesiones más estables, con menos intervención manual. Aun así, Instagram puede solicitar una verificación en alguna cuenta.

## 🛡️ Sistema de multiautenticación

Permite mantener múltiples sesiones de Instagram activas simultáneamente
dentro del mismo bot, mejorando su autonomía y tolerancia a fallos
mediante un sistema de sesiones preferidas y de respaldo.

- **Perfiles privados:** al añadir un perfil, el bot verifica qué sesiones
  tienen acceso autorizado. Asigna automáticamente una sesión como
  preferida y las demás con acceso como respaldo.

- **Perfiles públicos:** se asigna una sesión preferida por defecto
  y se registran las demás sesiones disponibles como respaldo.

- **Gestión automática de sesiones:** ante un fallo de conexión o una
  sesión expirada, el bot utiliza otra sesión válida. Si la consulta
  resulta exitosa, esta pasa a ser la sesión preferida del perfil.

- **Bloqueos y CAPTCHA:** las sesiones afectadas quedan temporalmente
  suspendidas hasta su recuperación o validación.

> [!NOTE]
> **Objetivo:** garantizar una mayor autonomía, estabilidad y continuidad
> operativa del bot, reduciendo la dependencia de una única sesión
> y minimizando la necesidad de intervención manual.


## 💾 Seguridad y Backups 

El instalador permite configurar una cuenta de MEGA para guardar los respaldos. Los backups pueden ejecutarse manualmente o de forma programada: el bot cifra el contenido con VeraCrypt, lo sube a MEGA y actualiza el botón de descarga. También elimina las copias antiguas para liberar espacio. Debe quedar capacidad suficiente para subir el nuevo respaldo antes de borrar el anterior. El plan gratuito de MEGA nos otorga 20 GB de espacio, eso significa que cada backup no debería exceder los 10 GB para poder subir el nuevo y eliminar el anterior.

Desde **Backups → Recuperar clave VC** podés descargar un archivo `.age` con la contraseña de VeraCrypt cifrada. Para abrirlo en tu PC necesitás tu **llave privada** y la **contraseña personal** que la protege. La llave privada permanece bajo tu control: no se incluye en el `.age` ni se envía al bot o al servidor.


## 🪪 Creación y gestión de sesiones

Desde una computadora con Windows e interfaz gráfica, ejecutar
`CREAR_SESSION.bat` para registrar cada cuenta de Instagram de forma independiente.

**Funcionamiento:**

- El script abre el navegador localmente para iniciar sesión en Instagram.
- Al detectar una cookie de sesión válida, registra y transfiere automáticamente la sesión al servidor.
- Una vez completada la transferencia, reinicia el servicio del bot para aplicar los cambios.

Estos scripts de automatización permiten **crear, renovar y eliminar sesiones**
sin necesidad de acceder al servidor ni transferir archivos manualmente.

> [!IMPORTANT]
> Es necesario descargar e instalar [WinSCP](https://winscp.net/eng/download.php)
> en Windows, ya que se utiliza para establecer la conexión con el servidor
> y realizar la transferencia segura de archivos.

## 📱👁️ Stories y registro de visualizaciones

La consulta de Stories se realiza mediante los datos proporcionados
por Instagram Web, descargando el contenido directamente desde sus
URLs multimedia, sin utilizar el visor convencional de Instagram.

El sistema no ejecuta deliberadamente solicitudes destinadas a
registrar visualizaciones de Stories.

> [!IMPORTANT]
> Instagram puede modificar sus mecanismos internos de consulta,
> seguimiento y registro de visualizaciones en cualquier momento.
> Por lo tanto, este método no garantiza el anonimato absoluto
> ni la ausencia de registros de visualización.
> Su comportamiento está sujeto a futuros cambios en la plataforma.




## 🖼️ Publicaciones

StoryPulse también permite descargar publicaciones de perfiles mediante Instagram Web.

Puede procesar:

- Fotografías.
- Videos.
- Carruseles.
- Publicaciones que contienen múltiples imágenes.
- Publicaciones que contienen múltiples archivos multimedia.

Cada publicación puede conservar información como:

```text
username
Post ID
fecha de publicación
cantidad de archivos
tipo de contenido
```

Los archivos son almacenados localmente en el servidor para permitir su conservación y utilización posterior desde Telegram o desde un panel web.

---

## 📌 Highlights o historias destacadas

Desde **Historias destacadas** en el menú principal se elige un perfil agregado para descargar sus carruseles de destacadas. La consulta utiliza la sesión preferida y, si hace falta, otra sesión con acceso registrado al perfil.

Las fotos y videos se conservan en el servidor, organizados por perfil y nombre del carrusel:

```text
HISTORYS_DIR/
└── perfil_objetivo/
    └── Higlights/
        ├── viajes/
        └── recuerdos/
```

`Higlights` es el nombre de carpeta utilizado por el código. Los títulos de los carruseles se normalizan para obtener nombres de carpeta válidos.

Telegram muestra el progreso, que se actualiza aproximadamente cada diez segundos, y un resumen de archivos nuevos y ya guardados. Esta función descarga al almacenamiento local; no envía todos los archivos multimedia al chat.

La antirepetición conserva el ID del carrusel y el ID original de cada Story. Repetir la consulta o utilizar otra sesión mantiene el registro del contenido ya descargado.

---

## 🟢 Estado de las sesiones

La opción **Estado** de Telegram comprueba el feed autenticado de cada sesión habilitada. Muestra el progreso, el resultado actual de cada cuenta y un resumen de perfiles y programaciones.

La comprobación utiliza Instagram y se realiza de forma secuencial, esperando su turno si hay otra consulta en curso. No descarga Stories ni modifica la antirepetición, las preferencias o el historial de errores de las consultas.

El resultado corresponde al momento de la comprobación del feed: no garantiza acceso a todos los perfiles ni que una consulta posterior vaya a funcionar.

Pueden aparecer situaciones como:

```text
HTTP 400 / HTTP 401 / HTTP 403 / HTTP 429
Redirección al login
Challenge / Checkpoint / CAPTCHA
Archivo ausente o inválido
Sesión vencida
```

Para revisar únicamente archivos, cookies y errores registrados, sin conectar a Instagram, puede utilizarse:

```bash
python probar_sesion_vps.py --local
```

Este diagnóstico se identifica como **sin comprobación remota**. La existencia de cookies no garantiza que Instagram acepte la siguiente consulta.

**Actualizar sesiones** es una función distinta: comprueba expresamente el acceso de una sesión nueva o pendiente a los perfiles agregados para incorporarla como respaldo donde corresponda.

---

# Instalación

## Requisitos

Se recomienda utilizar:

```text
Python 3.11 o superior
Linux Debian / Ubuntu
Playwright
Chromium
SQLite
Telegram Bot
Cuenta de Instagram
Servidor o VPS para funcionamiento 24/7
```

Para pruebas también puede ejecutarse localmente en Windows.

---

## 1. Descargar el proyecto

Clonar el repositorio:

```bash
git clone https://github.com/FacuSecX/StoryPulse-Private/

```

## 2. Ejecutar el instalador


```bash
cd StoryPulse-Private
bash server_install.sh

```



# Limitaciones

StoryPulse utiliza mecanismos internos de Instagram Web.

No utiliza la API oficial de Instagram para la consulta de Stories y publicaciones.

Instagram puede modificar sin previo aviso:

- Endpoints.
- GraphQL.
- Query hashes.
- Cookies.
- Estructuras JSON.
- Sistemas de autenticación.
- Sistemas antiautomatización.
- URLs multimedia.
- Políticas de acceso.

Una modificación importante de Instagram puede requerir actualizar StoryPulse.

---

# Aviso

Este proyecto debe utilizarse de forma responsable y únicamente sobre contenido al que la cuenta autenticada tenga acceso legítimo.

El acceso a perfiles privados depende exclusivamente de los permisos de la cuenta utilizada para iniciar sesión.

StoryPulse no evita controles de privacidad de Instagram y no proporciona acceso a contenido que la cuenta autenticada no pueda visualizar normalmente.

El comportamiento relacionado con visualizaciones de Stories, endpoints internos y mecanismos de Instagram puede cambiar en cualquier momento.


