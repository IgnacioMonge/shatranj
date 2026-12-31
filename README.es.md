<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>Ajedrez en línea y sin conexión para la familia ZX Spectrum y escritorio.</strong><br>
  Direct TCP, MQTT o MATCH · Motor integrado (CX1.2 / CX+2.0) · ZX Spectrum clásico, Next (2 MB) y Spectranext · Windows, macOS y Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/versi%C3%B3n-1.6.2-blue" alt="Versión 1.6.2">
  <img src="https://img.shields.io/badge/protocolos-Direct%20TCP%20%7C%20MQTT%20%7C%20MATCH-2ea44f" alt="Protocolos: Direct TCP, MQTT y MATCH">
  <img src="https://img.shields.io/badge/escritorio-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="Escritorio: Windows, macOS y Linux">
  <img src="https://img.shields.io/badge/Spectrum-cl%C3%A1sico%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum: clásico, Next y Spectranext">
  <img src="https://img.shields.io/badge/licencia-GPL--3.0--or--later-555" alt="Licencia: GPL 3.0 o posterior">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><img src="https://img.shields.io/badge/Descargar-Shatranj%201.6.2-238636?style=for-the-badge" alt="Descargar Shatranj 1.6.2"></a>
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><img src="https://img.shields.io/badge/Motor-CX1.2%20%C2%B7%20CX%2B2.0-8957e5?style=for-the-badge" alt="Motores Shatranj CX1.2 y CX+2.0"></a>
</p>

---

