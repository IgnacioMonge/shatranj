# Compilar Shatranj

[English](README.md) · [Guía de usuario](../README.es.md) · [Guía del cliente Qt](../client/README.es.md)

El repositorio incluye el código compartido del juego, los cuatro clientes,
recursos, herramientas de empaquetado y pruebas. Los paquetes listos para usar
están en la [última release](https://github.com/IgnacioMonge/shatranj/releases/latest).

[Compilación y pruebas](#compilación-y-pruebas) · [Mapa del código](#mapa-del-código) · [Referencia](#referencia)

En el repositorio de desarrollo, `docs/INDEX.md` reúne los contratos internos,
las pruebas realizadas y el trabajo pendiente.

## Requisitos

- GNU Make, una shell POSIX y un compilador C99 para las pruebas de host.
- Un compilador C++17 del equipo (`CXX`) para el compresor TramaZX incluido (`make nex`).
- Python 3.10 o posterior con Pillow para generar recursos y probar herramientas.
- z88dk `v24860-762578732` para Spectrum. CI fija esa versión de la herramienta.
- Qt 6.10 o posterior, CMake y un compilador C++ compatible para escritorio. Consulta las
  [instrucciones por plataforma](../client/README.es.md).
- El SDK del driver SpectraNext para el cartucho, indicado mediante `SPXN_DIR`.

## Compilación y pruebas

Antes de compilar para Spectrum, inicializa UartZX y cx-engine en las revisiones
fijadas. Durante el desarrollo, ejecuta `make cx-engine-update` al iniciar cada
sesión para traer el último motor publicado en `main`.
Las pruebas completas también requieren `chess==1.11.2` y `z80==1.2.0`.
Ejecuta los comandos que necesites desde la raíz del repositorio.

```sh
git submodule update --init --recursive
make preflight     # Comprobar el compilador y los paquetes Python
make test          # Pruebas de host y vectores Z80
make client-test   # Compilar y probar el cliente Qt
make tap           # Classic: release/SHATRANJ.tap autocontenido (programa + DAT + OVL + 6 redes CX1.2)
make nex           # Next (2 MB): release/Next/SHATRANJ.nex autocontenido (CX+2.0)
make client        # Empaquetar el cliente de escritorio
make full-check    # Host, límites de módulos, ABI y memoria
```

`full-check` ya incluye Classic y Next. `make release-check` ejecuta las mismas
comprobaciones con el presupuesto fijado de `MAX_ALLOCS_PER_NODE=50000` de
release y baselines. `make tap` genera un único `release/SHATRANJ.tap`
autocontenido (`327 701` B, sin ficheros `.OVL`, `.DAT` ni `.NET` aparte en la
SD; arranca desde cualquier carpeta o nombre 8.3 bajo esxDOS).
`make release-spectrum` compila Classic y Next con el endpoint de actualización
incrustado y prepara `build/update-feed`; `make update-feed` prepara el feed a
partir de los binarios ya compilados.

Instalador y paquetes HTTP(S) de Spectranext:

```sh
make spectranext-port-build spectranext-direct SPXN_DIR=/path/to/SpectraNext/driver
make spectranext-pages SPXN_DIR=/path/to/SpectraNext/driver
```

La [guía de arranque HTTP(S)](spectranext-direct.md) explica la distribución de
recursos y los requisitos de firmware. Puedes pasar `PORT`, `MQTT_HOST`,
`MQTT_PORT`, `MQTT_CODE`, `UPDATE_HOST`, `UPDATE_PORT` y `UPDATE_PATH` a Make
para generar paquetes Spectrum preconfigurados.

## Mapa del código

| Área | Código | Pruebas y ejemplos |
| --- | --- | --- |
| Reglas y partidas | [Ajedrez](../src/common/chess/) · [Archivos](../src/common/savegame/) | [Comunes](../tests/common/) · [Reglas](../tests/rules/) · [Pareja STJ](../tests/fixtures/stj/) · [Partidas](../examples/games/) |
| Red | [Protocolo](../src/common/protocol/) · [Sesión](../src/common/session/) | [Mensajes](../tests/net/) · [Casos compartidos](../tests/session/) |
| Spectrum | [Ejecución](../src/spectrum/) · [Ensamblador](../asm/) · [CX1.2 / CX+2.0](../asm/vendor/cx-engine/) | [Host](../tests/spectrum/) · [Partidas enlazadas](../tests/tools/test_computer_play.py) |
| Qt | [Aplicación](../src/pc/client/) · [Compilación](../client/) | [Escritorio](../tests/pc/) |
| Recursos y distribución | [Gráficos](../assets/) · [Actualizaciones](../src/common/update/) · [Herramientas](../tools/) · [Paquetes](../packaging/) | [Herramientas y vectores](../tests/tools/) |

## Referencia

- [Protocolo de red](wire-contract.md): mensajes Direct TCP y MQTT, y compatibilidad.
- [Actualizaciones automáticas](update-contract.md): protocolo de actualización para Classic (TAP único), Next NEX y escritorio Qt, verificación SHA-256 y sustitución segura con reversión (en inglés).
- [Comprobaciones ABI](abi-guard.md): contratos de overlays Classic y Next.
- [Comprobaciones de tamaño](size-report.md): límites de memoria y referencias.
- [Despliegue de Spectranext](spectranext-direct.md) y [puertos de juego de Qt](qt-game-ports.md).
- [Motor CX1.2 / CX+2.0](engine.md): niveles, THINK, resultados de pruebas y mapa de memoria (en inglés).
- [1.6.2 Thinking Ahead](releases/1.6.2.es.md): notas de la release (actualizaciones automáticas, TAP único de Classic, CX1.2 / CX+2.0).
- [1.6.1 Thinking Ahead](releases/1.6.1.es.md): notas de mantenimiento.
- [1.6 Thinking Ahead](releases/1.6.es.md): notas de la release.
- [1.5 Move by Move](releases/1.5.es.md): notas de la release.
- [1.4 Open Match](releases/1.4.md): notas de la release.
- [Changelog](../CHANGELOG.md): cambios publicados y pendientes.
