<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>Ajedrez en línea para la familia ZX Spectrum y los escritorios actuales.</strong><br>
  Direct TCP o MQTT · ZX Spectrum clásico, Next y Spectranext · Windows, macOS y Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/versi%C3%B3n-1.5-blue" alt="Versión 1.5">
  <img src="https://img.shields.io/badge/protocolos-Direct%20TCP%20%7C%20MQTT-2ea44f" alt="Protocolos: Direct TCP y MQTT">
  <img src="https://img.shields.io/badge/escritorio-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="Escritorio: Windows, macOS y Linux">
  <img src="https://img.shields.io/badge/Spectrum-cl%C3%A1sico%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum: clásico, Next y Spectranext">
  <img src="https://img.shields.io/badge/licencia-GPL--2.0-555" alt="Licencia: GPL 2.0">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a><br>
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest">Descargar</a> ·
  <a href="docs/README.es.md">Documentación para desarrolladores</a> ·
  <a href="client/README.es.md">Guía del cliente Qt</a>
</p>

---

Shatranj permite jugar al ajedrez en red desde un Spectrum original de 48K, un
Spectrum Next, un Spectrum equipado con el cartucho Spectranext o el cliente Qt
para Windows, macOS y Linux. Todos los clientes utilizan el mismo protocolo y
las mismas reglas, de modo que cualquier plataforma compatible puede jugar
contra cualquier otra.

Juega Spectrum contra Spectrum, Spectrum contra escritorio o escritorio contra
escritorio. Usa una conexión directa cuando el invitado pueda alcanzar al
anfitrión, o una sala MQTT cuando la conexión directa no sea práctica. No se
necesitan cuentas ni un servidor central de partidas.

## Por qué Shatranj

|  |  |
| --- | --- |
| **Juego** | Spectrum ↔ Spectrum, Spectrum ↔ escritorio o escritorio ↔ escritorio |
| **Conexión** | Direct TCP, MQTT mediante un broker y una sala compartidos, o MATCH en Spectranext |
| **Plataformas** | ZX Spectrum clásico, Spectrum Next, Spectranext, Windows, macOS y Linux |
| **Partida** | Ayudas legales, relojes, historial, chat, tablas, abandono, deshacer jugadas, partidas guardadas y estadísticas de la partida |
| **Revisión** | Repasa un PGN o un historial completo del Spectrum sin conexión. Abre un guardado de Qt para ver su posición. |
| **Stockfish** | El cliente de escritorio puede dejar que Stockfish juegue por ti contra cualquier rival |
| **Resistente** | Los clientes Spectrum reanudan una partida interrumpida por un cuelgue, un reset o un corte de corriente |
| **Partidas coherentes** | Las mismas reglas, protocolo y comportamiento de sesión en todos los clientes |
| **Versiones retro nativas** | TAP + OVL + DAT para Classic y Spectranext; un NEX autocontenido para Next |

## Novedades de la versión 1.5 — Move by Move

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/screenshots/shatranj-1.5-hero.png">
    <img src="docs/screenshots/shatranj-1.5-hero.webp" alt="La Partida de la Ópera de Morphy jugada en directo en 3D en un ZX Spectrum Classic, un Spectrum Next y el cliente de escritorio" width="880">
  </picture>
</p>

- **3D en todas las pantallas.** Classic y Spectranext dibujan las piezas CLASSIC, ISOMET y SCULPT. En Next, CALIF, MPCHESS y TOTOY tienen sus propios modelos 3D. En el escritorio puedes girar la cámara y acercarte. Cambia VIEW en Setup o durante la partida.
- **Repasa partidas sin conexión.** Recorre un PGN o una partida guardada del Spectrum, jugada a jugada, en Spectrum o en el escritorio. En Spectrum, **GOTO** salta a una jugada, **AUTO** reproduce la partida y **F** marca un favorito.
- **Notas privadas.** En Spectrum, **OFFER → NOTE** fija una nota en la posición. Se guarda con la partida y vuelve a aparecer al repasarla en Spectrum o en el escritorio.
- **Corona con cualquier pieza en Spectrum.** Previsualiza dama, torre, alfil o caballo en la casilla y confirma.
- **Sonido y estadísticas en directo.** Los avisos AY, o el altavoz del 48K, anuncian la jugada del rival, el jaque, las ofertas y el chat. En Classic y Next, **STATS** sigue abierto mientras juegas.
- **Más fácil encontrarse.** Si un servidor MQTT cae, el anfitrión elige uno de los dos de reserva y comparte el nuevo código de sala. Las partidas MATCH de Spectranext pueden ser privadas con un código de cuatro caracteres.
- **Seis idiomas.** El manual del escritorio (**F1**) y esta guía están en inglés, español, francés, alemán, chino y japonés.

