# Cliente de escritorio Shatranj

[English](README.md) · [Documentación del proyecto](../docs/README.es.md)

Cliente de escritorio Qt para Shatranj 1.6. Windows, macOS y Linux utilizan la
misma implementación y admiten ambos transportes:

- **Direct TCP**: el anfitrión escucha a un invitado; el invitado conecta con
  su dirección y puerto.
- **MQTT**: ambos jugadores entran en una sala mediante un broker; el broker
  transporta los mensajes de sesión y presencia.

Los payloads independientes del transporte y las reglas de topics están
definidos en el [`contrato wire`](../docs/wire-contract.md). Esta guía explica
el uso y la compilación del adaptador Qt; no duplica esa gramática normativa.

## Uso del cliente Qt

Pulsa **?** o **F1** para abrir el manual completo sin conexión. Arriba puedes
elegir español, inglés, francés, alemán, chino simplificado o japonés.
Al cambiar de idioma conservas el apartado seleccionado en el índice.
[Leer el manual en español](../assets/pc-client/manual/manual.es.md).

Pulsa **F11** para ampliar el tablero. La lista de jugadas y el chat quedan
a su lado. El botón **3D**, arriba a la derecha, cambia la perspectiva.
Activa la estrella para girar la cámara arrastrando o acercarte con la
rueda. La casita recupera la vista inicial. F11 o Esc sale de pantalla completa.

Para repasar una partida, desconéctate y elige **Review**. Abre un PGN o un
STJ del Spectrum con historial completo y usa las flechas o Inicio/Fin.
STJ2 también puede mostrar notas privadas escritas en el Spectrum. Qt guarda
la posición actual y los datos de partida. [Notas de la versión 1.6](../docs/releases/1.6.es.md).

El conmutador **Game stats** (el icono de barras entre Load game y **Log**)
muestra las estadísticas sobre el tablero, durante la partida y tras mate,
ahogado, abandono o tablas, y las oculta al pulsarlo de nuevo; jugadas y chat
siguen visibles y la página se actualiza tras cada jugada. El anfitrión puede solicitar **Restart Game**, con aceptación del
invitado; rechazarlo termina la sesión para ambos. Las estadísticas cuentan turnos completados y capturas; cargar o
restaurar inicia una muestra parcial.

1. Selecciona `Direct` o `MQTT` e introduce el endpoint o los datos de sala.
   Opcionalmente pon tu nombre en **Preferencias → Jugador** (hasta diez de `A-Z 0-9 - _`); se recuerda
   y el rival lo ve en la cabecera de la lista de jugadas.
2. Elige `Host` o `Guest`; el anfitrión elige color e inicia la partida.
3. Pulsa una casilla de origen y otra de destino cuando sea tu turno.
4. Usa el cuadro de chat; Enter envía la línea actual.
5. Usa estos comandos para acciones de control:

   ```text
   /draw       ofrecer tablas
   /resign     abandonar la partida actual
   /takeback   solicitar deshacer el último ply aplicado
   /save [name] guardar localmente la posición actual
   /load [name] cargar una posición y solicitar restore al rival
   ```

   Cualquiera de los dos peers enlazados puede iniciar el intercambio explícito
   de restore; el rival debe aceptarlo antes de enviar o aplicar el snapshot, y
   el color del anfitrión guardado debe coincidir con los asientos actuales. El
   estado retenido de MQTT no sustituye al protocolo de restore. Cuando un
   peón llega a la última fila, el tablero muestra las cuatro piezas junto
   a la casilla de destino. Pulsa una pieza para enviar la jugada o elígela
   con Q/R/B/N o las flechas y confirma con Enter. Esc o el botón de cierre
   cancela la promoción.