Juega al ajedrez entre dos jugadores desde un Spectrum de 48K, un Spectrum Next de 2 MB, un Spectrum con cartucho Spectranext o el cliente Qt para Windows, macOS y Linux — por Direct TCP, MQTT o MATCH en Spectranext, sin cuentas ni servidor central. Cuando no hay rival disponible, Shatranj juega contigo sin conexión desde el propio Spectrum gracias a su motor Z80 integrado ([CX1.2 / CX+2.0](https://ignaciomonge.github.io/shatranj/engine/)).

## Novedades en 1.6.2

<p align="center">
  <img src="docs/screenshots/shatranj-1.6.2-update.png" alt="Actualización automática en Shatranj 1.6.2: ZX Spectrum Next mostrando V1.6.2 AVAILABLE y el botón UPDATE en Setup, junto a ZX Spectrum Classic (128K) descargando el TAP único 1.6.2 con barra de progreso y ETA" width="880">
</p>

<p align="center">
  <img src="docs/assets/cx1-results.svg#gh-light-mode-only" alt="Shatranj (Classic CX1.2 / Next 2 MB CX+2.0, 2.200 partidas, sin THINK): Classic reloj propio (300 p. c/u) Colossus 4.2 95,5% (280-13-7), Quirkafleeg 48K 3.3 71,5% (191-47-62), Quirkafleeg NNUE 128K 2.1 51,3% (124-60-116), Stockfish 19 2100 71,2% (188-51-61); Next 2 MB 28 MHz 1-wait (200 p. c/u) Stockfish 19 2300 85,5% (156-30-14), Quirkafleeg Next Beta 4 45,5% (55-72-73); Classic límite 10 s (300 p. c/u) Colossus 4.2 98,5% (293-5-2), Quirkafleeg 48K 3.3 54,2% (130-65-105)." width="880">
  <img src="docs/assets/cx1-results-dark.svg#gh-dark-mode-only" alt="Shatranj (Classic CX1.2 / Next 2 MB CX+2.0, 2.200 partidas, sin THINK): Classic reloj propio (300 p. c/u) Colossus 4.2 95,5% (280-13-7), Quirkafleeg 48K 3.3 71,5% (191-47-62), Quirkafleeg NNUE 128K 2.1 51,3% (124-60-116), Stockfish 19 2100 71,2% (188-51-61); Next 2 MB 28 MHz 1-wait (200 p. c/u) Stockfish 19 2300 85,5% (156-30-14), Quirkafleeg Next Beta 4 45,5% (55-72-73); Classic límite 10 s (300 p. c/u) Colossus 4.2 98,5% (293-5-2), Quirkafleeg 48K 3.3 54,2% (130-65-105)." width="880"><br>
  <sub>Confirmación holdout a gran escala (sin THINK ni libro): Classic CX1.2 logra 51,09 % vs Quirkafleeg 128K 2.1 y 70,26 % vs 48K 3.3 (8 000 partidas/rival, AVG10; 59,05 % / 71,00 % en INFIN); Next 2 MB CX+2.0 logra 84,50 % vs Stockfish 19 2300 @ 25k (1 000 partidas), 72,75 % (+186,8 Elo a igual tiempo) vs CX+1.0 de la 1.6 y 45,50 % vs Quirkafleeg Next Beta 4 (200 partidas, 28 MHz 1-wait).</sub>
</p>

<p align="center">
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><strong>Informe interactivo de CX1.2 / CX+2.0</strong></a> ·
  <a href="docs/engine.md"><strong>Guía del motor</strong></a> ·
  <a href="docs/releases/1.6.2.es.md"><strong>Notas de la versión 1.6.2</strong></a> ·
  <a href="CHANGELOG.md"><strong>Historial de cambios</strong></a> ·
  <a href="#galería-y-juegos-de-piezas"><strong>Galería</strong></a> ·
  <a href="#inicio-rápido"><strong>Inicio rápido</strong></a>
</p>

<table>
  <tbody>
    <tr>
      <td><strong>Actualizaciones automáticas en Classic, Next y Escritorio</strong><br>Detección en línea al arrancar, barra de progreso y ETA, verificación SHA-256 en SD, sustitución segura con reversión (<code>SHATOLD.*</code>) y relanzado directo en Classic (TAP único) y Next NEX (28 MHz / <code>921600</code> baudios con RTS/CTS + respaldo a <code>115200</code>), además de descargas HTTPS verificadas con <code>sha256:</code> en Qt (Spectranext se actualiza desde la web / <code>/install/</code>).</td>
      <td><strong>TAP único autocontenido en Classic</strong><br><code>SHATRANJ.tap</code> (327 701 B) incluye programa, recursos, overlays y las seis redes neuronales de CX1.2 — sin ficheros <code>.OVL</code>, <code>.DAT</code> ni <code>.NET</code> aparte en la SD; arranca desde cualquier carpeta o nombre 8.3 bajo esxDOS.</td>
    </tr>
    <tr>
      <td><strong>Juega sin conexión contra CX1.2 y CX+2.0</strong><br><code>GAME → CPU</code> ejecuta <strong>CX1.2</strong> en Classic con divMMC (seis redes neuronales QAT int8+LUT de 32 KiB integradas, reloj de 7 tramos y constantes por fase), <strong>CX1.0</strong> en Spectranext y <strong>CX+2.0</strong> en Next de 2 MB (NNUE 3×H128 Q-split en 62/64 páginas, tabla de 512 KiB pura por fase, bitbase KPK de 24 KiB y reloj proporcional por fase). Sin red, sin PC.</td>
      <td><strong>Diez niveles y THINK</strong><br>Desde errores de principiante en LEVEL 0 hasta ~10 s/jugada en LEVEL 9 (Next busca hasta 13 medias jugadas a 28 MHz). <strong>THINK</strong> viene activado por defecto mientras <strong>ANALYSIS</strong> muestra la línea.</td>
    </tr>
    <tr>
      <td><strong>Libro de aperturas y finales</strong><br>294 posiciones de libro y el conocimiento específico para dar mate con alfil y caballo y sostener los finales de tablas clásicos.</td>
      <td><strong>Guarda, continúa y repasa partidas CPU</strong><br>Diez ranuras propias con notas privadas (<code>OFFER → NOTE</code>). Guarda o continúa en cualquier momento con <code>FILE → SAVE</code> / <code>FILE → LOAD</code>, o repásalas en <strong>REVIEW</strong>.</td>
    </tr>
    <tr>
      <td><strong>Arranca sin red</strong><br>Un Spectrum que no encuentra red al encenderse abre Setup por sí solo, listo para jugar <strong>CPU</strong> o abrir <strong>REVIEW</strong>.</td>
      <td><strong>3D redibujado y más Z80 a mano</strong><br>Piezas CLASSIC y SCULPT más limpias en Classic y Spectranext, ayudas de jugada más rápidas y más memoria libre en cada Spectrum.</td>
    </tr>
  </tbody>
</table>

## Plataformas y capacidades

| Cliente | Plataformas | Modos de red y juego | Distribución |
| --- | --- | --- | --- |
| **Escritorio Qt** | Windows, macOS, Linux | Direct TCP, MQTT, asistente Stockfish, Review | Paquete o ejecutable de la plataforma |
| **ZX Spectrum clásico** | ZX Spectrum de 48K o 128K | Direct TCP, MQTT, CPU sin conexión (9 medias jugadas) | `SHATRANJ.tap` (autocontenido) |
| **Spectrum Next** | ZX Spectrum Next (2 MB, 28 MHz) | Direct TCP, MQTT, CPU sin conexión (13 medias jugadas) | `SHATRANJ.nex` (autocontenido) |
| **Spectranext** | ZX Spectrum con cartucho Spectranext | Direct TCP, MQTT, MATCH (fw 1.2+), CPU sin conexión | Arranque directo o instalador guiado desde la web |

- **Todos juegan contra todos:** las mismas reglas, protocolo de red, ayudas legales, relojes, historial, chat, tablas/abandono/deshacer, guardar/restaurar y estadísticas en directo.
- **Resistente y útil sin conexión:** los Spectrum reanudan partidas interrumpidas por cuelgue, reset o corte de corriente; **REVIEW** repasa PGN, historiales de Spectrum y partidas CPU sin red, mientras Qt permite usar Stockfish o abrir guardados propios.

> [!NOTE]
> **Hardware Spectrum:** el juego en red de Classic y Next usa un enlace UART-ESP compatible con firmware ESP-AT (una UART compatible con ZX-Uno requiere control de flujo CTS en transmisión del ESP, configurable con [NetManZX](https://github.com/IgnacioMonge/NetManZX)); MQTT/ROOM requiere firmware ESP-AT con `AT+CIPRECVMODE` (probado con AT 1.7 y 2.x). Next usa un único fichero NEX y **exige 2 MB de RAM** desde la 1.6; Spectranext utiliza la red del propio cartucho (firmware 1.0+, 1.2+ para MATCH). `GAME → CPU` no necesita red, aunque Classic sigue necesitando divMMC/esxDOS para leer recursos, overlays y redes neuronales de CX1.2 desde `SHATRANJ.tap`.

## Descarga e instalación

Descarga las compilaciones listas para usar de **Shatranj 1.6.2** desde la [última publicación](https://github.com/IgnacioMonge/shatranj/releases/latest). Elige el paquete de escritorio para tu sistema operativo, el paquete de TAP único para Classic o el NEX autocontenido para Next; la edición Spectranext se inicia desde su dirección web.

### Escritorio

Descarga el paquete para Windows, macOS o Linux, extráelo si es necesario e inicia Shatranj. No se necesita hardware Spectrum para jugar entre clientes de escritorio.

### ZX Spectrum clásico

Copia `SHATRANJ.tap` en cualquier carpeta de la tarjeta divMMC y cárgalo. Dos peones giran sobre `loading` mientras el juego se descomprime y siguen en pantalla hasta que aparece el banner.

> [!NOTE]
> A partir de la 1.6.2, `SHATRANJ.tap` (`327 701` B) es autocontenido (programa, recursos, overlays y las seis redes neuronales de **CX1.2**, sin ficheros `.OVL`, `.DAT` ni `.NET` aparte en la SD) y arranca desde cualquier carpeta o nombre 8.3 bajo esxDOS.

### Spectrum Next

Copia `SHATRANJ.nex` en la tarjeta SD del Next e inícialo desde el navegador de NextZXOS.

> [!IMPORTANT]
> **Se requiere un Spectrum Next de 2 MB.** Desde Shatranj 1.6, `SHATRANJ.nex` exige 2 MB de RAM; en la 1.6.2, **CX+2.0** aloja su NNUE `3×H128` Q-split (`62/64` páginas) en los **bancos 48–63 y 96–110** (`770 560` B, reservando los bancos 64–95 para la TT de 512 KiB). Un Next de 1 MB no puede abrir la 1.6 ni versiones posteriores (tampoco para jugar en red) y debe seguir en **Shatranj 1.5**.

### Cartucho Spectranext

1. Actualiza el cartucho al **firmware de Spectranext 1.0 o posterior** (con un firmware anterior se detiene en `FIRMWARE OUTDATED: SEE README`) y configura el cartucho y la Wi-Fi siguiendo las [instrucciones oficiales de Spectranext](https://docs.spectranext.net/tutorials/setting-up-mounts).
2. En el menú de Spectranext, selecciona **Load Resource URL** e introduce una de estas direcciones:
   - `https://ignaciomonge.github.io/shatranj/` para jugar directamente sin instalar nada. Shatranj se descarga de la web en cada arranque, así que siempre ejecutas la última versión.
   - `https://ignaciomonge.github.io/shatranj/install/` para ejecutar el instalador guiado, que instala Shatranj en el almacenamiento local del cartucho y lo inicia. En adelante, inicia `SHATRANJ.ZX` desde el XFS local; para actualizar, vuelve a cargar la dirección.
3. En ambos casos, la configuración y las partidas guardadas quedan en el almacenamiento local del cartucho, se comparten entre ambos modos y se conservan al actualizar.
4. Para usar **MATCH**, actualiza al firmware **1.2 o posterior**. Con un firmware anterior compatible, LINK ofrece DIRECT y MQTT y muestra `MATCH NEEDS FIRMWARE 1.2+` al enfocarlo. Una configuración MATCH guardada se abre como DIRECT.

> [!NOTE]
> Un ZIP de GitHub Releases **no** es un recurso montable de Spectranext; introduce una de las direcciones HTTPS anteriores.

### Actualizaciones automáticas

- **Classic (`SHATRANJ.tap` único) y Spectrum Next (`SHATRANJ.nex`):** las compilaciones con servidor de actualizaciones configurado comprueban una vez al arrancar en línea (`BREAK` salta la comprobación; **UPD** / **UPDATE** en Setup y **INFO → UPDAT** en modo CPU sin conexión activan o desactivan la comprobación automática mediante `SHATNOUP`). Si confirmas, descarga por HTTP/1.0, verifica SHA-256 en la SD, sustituye de forma segura mediante `SHATOLD.*` con reversión ante error de disco y relanza directamente (Classic exige el nombre canónico `SHATRANJ.tap` en la carpeta actual; una copia renombrada pide actualización manual). HTTP en claro + SHA-256 protege frente a corrupción UART/SD y ficheros truncados o mezclados, pero no frente a un atacante activo en tránsito (MITM). *La OTA en red local pasó en hardware real en Classic con divMMC (`esxDOS 0.9.0`) y Next 2 MB KS3; siguen pendientes en hardware físico `esxDOS 0.8.x`, copias renombradas o en subcarpetas, Next KS2 a `921600` baudios con RTS/CTS y el feed público en vivo.*
- **Escritorio Qt:** consulta la última release de GitHub por HTTPS (`api.github.com`), muestra un aviso no modal (y el botón manual **Check for Updates** en Acerca de, además del menú Ayuda en macOS) y descarga el instalador verificado con `sha256:` mediante escritura atómica `QSaveFile` sin sobrescribir el ejecutable en marcha.
- **Spectranext:** fuera del alcance del actualizador integrado — el arranque web descarga siempre la última versión y la instalación local se actualiza volviendo a cargar `https://ignaciomonge.github.io/shatranj/install/`.

Consulta [docs/update-contract.md](docs/update-contract.md) para el contrato completo (en inglés).

## Inicio rápido

### Jugar contra el ordenador

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-cpu-setup.png" alt="Setup de Spectrum con GAME en CPU, CORE CX1.0, THINK activado y LEVEL 9" width="480">
</p>

1. En Setup, pon **GAME** en **CPU**.
2. Elige tu **COLOR** y un **LEVEL** de 0 a 9. **THINK** viene activado por defecto; desactívalo si prefieres.
3. Pulsa **START**.

**BREAK** pide al ordenador su mejor jugada hasta ese momento. **EDIT** abre el menú en partida: **FILE** guarda o continúa partidas CPU y **GAME** reinicia o sale. La [guía del motor](docs/engine.md) recoge los controles, los niveles y los resultados completos.

### Partida en red (Direct TCP, MQTT y MATCH)

1. Inicia Shatranj en ambos clientes.
2. Elige **Host** en un cliente y **Guest** en el otro, y selecciona **Direct** o **MQTT** en ambos lados (o **LINK MATCH** en Spectranext).
3. En **Direct TCP**, introduce en el invitado la dirección y el puerto del anfitrión y comprueba que el firewall y el enrutamiento permiten la conexión (Direct no usa broker MQTT). En macOS 12+, el receptor AirPlay ocupa el puerto TCP 5000 por defecto: elige otro puerto en ambos lados (o desactiva el receptor AirPlay) al alojar Direct en un Mac.
4. En **MQTT**, introduce el mismo broker, puerto y sala en ambos clientes; la segunda letra del código de sala elige el broker (`C` HiveMQ por defecto, `D` Mosquitto, `E` EMQX — si uno cae, el anfitrión elige otro y comparte el código nuevo).
5. En **MATCH (Spectranext)**, ambos jugadores necesitan firmware 1.2+ (se recomienda 1.4) en IP públicas distintas: el anfitrión elige **CREATE**, nombre y color, e inicia (`NAME (W)` o `NAME (B)`); el rival elige **JOIN**, inicia, lo selecciona con ARRIBA/ABAJO y pulsa ENTER o SPACE (BREAK cancela). Para partida privada, el anfitrión pone **CODE ON** y comparte el código de cuatro caracteres (visible también en la fila de estado); el invitado lo teclea en **CODE** antes de iniciar (`WRONG CODE` deja la lista abierta, y el anfitrión sale marcado con `*` al pulsar START). MATCH usa luego el protocolo DIRECT de Shatranj; contra Classic, Next o Qt, elige DIRECT o MQTT.
6. El anfitrión elige el color y comienza; comunicaos por el chat o el campo de texto cuando el indicador de turno dé paso.

## Galería y juegos de piezas

### 3D en el ZX Spectrum

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-classic-3d.png" alt="Piezas CLASSIC, ISOMET y SCULPT en 3D en un Spectranext, cada una sobre una paleta distinta" width="880"><br>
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

### Juegos de piezas y temas de tablero

En Spectrum, elígelos en Setup o en **THEME** durante la partida. En el escritorio, abre **Preferences → Board**.

#### ZX Spectrum clásico y Spectranext

Los clientes Classic y Spectranext incluyen tres juegos de piezas de 16×16 — **BERRY**, **SPICY** y **PIXEL** — y cinco paletas: **Classic**, **Blue**, **Green**, **Cyan** y **Magenta**.

Con **VIEW** en **3D**, la fila **SET** de Setup y **THEME → ASSET** durante la partida ofrecen tres juegos 3D: **CLASSIC** (Shatranj 2), **ISOMET** (piezas isométricas de base cuadrada) y **SCULPT** (Escultura).

<p align="center">
  <img src="docs/assets/piece-sets-3d.png#gh-light-mode-only" alt="Juegos de piezas 3D CLASSIC, ISOMET y SCULPT en el tablero del ZX Spectrum" width="760">
  <img src="docs/assets/piece-sets-3d-dark.png#gh-dark-mode-only" alt="Juegos de piezas 3D CLASSIC, ISOMET y SCULPT en el tablero del ZX Spectrum" width="760">
</p>

<table>
  <tr>
    <th>Juegos de piezas 2D</th>
    <th>Temas de tablero</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="Juegos de piezas BERRY, SPICY y PIXEL" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Temas Classic, Blue, Green, Cyan y Magenta" width="620"></td>
  </tr>
</table>

#### ZX Spectrum Next

El cliente Next utiliza sprites por hardware de 16×16 con tres juegos de piezas derivados de Lichess — **California**, **MPChess** y **TotoY** — y cinco temas de tablero RGB333: **Black & White**, **Blue 3**, **Green**, **Brown** y **Wood**. Con **VIEW** en **3D**, cada juego tiene sus propias piezas 3D sobre un tablero de 640×256.

<table>
  <tr>
    <th>Juegos de piezas de Next</th>
    <th>Temas de tablero de Next</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Juegos de piezas California, MPChess y TotoY en Spectrum Next" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Temas Black &amp; White, Blue 3, Green, Brown y Wood en Spectrum Next" width="620"></td>
  </tr>
</table>

#### Escritorio

El cliente Qt ofrece seis juegos de piezas — **california**, **gioco**, **kiwen-suwi**, **merida**, **mpchess** y **totoy** — y cinco texturas de tablero. Cada juego tiene también piezas 3D para **View: 3D board**.

## Uso de Shatranj y referencia

El anfitrión inicia la partida; ambos jugadores pueden solicitar tablas, deshacer o restaurar una partida guardada compatible. Solo se aceptan movimientos del bando cuyo turno aparece en pantalla.

Las partidas terminan sin revancha automática. Solo el anfitrión pide una partida nueva. Spectrum muestra el resultado y, con la siguiente tecla, el anfitrión ve `S:STATS  RESTART? Y/N` y el invitado `S:STATS  WAITING OPPONENT`: S abre las estadísticas, cualquier tecla vuelve y la Y del anfitrión solicita el reinicio. Rechazar la partida nueva, o BREAK, termina la sesión para ambos. Qt ofrece **Game stats** a ambos jugadores y **Restart Game** al anfitrión. Las estadísticas incluyen tiempos de turnos completados y capturas; cargar una partida inicia una muestra parcial.

La revisión no necesita conexión y nunca modifica el fichero. En un Spectrum, elige **REVIEW** en Setup y pulsa **LOAD** para ver tus guardados y cada `.PGN` copiado en `/SYS/CONFIG` (`/CFG` en Spectranext), o filtra con LIST. Classic y Next conservan nombres largos de PGN en SD FAT (muestra su alias corto, como `TORNEO~2`, y acepta mayúsculas o minúsculas). TYPE indica PGN o STJ; **F** marca o desmarca favoritas con un asterisco; **O/P** o cursores avanzan; **Q/A** saltan al principio o final; **PLAY → GOTO** va a una jugada; **AUTO** inicia la reproducción automática al abrir con el intervalo de **EVERY** (1–99 s); **NOTES** muestra comentarios PGN o notas STJ2; **INFO** datos de partida; **THEME** gira el tablero, alterna 2D/3D y cambia notación; **SAVE** guarda ajustes de REVIEW. En el escritorio, desconéctate y pulsa **Review** para abrir un PGN de una partida, un historial completo del Spectrum o un guardado de Qt en su posición.

<details>
<summary><strong>Controles de escritorio</strong> (tablero Qt, asistente Stockfish, cámara 3D, manual)</summary>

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
| Buscar actualizaciones | Pulsa **Check for Updates** en el diálogo Acerca de (o **Help → Check for Updates...** en macOS), o usa el aviso no modal de actualización |
| Leer el manual | Pulsa **?** o **F1** y elige el idioma. [Leer el manual de escritorio](assets/pc-client/manual/manual.es.md). |

El cliente recuerda la configuración y las direcciones Direct válidas usadas recientemente. También muestra los relojes de partida, turno y jugada.

</details>

<details>
<summary><strong>Controles de Spectrum</strong> (teclas de Setup, cursor, menú FILE, pestañas en partida)</summary>

| Contexto | Control |
| --- | --- |
| Setup: moverse | Cursor arriba/abajo o `Q`/`A` recorren los controles; izquierda/derecha o `O`/`P` pasan entre los dos de una línea (GAME/LINK, IP/PORT, NOTAT/COLOR, VIEW/SOUND, SET/HINT) |
| Setup: cambiar una opción | Espacio o Enter hace rodar el valor siguiente en su sitio (o ejecuta una fila de acción) |
| Setup: editar un campo de texto | Espacio o Enter en CODE, IP, ROOM, TIME o NAME; con NAME vacío (o ROOM, IP o CODE en JOIN) basta con empezar a escribir, y Caps Shift + `5`-`8` o BREAK salen sin escribir |
| Tablero: mover el cursor | Cursores (`5`/`6`/`7`/`8`) o `Q`/`A`/`O`/`P` |
| Tablero: seleccionar origen/destino | Espacio |
| Abrir y enviar la entrada de texto | Enter |
| Abrir el menú de partida | **EDIT** (`Caps Shift` + `1` en el teclado clásico) |
| Menú FILE | Elige una ranura con `Q`/`A`. Enter/Espacio carga una partida o guarda en una ranura libre. `S` guarda en la ranura seleccionada. Si está ocupada, `Y` confirma la sobrescritura y `N` o BREAK la cancela. `E` borra. |
| Estadísticas durante la partida | Elige **STATS**; cualquier tecla vuelve al tablero |
| Tras una partida | `S` abre las estadísticas; el anfitrión responde a `RESTART? Y/N` |
| Pantalla Acerca de | `C` muestra las novedades (Classic y Spectranext) |

Las pestañas de partida son **FILE · NTWRK · OFFER · THEME · STATS · INFO**. Usa izquierda/derecha para elegir pestaña, arriba/abajo para recorrer sus acciones y Enter/Espacio para confirmar. En una partida contra la CPU las pestañas son **FILE** (SAVE, LOAD), **GAME** (RESET, LEAVE), **OFFER**, **THEME**, **STATS** e **INFO** (THINK se elige en Setup). **OFFER → NOTE** añade una nota privada a la posición. **THEME** reúne tablero, piezas (ASSET), ayudas, giro, vista y sonido. **INFO** abre la ayuda o la pantalla ABOUT (y **UPDAT** en modo CPU sin conexión cuando hay servidor de actualizaciones configurado, para alternar `SHATNOUP`; en línea con DIRECT o MQTT solo aparecen HELP y ABOUT). STATS permanece abierto cuando juega el oponente y se actualiza al confirmar la jugada, sin repintar el marco ni los encabezados. Los relojes y la conexión siguen activos mientras lo consultas.

</details>

<details>
<summary><strong>Comandos de texto y coronación</strong> (<code>/draw</code>, <code>/resign</code>, <code>/takeback</code>, <code>/comment</code>)</summary>

| Entrada | Resultado | Disponibilidad |
| --- | --- | --- |
| `e2e4` | Enviar una jugada por coordenadas | Qt y Spectrum |
| `/draw` | Ofrecer tablas | Qt y Spectrum |
| `/resign` | Abandonar la partida | Qt y Spectrum |
| `/takeback` | Solicitar deshacer la última jugada | Qt y Spectrum |
| `/comment texto` | Guardar una nota privada de la posición, tras confirmar con Y | Spectrum |
| `/save [nombre]` | Guardar localmente la posición | Qt; usa FILE en Spectrum |
| `/load [nombre]` | Solicitar restaurar una posición guardada | Qt; usa FILE en Spectrum |

Cualquier otro texto se envía como chat. Al llevar un peón a la última fila, Qt muestra las cuatro piezas junto a la casilla de destino: pulsa una, o elígela con Q/R/B/N o las flechas y confirma con **Enter**; **Esc** cancela. Todas las versiones de Spectrum muestran una dama en la casilla de destino con un cursor parpadeante: las flechas o las teclas de navegación habituales alternan Q/R/B/N, **ENTER** confirma y **BREAK** cancela. En ellas, la fila de avisos muestra la ayuda de flechas y ENTER, y la línea de entrada queda vacía. Las jugadas escritas pueden indicar la pieza, como `e7e8n`. El grupo OFFER del menú del Spectrum envía los mismos comandos `/takeback`, `/draw` y `/resign`. Mientras Stockfish juega por ti, Qt rechaza esos tres: esas decisiones son del motor.

</details>

<details>
<summary><strong>Compilar desde el código fuente y guías técnicas</strong> (<code>make tap</code>, <code>make nex</code>, <code>make test</code>, <code>make client-test</code>)</summary>

Inicializa el submódulo UartZX en la revisión fijada después de clonar, actualizar o cambiar de rama (`cx-engine` se incluye en el árbol público):

```sh
git submodule update --init --recursive
```

En un checkout nuevo, usa `git clone --recurse-submodules`. Los archivos de código fuente de GitHub no incluyen el contenido de los submódulos. `make uartzx-updates` lista los cambios de UartZX sin mover la revisión fijada.

`make nex` usa un compilador C++17 del equipo (`CXX`) para compilar TramaZX desde los fuentes incluidos. El cliente Qt necesita Qt 6.10 o posterior.

El punto de entrada soportado es el Makefile del repositorio:

```sh
make tap              # SHATRANJ.tap autocontenido del Spectrum clásico (programa + DAT + OVL + 6 redes CX1.2)
make nex              # NEX autocontenido para Spectrum Next (2 MB, CX+2.0)
make client-test      # compilación y pruebas de Qt
make test             # pruebas compartidas y de Spectrum en host
```

`make tap` escribe la imagen autocontenida de Classic en `release/SHATRANJ.tap`. `make nex` escribe la imagen autocontenida de Next en `release/Next/SHATRANJ.nex`.

Consulta la [documentación para desarrolladores](docs/README.es.md) para los requisitos de compilación, la arquitectura, las especificaciones del protocolo y la validación. Las instrucciones específicas del cliente de escritorio están en la [guía de Qt](client/README.es.md).

</details>

## Créditos y licencia

- **Piezas BERRY:** basadas en [Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit) de [BerryArray](https://berryarray.itch.io).
- **Piezas SPICY:** basadas en [Chess Pieces](https://spicygame.itch.io/chess-pieces) de [Spicy Game](https://spicygame.itch.io).
- **Piezas PIXEL:** basadas en [Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/) de [Ben Rosen](https://benrosen.github.io).
- **Fuente Ikkle:** [Ikkle 4](https://www.dafont.com/es/ikkle-4.font) de Brixdee, base del texto compacto de Spectrum.
- El código y el arte de terceros conservan sus licencias y avisos originales.

Shatranj es software libre publicado bajo la [GNU General Public License v3.0](LICENSE) o posterior. Los términos de terceros figuran en el [archivo de avisos](THIRD_PARTY_NOTICES.md).

## Autor

**M. Ignacio Monge Garcia — 2026**

Las incidencias y contribuciones son bienvenidas en el [repositorio oficial](https://github.com/IgnacioMonge/shatranj).

<p align="center"><sub>Conectando el ZX Spectrum al ajedrez en línea desde 2026.</sub></p>