<p align="center">
  <a href="docs/releases/1.5.es.md"><strong>Notas de la versión 1.5</strong></a> ·
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><strong>Descargar Shatranj 1.5</strong></a>
</p>

## Índice

- [Novedades de la versión 1.5 — Move by Move](#novedades-de-la-versión-15--move-by-move)
- [Plataformas y protocolos](#plataformas-y-protocolos)
- [Descarga](#descarga)
- [Instalación](#instalación)
- [Inicio rápido](#inicio-rápido)
- [Galería](#galería)
- [Juegos de piezas y temas de tablero](#juegos-de-piezas-y-temas-de-tablero)
- [Uso de Shatranj](#uso-de-shatranj)
- [Compilar desde el código fuente](#compilar-desde-el-código-fuente)
- [Desarrollo](#desarrollo)
- [Créditos y licencia](#créditos-y-licencia)

## Plataformas y protocolos

| Cliente | Plataformas | Modos de red | Distribución |
| --- | --- | --- | --- |
| Escritorio Qt | Windows, macOS, Linux | Direct TCP, MQTT | Paquete o ejecutable de la plataforma |
| ZX Spectrum clásico | ZX Spectrum de 48K o 128K | Direct TCP, MQTT | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| Spectrum Next | ZX Spectrum Next | Direct TCP, MQTT | `SHATRANJ.nex` |
| Spectranext | ZX Spectrum con cartucho Spectranext | Direct TCP, MQTT, MATCH (firmware 1.2+) | Arranque directo o instalador guiado desde la web |

Direct TCP es una conexión entre pares: el invitado debe poder alcanzar la
dirección y el puerto del anfitrión. MQTT evita exigir una conexión entrante
directa; ambos clientes se conectan en su lugar al mismo broker y sala.

### Hardware Spectrum

El juego en red de Classic y Next utiliza un enlace UART-ESP compatible con
firmware ESP-AT. El cliente clásico también necesita divMMC/esxDOS para
cargar sus ficheros OVL y DAT. Una UART compatible con ZX-Uno requiere control
de flujo CTS en la transmisión del ESP;
[NetManZX](https://github.com/IgnacioMonge/NetManZX) configura el ajuste
necesario.
La versión de Next es autocontenida, por lo que solo hay que copiar el fichero
NEX. La edición Spectranext usa la red del propio cartucho, requiere el firmware
1.0 o posterior (1.2+ para MATCH) y se inicia desde su dirección web,
directamente o mediante un instalador guiado.

## Descarga

Descarga las versiones listas para usar desde la
[última publicación](https://github.com/IgnacioMonge/shatranj/releases/latest).
Elige el paquete de escritorio para tu sistema operativo, el conjunto de tres
ficheros para Classic o el NEX autocontenido para Next. La edición Spectranext
se inicia en cambio desde su dirección web; consulta
[Cartucho Spectranext](#cartucho-spectranext).

## Instalación

### Escritorio

Descarga el paquete para Windows, macOS o Linux, extráelo si es necesario e
inicia Shatranj. No se necesita hardware Spectrum para jugar entre clientes de
escritorio.

### ZX Spectrum clásico

Copia `SHATRANJ.tap`, `SHATRANJ.OVL` y `SHATRANJ.DAT` en el mismo directorio de
la tarjeta divMMC, conserva sus nombres y carga `SHATRANJ.tap`.

### Spectrum Next

Copia `SHATRANJ.nex` en la tarjeta SD del Next e inícialo desde el navegador de
NextZXOS.

### Cartucho Spectranext

1. Actualiza el cartucho al **firmware de Spectranext 1.0 o posterior** (con
   un firmware anterior se detiene en `FIRMWARE OUTDATED: SEE README`) y
   configura el cartucho y la Wi-Fi siguiendo las
   [instrucciones oficiales de Spectranext](https://docs.spectranext.net/tutorials/setting-up-mounts).
2. En el menú de Spectranext, selecciona **Load Resource URL** e introduce una
   de estas direcciones:
   - <code>https://ignaciomonge.github.io/shatranj/</code> para jugar
     directamente sin instalar nada. Shatranj se descarga de la web en cada
     arranque, así que siempre ejecutas la última versión.
   - <code>https://ignaciomonge.github.io/shatranj/install/</code> para
     ejecutar el instalador guiado, que instala Shatranj en el almacenamiento local del
     cartucho y lo inicia. En adelante, inicia `SHATRANJ.ZX` desde el XFS
     local; para actualizar, vuelve a cargar la dirección.
3. En ambos casos, la configuración y las partidas guardadas se quedan en el
   almacenamiento local del cartucho. Las dos formas de arranque las
   comparten y las actualizaciones las conservan.
4. Para usar **MATCH**, actualiza al firmware **1.2 o posterior**. Con un
   firmware anterior compatible, LINK ofrece DIRECT y MQTT y muestra
   `MATCH NEEDS FIRMWARE 1.2+` al enfocarlo. Una configuración MATCH guardada
   se abre como DIRECT.

Un ZIP de GitHub Releases no es un recurso montable de Spectranext; introduce
una de las direcciones HTTPS anteriores.

## Inicio rápido

1. Inicia Shatranj en ambos clientes.
2. Elige **Host** en un cliente y **Guest** en el otro.
3. Selecciona **Direct** o **MQTT** en ambos lados.
4. En Direct, introduce en el invitado la dirección y el puerto del anfitrión.
   En MQTT, introduce el mismo broker, puerto y sala en ambos clientes.
5. El anfitrión elige el color y comienza la partida. El invitado espera el
   establecimiento de la conexión y juega cuando el indicador de turno lo
   permite.
6. Usa el panel de chat o la entrada de texto del Spectrum para comunicarte
   durante la partida.

### MATCH (Spectranext)

Ambos jugadores necesitan un cartucho Spectranext con firmware 1.2 o posterior
(se recomienda 1.4) y distintas IP públicas. En Setup, elige **LINK MATCH**.
El anfitrión elige
**CREATE**, nombre y color, e inicia; aparece en la sala como `NAME (W)` o
`NAME (B)`. El rival elige **JOIN**, inicia, selecciona ese anfitrión con
ARRIBA/ABAJO y pulsa ENTER o SPACE. BREAK cancela.

Para una partida privada, el anfitrión pone **CODE ON** en Setup y comparte el
código de cuatro caracteres que aparece, que también queda en la fila de
estado. El invitado lo teclea en **CODE** antes de iniciar; el anfitrión sale
en la lista, marcado con `*`, cuando pulsa START. Un código erróneo deja la
lista abierta con `WRONG CODE`.

MATCH empareja los cartuchos mediante el servicio del firmware y después usa
el protocolo de juego DIRECT de Shatranj. Para jugar contra Classic, Next o
Qt, selecciona DIRECT o MQTT en ambos clientes.

### Direct TCP

El anfitrión escucha en el puerto TCP configurado. Comparte su dirección y
puerto con el invitado y comprueba que el firewall y el enrutamiento permiten
la conexión. Direct no utiliza un broker MQTT.

### MQTT

Ambos clientes se conectan al mismo broker y sala. MQTT resulta útil cuando una
conexión directa entre pares no es conveniente, siempre que ambos clientes
puedan acceder al broker. La segunda letra del código de sala elige el broker:
`C` HiveMQ (por defecto), `D` Mosquitto o `E` EMQX. Si uno cae, el anfitrión
elige otro y comparte el código nuevo.

## Galería

### 3D en el ZX Spectrum

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-classic-3d.png" alt="Piezas CLASSIC, ISOMET y SCULPT en 3D en el ZX Spectrum Classic, cada una sobre una paleta distinta" width="880"><br>
  <sub>Classic y Spectranext: CLASSIC, ISOMET y SCULPT sobre tres de las cinco paletas de tablero.</sub>
</p>

### 3D en el Spectrum Next

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-next-3d.png" alt="Piezas CALIF, MPCHESS y TOTOY en 3D en Spectrum Next, con rombos rojos en las jugadas legales del alfil de c4" width="880"><br>
  <sub>CALIF sobre Blue 3, MPCHESS sobre Green y TOTOY sobre Wood. Los rombos rojos marcan las jugadas legales de la pieza elegida.</sub>
</p>

### 3D en el escritorio

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-desktop-3d.png" alt="Tablero 3D del cliente de escritorio con los juegos de piezas Merida, California, Gioco y Kiwen-suwi" width="880"><br>
  <sub>Merida, California, Gioco y Kiwen-suwi. Activa la cámara para girar y acercarte.</sub>
</p>

### Repasa y anota

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-review.png" alt="Setup del Spectrum con GAME en REVIEW y la Partida de la Ópera repasada en 3D con su comentario PGN junto al tablero" width="592"><br>
  <sub>GAME: REVIEW en Setup y, después, la Partida de la Ópera en 3D con su comentario PGN en INFO.</sub>
</p>

## Juegos de piezas y temas de tablero

En Spectrum, elígelos en Setup o en **THEME** durante la partida. En el
escritorio, abre **Preferences → Board**.

### ZX Spectrum clásico y Spectranext

Los clientes Classic y Spectranext incluyen tres juegos de piezas de 16×16 —
**BERRY**, **SPICY** y **PIXEL** — y cinco paletas: **Classic**, **Blue**,
**Green**, **Cyan** y **Magenta**.

Con **VIEW** en **3D**, la fila **SET** de Setup y del menú de partida permite
elegir **CLASSIC** (Shatranj 2), **ISOMET** (isométrico de base cuadrada) o
**SCULPT** (Escultura).

<table>
  <tr>
    <th>Juegos de piezas</th>
    <th>Temas de tablero</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="Juegos de piezas BERRY, SPICY y PIXEL" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Temas Classic, Blue, Green, Cyan y Magenta" width="620"></td>
  </tr>
</table>

### ZX Spectrum Next

El cliente Next utiliza sprites por hardware de 16×16 con tres juegos de piezas
derivados de Lichess — **California**, **MPChess** y **TotoY** — y cinco temas de
tablero RGB333: **Black & White**, **Blue 3**, **Green**, **Brown** y **Wood**. Con **VIEW**
en **3D**, cada juego tiene sus propias piezas 3D sobre un tablero de 640×256.

<table>
  <tr>
    <th>Juegos de piezas de Next</th>
    <th>Temas de tablero de Next</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Juegos de piezas California, MPChess y TotoY en Spectrum Next" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Temas Black & White, Blue 3, Green, Brown y Wood en Spectrum Next" width="620"></td>
  </tr>
</table>

### Escritorio

El cliente Qt ofrece seis juegos de piezas — **california**, **gioco**,
**kiwen-suwi**, **merida**, **mpchess** y **totoy** — y cinco texturas de
tablero. Cada juego tiene también piezas 3D para **View: 3D board**.

## Uso de Shatranj

El anfitrión inicia la partida; ambos jugadores pueden solicitar tablas,
deshacer o restaurar una partida guardada compatible. Solo se aceptan
movimientos del bando cuyo turno aparece en pantalla.

Las partidas terminan sin revancha automática. Solo el anfitrión pide una
partida nueva. Spectrum muestra el resultado y, con la siguiente tecla, el
anfitrión ve `S:STATS  RESTART? Y/N` y el invitado `S:STATS  WAITING
OPPONENT`: S abre las estadísticas, cualquier tecla vuelve y la Y del
anfitrión solicita el reinicio. Rechazar la partida nueva, o BREAK, termina
la sesión para ambos. Qt ofrece **Game stats** a ambos jugadores y
**Restart Game** al anfitrión. Las estadísticas
incluyen tiempos de turnos completados y capturas; cargar una partida inicia
una muestra parcial.

### Revisar una partida

La revisión no necesita conexión y nunca modifica el fichero. En un Spectrum,
elige **REVIEW** como opción GAME de Setup y pulsa **LOAD**. La lista muestra tus
partidas guardadas y cada `.PGN` copiado en `/SYS/CONFIG` (`/CFG` en
Spectranext). En una SD FAT de Classic o Next puedes conservar el nombre largo
del PGN. La lista muestra su alias corto, por ejemplo `TORNEO~2`, y admite
la extensión en mayúsculas o minúsculas. TYPE indica PGN o STJ. Pulsa **F** para marcar o desmarcar una
favorita. Un asterisco delante del nombre indica que está marcada. **SAVE**
guarda los ajustes de REVIEW para el siguiente arranque. O/P o los cursores
recorren las jugadas y Q/A saltan a la primera o la última posición.
**PLAY → GOTO** va a una jugada. **AUTO** inicia la reproducción al abrir
y **EVERY** fija el intervalo (1–99 segundos). **NOTES** muestra los comentarios
del PGN o las notas guardadas en STJ2. **INFO** muestra los datos de partida.
En **THEME** puedes girar el tablero, alternar entre 2D y 3D y cambiar la notación.

En el escritorio, desconéctate y pulsa **Review**. Puedes recorrer las jugadas
de un PGN con una sola partida desde la posición inicial o las de un historial
completo del Spectrum. Un guardado de Qt se abre en la posición guardada.

### Controles de escritorio

| Acción | Control |
| --- | --- |
| Configurar una sesión | Elige Direct o MQTT, Host o Guest e introduce la dirección/puerto o el broker/sala |
| Mover una pieza | Haz clic en la casilla de origen y después en la de destino |
| Enviar texto o una jugada | Escribe en la línea de chat/entrada y pulsa Enter |
| Guardar o restaurar | Usa los botones o `/save [nombre]` y `/load [nombre]` |
| Inspeccionar el tráfico | Abre **Log** para ver los mensajes legibles RX/TX |
| Cambiar la apariencia o tu nombre | Abre **Preferences** (botón del engranaje, Ctrl+, o Cmd+,) para tablero, piezas, ayudas, nombre y Stockfish |
| Dejar que Stockfish juegue por ti | Instálalo en **Preferences > Engine** (con una pausa opcional antes de cada jugada) y pulsa el botón **♞** junto al engranaje; se vuelve violeta mientras juega Stockfish |
| Ver las estadísticas | Pulsa **Game stats** (botón de gráfico de barras) durante o después de la partida |
| Vista 3D y pantalla completa | Pulsa **3D** arriba a la derecha. Activa la estrella para girar con el ratón y usar el zoom. **F11** amplía el tablero y **Esc** sale. |
| Leer el manual | Pulsa **?** o **F1** y elige el idioma. [Leer el manual de escritorio](assets/pc-client/manual/manual.es.md). |

El cliente recuerda la configuración y las direcciones Direct válidas usadas
recientemente. También muestra los relojes de partida, turno y jugada.

### Controles de Spectrum

| Contexto | Control |
| --- | --- |
| Setup: moverse | Cursor arriba/abajo o `Q`/`A` recorren los controles; izquierda/derecha o `O`/`P` pasan entre los dos de una línea (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT) |
| Setup: cambiar una opción | Espacio o Enter hace rodar el valor siguiente en su sitio y lo confirma; en una fila aún sin responder confirma el valor mostrado y pasa a la siguiente |
| Setup: editar un campo de texto | Espacio o Enter en CODE, IP, ROOM, TIME o NAME; con NAME vacío (o ROOM, IP o CODE en JOIN) basta con empezar a escribir, y Caps Shift + `5`-`8` o BREAK salen sin escribir |
| Tablero: mover el cursor | Cursores (`5`/`6`/`7`/`8`) o `Q`/`A`/`O`/`P` |
| Tablero: seleccionar origen/destino | Espacio |
| Abrir y enviar la entrada de texto | Enter |
| Abrir el menú de partida | **EDIT** (`Caps Shift` + `1` en el teclado clásico) |
| Menú FILE | Elige una ranura con `Q`/`A`. Enter/Espacio carga una partida o guarda en una ranura libre. `S` guarda en la ranura seleccionada. Si está ocupada, `Y` confirma la sobrescritura y `N` o BREAK la cancela. `E` borra. |
| Estadísticas durante la partida (Classic/Next) | Elige **STATS**; cualquier tecla vuelve al tablero |
| Tras una partida | `S` abre las estadísticas; el anfitrión responde a `RESTART? Y/N` |
| Pantalla Acerca de | `C` muestra las novedades (Classic y Spectranext) |

Las pestañas de partida son **FILE · NTWRK · OFFER · THEME · STATS · INFO**.
Usa izquierda/derecha para elegir pestaña, arriba/abajo para recorrer sus acciones y Enter/Espacio para confirmar. **OFFER → NOTE** añade una nota privada a la posición. **THEME** reúne tablero, piezas (ASSET), ayudas, giro, vista y sonido. **INFO** abre la ayuda o la pantalla ABOUT.
STATS permanece abierto cuando juega el oponente y se actualiza al confirmar
la jugada, sin repintar el marco ni los encabezados. Los relojes y la conexión
siguen activos mientras lo consultas.

### Comandos de texto

| Entrada | Resultado | Disponibilidad |
| --- | --- | --- |
| `e2e4` | Enviar una jugada por coordenadas | Qt y Spectrum |
| `/draw` | Ofrecer tablas | Qt y Spectrum |
| `/resign` | Abandonar la partida | Qt y Spectrum |
| `/takeback` | Solicitar deshacer la última jugada | Qt y Spectrum |
| `/comment texto` | Guardar una nota privada de la posición, tras confirmar con Y | Spectrum |
| `/save [nombre]` | Guardar localmente la posición | Qt; usa FILE en Spectrum |
| `/load [nombre]` | Solicitar restaurar una posición guardada | Qt; usa FILE en Spectrum |

Cualquier otro texto se envía como chat. Al llevar un peón a la última fila,
Qt y todas las versiones de Spectrum muestran una dama en la casilla de destino
con un cursor parpadeante. Las flechas (o, en el Spectrum, los alias de
navegación habituales) alternan Q/R/B/N, **ENTER** confirma y **Esc** (Qt) o
**BREAK** (Spectrum) cancela. La fila de avisos muestra la ayuda de flechas y
ENTER, y la línea de entrada queda vacía. Las jugadas escritas
pueden indicar la pieza, como `e7e8n`. El
grupo OFFER del menú del Spectrum envía los mismos comandos `/takeback`,
`/draw` y `/resign`. Mientras Stockfish juega por ti, Qt rechaza esos tres:
esas decisiones son del motor.

## Compilar desde el código fuente

Inicializa la dependencia fijada de UartZX después de clonar, actualizar o
cambiar de rama:

```sh
git submodule update --init --recursive
```

En un checkout nuevo, usa `git clone --recurse-submodules`. Los archivos de
código fuente de GitHub no incluyen el contenido de los submódulos.
`make uartzx-updates` lista los cambios de UartZX sin mover la revisión fijada.

El punto de entrada soportado es el Makefile del repositorio:

```sh
make tap              # TAP + OVL + DAT del Spectrum clásico
make nex              # NEX autocontenido para Spectrum Next
make client-test      # compilación y pruebas de Qt
make test             # pruebas compartidas y de Spectrum en host
```

`make tap` escribe los ficheros Classic en `release/`; mantén juntos su TAP,
OVL y DAT. `make nex` escribe la imagen autocontenida de Next en
`release/Next/SHATRANJ.nex`.

## Desarrollo

Consulta la [documentación para desarrolladores](docs/README.es.md) para los
requisitos de compilación, la arquitectura, las especificaciones del protocolo
y la validación. Las instrucciones específicas del cliente de escritorio están
en la [guía de Qt](client/README.es.md).

## Créditos y licencia

- **Piezas BERRY:** basadas en [Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit) de [BerryArray](https://berryarray.itch.io).
- **Piezas SPICY:** basadas en [Chess Pieces](https://spicygame.itch.io/chess-pieces) de [Spicy Game](https://spicygame.itch.io).
- **Piezas PIXEL:** basadas en [Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/) de [Ben Rosen](https://benrosen.github.io).
- **Fuente Ikkle:** [Ikkle 4](https://www.dafont.com/es/ikkle-4.font) de Brixdee, base del texto compacto de Spectrum.
- El código y el arte de terceros conservan sus licencias y avisos originales.

Shatranj es software libre publicado bajo la
[GNU General Public License v2.0](LICENSE). Los términos de terceros figuran
en el [archivo de avisos](THIRD_PARTY_NOTICES.md).

## Autor

**M. Ignacio Monge Garcia — 2026**

Las incidencias y contribuciones son bienvenidas en el
[repositorio oficial](https://github.com/IgnacioMonge/shatranj).

<p align="center"><sub>Conectando el ZX Spectrum al ajedrez en línea desde 2026.</sub></p>