El cliente recuerda los ajustes de conexión y direcciones Direct recientes,
muestra relojes de turno/partida/movimiento y ofrece un registro RX/TX. Cuando
el rival Direct o MQTT está listo, el contexto inferior termina en
`VS ZX|NXT|MAC|LNX|PC|SPCX`; un cliente antiguo aparece como `VS ?`. Para probarlo
contra un anfitrión Spectrum, consulta
[Prueba Direct TCP con hardware](#probar-direct-tcp-con-hardware).

## Arquitectura

Los targets reutilizables `shatranj-common-core` y `shatranj-desktop-core`
poseen protocolo/sesión, tramas TCP/MQTT y temporización sin enlazar reglas
ni códecs de guardado de ajedrez. `shatranj-desktop-widgets` ofrece entrada de
comandos, tema y decoración nativa de ventana independientes del juego.

`shatranj-common` y `shatranj-desktop-game` poseen ajedrez, guardado, revisión
PGN, preferencias y helpers de Stockfish. `shatranj-client-ui` los compone en
la ventana, tablero y diálogos de Shatranj, compilados una sola vez para la
aplicación y sus pruebas de integración. El ejecutable contiene el punto de
entrada y el empaquetado. Todas las plataformas usan los mismos fuentes y
límites de compilación.

Cada juego utiliza los callbacks de sesión existentes. El
[contrato Qt Core/Game](../docs/qt-game-ports.md) describe esos puertos, los
límites wire conservados y una prueba de juego contador que enlaza solo el
núcleo.

## Compilar y probar

Usa los puntos de entrada del `Makefile` desde la raíz del proyecto:

```sh
make client-test   # configurar, compilar y ejecutar las pruebas Qt
make client        # empaquetado de release de la plataforma actual
make tap           # ZX Classic: SHATRANJ.tap, .OVL y .DAT
make nex           # Spectrum Next (2 MB): SHATRANJ.nex autocontenido
make full-check    # guards de host, Spectrum, ABI y tamaño
```

`make client-test` es el flujo soportado en Windows, macOS y Linux. En Windows,
`client\build-pc.cmd` es un wrapper equivalente para shells interactivos; los
presets CMake de MSVC mantienen el árbol bajo el directorio `build` de la raíz
y proporcionan las DLL de Qt a CTest. No uses un fallback qmake ni builds
CMake raw/ad-hoc.

En Windows, `make client` mantiene su árbol MSVC incremental en
`build\pc-dist`, separado del árbol `build\pc-build` que usa
`make client-test`. Usa `client\build-msvc.ps1 -CleanBuild` solo cuando sea
realmente necesaria una configuración CMake limpia.

Ambos puntos de entrada de Windows lanzan CMake, MSBuild, el compilador y CTest
con sus manejadores estándar heredados normales. No pongas estas herramientas
detrás de pipes de salida gestionados, bucles de heartbeat ni timeouts de un
wrapper: su progreso nativo debe llegar directamente al terminal o agente que
las invoca. El launcher compartido también desactiva el seguimiento de accesos
de MSBuild porque su tracker inyectado puede dejar suspendidos los procesos del
compilador y linker bajo hosts de agentes que gestionan procesos.

`make client` produce el ejecutable Windows, despliega un bundle macOS o
compila el ejecutable Linux soportado y probado contra el Qt del sistema. El
workflow de GitHub Actions **Build Linux AppImage** empaqueta e inspecciona un
AppImage x86_64 autocontenido y lo sube como artefacto del workflow. Adjuntarlo
a una release publicada es un paso manual separado. En macOS también instala
el bundle actual en
`/Applications/Shatranj.app`; define
`CLIENT_MAC_APPLICATIONS_DIR` para usar otro directorio Applications.

Los targets Spectrum aceptan estas variables cuando se necesita un build
configurado:

```sh
PORT=5000 MQTT_HOST=broker.example MQTT_PORT=1883 MQTT_CODE=1234 make tap
```

## Probar Direct TCP con hardware

1. Compila el target Classic o Next correspondiente (`make tap` o `make nex`).
2. En un host Classic copia juntos `SHATRANJ.tap`, `SHATRANJ.OVL` y
   `SHATRANJ.DAT`; en Next (2 MB) copia el `SHATRANJ.nex` autocontenido.
3. Inicia el host y anota su dirección LAN y puerto configurado (el Classic
   usa `5000` por defecto).
4. En Qt selecciona `Direct` y `Guest`, introduce dirección/puerto y conecta.
5. Espera a que el host inicie la partida y juega cuando el estado indique tu
   turno; el chat está disponible en la misma ventana.

En Spectrum, la línea de entrada acepta `/draw`, `/resign` y `/takeback`; FILE
ofrece guardar y cargar. Las expectativas de protocolo están en el
[`contrato wire`](../docs/wire-contract.md).
