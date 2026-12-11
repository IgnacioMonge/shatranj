<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>在 ZX Spectrum 系列与现代电脑上联网下国际象棋。</strong><br>
  Direct TCP 或 MQTT · ZX Spectrum Classic、Next 和 Spectranext · Windows、macOS 和 Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/%E7%89%88%E6%9C%AC-1.5-blue" alt="版本 1.5">
  <img src="https://img.shields.io/badge/%E5%8D%8F%E8%AE%AE-Direct%20TCP%20%7C%20MQTT-2ea44f" alt="协议：Direct TCP 和 MQTT">
  <img src="https://img.shields.io/badge/%E6%A1%8C%E9%9D%A2-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="桌面系统：Windows、macOS 和 Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum：Classic、Next 和 Spectranext">
  <img src="https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-GPL--2.0-555" alt="许可证：GPL 2.0">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a><br>
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest">下载</a> ·
  <a href="docs/README.md">开发者文档</a> ·
  <a href="client/README.md">Qt 客户端指南</a>
</p>

---

无论你使用的是原版 48K Spectrum、Spectrum Next、装有 Spectranext 卡带的 Spectrum，还是 Windows、macOS 或 Linux 上的 Qt 客户端，都可以用 Shatranj 联网对弈。
所有客户端遵循相同的棋规和通信协议，不同平台的玩家也能对局。

可以用两台 Spectrum 对局，也可以用 Spectrum 对电脑或电脑对电脑。加入方能够访问主机时可直接连接；不方便直连时可使用 MQTT 房间。无需注册账号，也不需要中央对局服务器。

## 为什么选择 Shatranj

|  |  |
| --- | --- |
| **对局组合** | Spectrum ↔ Spectrum、Spectrum ↔ 电脑或电脑 ↔ 电脑 |
| **连接方式** | Direct TCP、使用同一服务器和房间的 MQTT，或 Spectranext 上的 MATCH |
| **平台** | ZX Spectrum Classic、Spectrum Next、Spectranext、Windows、macOS 和 Linux |
| **对局功能** | 合法走法提示、时钟、着法记录、聊天、提和、认输、悔棋、存档和对局统计 |
| **复盘** | 离线回放 PGN 或完整的 Spectrum 棋谱；打开 Qt 存档可查看保存的局面。 |
| **Stockfish** | 在桌面客户端，可以让 Stockfish 代你与任何对手下棋 |
| **中断恢复** | Spectrum 客户端可恢复因死机、复位或断电而中断的对局 |
| **一致的对局体验** | 所有客户端均采用相同的棋规、协议和会话流程 |
| **原生复古版本** | Classic 和 Spectranext 使用 TAP + OVL + DAT；Next 使用一个独立的 NEX 文件 |

## 1.5 版新功能 — Move by Move

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/screenshots/shatranj-1.5-hero.png">
    <img src="docs/screenshots/shatranj-1.5-hero.webp" alt="莫菲的“歌剧院对局”在 ZX Spectrum Classic、Spectrum Next 和桌面客户端上以 3D 联网对弈" width="880">
  </picture>
</p>

- **每块屏幕都有 3D。** Classic和 Spectranext 可绘制 CLASSIC、ISOMET 和 SCULPT 棋子。Next 为 CALIF、MPCHESS 和 TOTOY 提供各自的 3D 模型。桌面版可旋转和缩放镜头。在 Setup 中或对局时切换 VIEW。
- **离线复盘。** 在 Spectrum 或桌面版上逐步查看 PGN 或 Spectrum 存档对局。在 Spectrum 上，**GOTO** 跳到指定着法，**AUTO** 自动回放，**F** 标记收藏。
- **私人笔记。** 在 Spectrum 上，**OFFER → NOTE** 可为当前局面添加笔记。笔记随对局保存，在 Spectrum 或桌面版上复盘时会再次显示。
- **Spectrum 上可升变为任意棋子。** 先在格子上预览后、车、象或马，再确认。
- **音效与实时统计。** AY 提示音（或 48K 扬声器）会提示对手走棋、将军、提议和聊天。在 Classic 和 Next 上，**STATS** 可在对局中保持打开。
- **更容易找到对手。** MQTT 服务器不可用时，主机会从两个备用服务器中选择一个，并分享新的房间代码。Spectranext 的 MATCH 对局可用四位字符代码设为私密。
- **六种语言。** 桌面版手册（**F1**）和本指南提供英文、西班牙文、法文、德文、中文和日文版本。

<p align="center">
  <a href="docs/releases/1.5.zh-CN.md"><strong>1.5 版发行说明</strong></a> ·
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><strong>下载 Shatranj 1.5</strong></a>
</p>

## 目录

- [1.5 版新功能 — Move by Move](#15-版新功能--move-by-move)
- [平台和协议](#平台和协议)
- [下载](#下载)
- [安装](#安装)
- [快速开始](#快速开始)
- [截图库](#截图库)
- [棋子样式与棋盘主题](#棋子样式与棋盘主题)
- [使用 Shatranj](#使用-shatranj)
- [从源码编译](#从源码编译)
- [开发](#开发)
- [致谢与许可证](#致谢与许可证)

## 平台和协议

| 客户端 | 平台 | 网络模式 | 发行形式 |
| --- | --- | --- | --- |
| Qt 桌面版 | Windows、macOS、Linux | Direct TCP、MQTT | 对应系统的软件包或可执行文件 |
| ZX Spectrum Classic | 48K 或 128K ZX Spectrum | Direct TCP、MQTT | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| Spectrum Next | ZX Spectrum Next | Direct TCP、MQTT | `SHATRANJ.nex` |
| Spectranext | 配有 Spectranext 卡带的 ZX Spectrum | Direct TCP、MQTT、MATCH（固件 1.2 及以上） | 从网上直接启动或通过向导安装 |

Direct TCP 使用点对点连接：加入方必须能访问主机的地址和端口。MQTT 不要求设备接受直接入站连接，双方只需连接到同一 MQTT 服务器并进入同一房间。

### Spectrum 硬件要求

Classic 和 Next 联网时需要通过兼容的 UART 接口连接运行 ESP-AT 固件的 ESP。
Classic 还需要 divMMC/esxDOS 来载入 OVL 和 DAT 文件。
使用兼容 ZX-Uno 的 UART 时，ESP 的发送端必须启用 CTS 流量控制，可用[NetManZX](https://github.com/IgnacioMonge/NetManZX)完成设置。
Next 版本只需复制一个独立的 NEX 文件。
Spectranext 版本使用卡带自带的网络接口，需要 1.0 或更高版本的固件（MATCH 需要 1.2 或以上），可通过网址直接运行或启动安装向导。

## 下载

在[最新发行页面](https://github.com/IgnacioMonge/shatranj/releases/latest)下载可直接运行的版本。桌面用户请选择适用于自己系统的软件包，Classic 用户下载三文件套装，Next 用户下载独立的 NEX 文件。Spectranext 通过网址启动，详见[Spectranext 卡带](#spectranext-卡带)。

## 安装

### 桌面版

下载 Windows、macOS 或 Linux 的软件包，按需解压，然后启动 Shatranj。两台电脑之间对局无需 Spectrum 硬件。

### ZX Spectrum Classic

将 `SHATRANJ.tap`、`SHATRANJ.OVL` 和 `SHATRANJ.DAT` 复制到 divMMC 卡的同一目录，保留文件名，载入 `SHATRANJ.tap`。

### Spectrum Next

将 `SHATRANJ.nex` 复制到 Next 的 SD 卡，并从 NextZXOS 的文件浏览器启动。

### Spectranext 卡带

1. 将卡带更新到 **Spectranext 固件 1.0 或更高版本**。
   固件过旧时程序会停在 `FIRMWARE OUTDATED: SEE README`。
   请按照[Spectranext 官方说明](https://docs.spectranext.net/tutorials/setting-up-mounts)配置卡带和 Wi-Fi。
2. 在 Spectranext 菜单中选择 **Load Resource URL**，输入以下地址之一：
   - <code>https://ignaciomonge.github.io/shatranj/</code> 可直接运行，无需安装。
     每次启动都会从网上下载 Shatranj，因此总是运行最新版本。
   - <code>https://ignaciomonge.github.io/shatranj/install/</code> 可运行向导，将 Shatranj 安装到卡带的本地存储并启动。
     以后可直接从本地 XFS 启动 `SHATRANJ.ZX`。
     需要更新时再次载入该网址。
3. 无论使用哪种方式，设置和存档都保存在卡带上。两种启动方式共享这些数据，更新后也会保留。
4. 使用 **MATCH** 需要 **1.2 或更高版本**的固件。
   在较旧但仍受支持的固件上，LINK 提供 DIRECT 和 MQTT，选中该项时会显示 `MATCH NEEDS FIRMWARE 1.2+`。
   以前保存的 MATCH 配置会以 DIRECT 模式打开。

GitHub Releases 中的 ZIP 压缩包不能作为 Spectranext 资源挂载。请在卡带上输入上述 HTTPS 地址之一。

## 快速开始

1. 在双方的设备上启动 Shatranj。
2. 一方选择 **Host**，另一方选择 **Guest**。
3. 双方都选择 **Direct** 或都选择 **MQTT**。
4. 使用 Direct 时，加入方输入主机的地址和端口。使用 MQTT 时，双方输入同一服务器、端口和房间。
5. 主机选择所执颜色并开始对局。加入方等待连接建立，待手番指示轮到自己时走棋。
6. 在对局中使用聊天面板或 Spectrum 的文本输入栏与对手交流。

### MATCH (Spectranext)

双方都需要装有 1.2 或更高版本固件（推荐 1.4）的 Spectranext 卡带，并使用不同的公网 IP。
在 Setup 中选择 **LINK MATCH**。
主机选择 **CREATE**、名字和颜色并启动，此时房间中会显示 `NAME (W)` 或 `NAME (B)`。
对手选择 **JOIN** 并启动，用上下键选中主机，按 ENTER 或 SPACE 确认。
BREAK 取消。

进行私人对局时，主机在 Setup 中开启 **CODE ON**，把显示的四字符代码发给对手。
该代码也会保留在状态栏。
加入方在启动前将代码输入 **CODE** 栏。
按 START 后，列表中会显示带 `*` 标记的主机。
代码错误时列表保持打开，并显示 `WRONG CODE`。

MATCH 通过固件服务为卡带配对，随后使用 Shatranj 的 DIRECT 对局协议。要与 Classic、Next 或 Qt 对局，请在两端都选择 DIRECT 或都选择 MQTT。

### Direct TCP

主机监听设置的 TCP 端口。请把地址和端口告诉对手，并检查防火墙和路由是否允许连接。Direct 无需 MQTT 服务器。

### MQTT

双方连接到同一服务器和房间。
如果不方便点对点直连而双方都能访问服务器，可以使用 MQTT。
房间码的第二个字母决定服务器：`C` 为 HiveMQ（默认），`D` 为 Mosquitto，`E` 为 EMQX。
如果服务器不可用，主机可改选另一台并把新房间码发给对手。

## 截图库

### ZX Spectrum 上的 3D

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-classic-3d.png" alt="ZX Spectrum Classic 上的 CLASSIC、ISOMET 和 SCULPT 3D 棋子，各用一种棋盘配色" width="880"><br>
  <sub>Classic 与 Spectranext：在五种棋盘配色中的三种上分别显示 CLASSIC、ISOMET 和 SCULPT。</sub>
</p>

### Spectrum Next 上的 3D

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-next-3d.png" alt="Spectrum Next 上的 CALIF、MPCHESS 和 TOTOY 3D 棋子，红色菱形标出 c4 象的合法着法" width="880"><br>
  <sub>CALIF 配 Blue 3，MPCHESS 配 Green，TOTOY 配 Wood。红色菱形标出所选棋子的合法着法。</sub>
</p>

### 桌面版的 3D

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-desktop-3d.png" alt="桌面客户端的 3D 棋盘，使用 Merida、California、Gioco 和 Kiwen-suwi 棋子" width="880"><br>
  <sub>Merida、California、Gioco 和 Kiwen-suwi。开启镜头即可旋转和缩放。</sub>
</p>

### 复盘与批注

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-review.png" alt="Spectrum 的 Setup 中 GAME 设为 REVIEW，以及以 3D 复盘的歌剧院对局和棋盘旁的 PGN 注释" width="592"><br>
  <sub>在 Setup 中选择 GAME: REVIEW，然后以 3D 复盘歌剧院对局，PGN 注释显示在 INFO 中。</sub>
</p>

## 棋子样式与棋盘主题

在 Spectrum 上，可在 Setup 或对局中的 **THEME** 里选择。在桌面版上，打开 **Preferences → Board**。

### ZX Spectrum Classic 与 Spectranext

Classic 和 Spectranext 提供三套 16×16 棋子（**BERRY**、**SPICY**、**PIXEL**）和五种配色（**Classic**、**Blue**、**Green**、**Cyan**、**Magenta**）。

将 **VIEW** 设为 **3D** 后，在 Setup 或对局菜单的 **SET** 中可选 **CLASSIC**（Shatranj 2）、**ISOMET**（方形底座的等距造型）或 **SCULPT**（雕塑造型）。

<table>
  <tr>
    <th>棋子样式</th>
    <th>棋盘主题</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="BERRY、SPICY 和 PIXEL 棋子样式" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Classic、Blue、Green、Cyan 和 Magenta 棋盘主题" width="620"></td>
  </tr>
</table>

### ZX Spectrum Next

Next 客户端使用 16×16 硬件精灵，提供三套源自 Lichess 的棋子（**California**、**MPChess**、**TotoY**）和五种 RGB333 棋盘主题（**Black & White**、**Blue 3**、**Green**、**Brown**、**Wood**）。将 **VIEW** 设为 **3D** 后，每套棋子都有自己的 3D 造型，棋盘为 640×256。

<table>
  <tr>
    <th>Next 棋子样式</th>
    <th>Next 棋盘主题</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Spectrum Next 上的 California、MPChess 和 TotoY 棋子" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Spectrum Next 上的 Black & White、Blue 3、Green、Brown 和 Wood 主题" width="620"></td>
  </tr>
</table>

### 桌面版

Qt 客户端提供六套棋子（**california**、**gioco**、**kiwen-suwi**、**merida**、**mpchess**、**totoy**）和五种棋盘纹理。每套棋子也都有用于 **View: 3D board** 的 3D 造型。

## 使用 Shatranj

由主机开始对局。双方都可以提和、请求悔棋或提议从兼容的存档恢复对局。只有轮到的一方才能走棋。

一盘结束后不会自动再赛，只有主机可以提议再下一盘。
Spectrum 显示结果后，再按一下键，主机会看到 `S:STATS  RESTART? Y/N`，加入方会看到 `S:STATS  WAITING OPPONENT`。
按 S 打开统计，按任意键返回。
主机按 Y 可提议重新开局。
拒绝新对局或按 BREAK 会结束双方的会话。
在 Qt 中，双方都可打开 **Game stats**，主机可选择 **Restart Game**。
统计包括已完成各步的用时和吃子情况；载入后只统计从该局面开始的部分。

### 复盘

复盘无需联网，也不会更改原文件。
在 Spectrum 的 Setup 中将 GAME 设为 **REVIEW**，然后选择 **LOAD**。
列表包含存档和复制到 `/SYS/CONFIG` 的所有 `.PGN` 文件（Spectranext 使用 `/CFG`）。
在 Classic 或 Next 的 FAT 格式 SD 卡上可以保留 PGN 长文件名。
列表会显示短文件名，例如 `TORNEO~2`，扩展名不区分大小写。
TYPE 栏区分 PGN 和 STJ。
按 **F** 可以收藏或取消收藏，收藏的条目前有星号。
**SAVE** 保存复盘设置供下次启动使用。
用 O/P 或方向键逐步浏览，Q/A 跳到开局或终局。
**PLAY → GOTO** 跳到指定回合；**AUTO** 在打开棋谱时自动播放；**EVERY** 设置间隔（1–99 秒）。
**NOTES** 显示 PGN 注释或 STJ2 私人笔记，**INFO** 显示对局资料。
通过 **THEME** 可以翻转棋盘、切换 2D/3D 和更换记谱方式。

在桌面版先断开连接，再点 **Review**。从标准初始局面开始的单局 PGN 和完整的 Spectrum 棋谱都可以逐步回放。打开 Qt 存档则会看到存盘时的局面。

### 桌面版操作

| 操作 | 方法 |
| --- | --- |
| 设置会话 | 选择 Direct 或 MQTT、Host 或 Guest，然后输入地址和端口，或服务器和房间 |
| 移动棋子 | 先点起始格，再点目标格 |
| 发送文字或走法 | 在聊天输入栏输入内容，按 Enter |
| 保存或恢复 | 使用按钮，或输入 `/save [名称]` 和 `/load [名称]` |
| 查看通信记录 | 打开 **Log**，查看可读的接收和发送消息（RX/TX） |
| 更改外观或名字 | 打开 **Preferences**（齿轮按钮，或按 Ctrl+, / Cmd+,），设置棋盘、棋子、提示、名字和 Stockfish |
| 让 Stockfish 代弈 | 在 **Preferences > Engine** 安装引擎，可设置每步走棋前的等待时间。点击齿轮旁的 **♞**；引擎代弈时按钮呈紫色。 |
| 查看统计 | 对局中或结束后点击 **Game stats**（柱状图按钮） |
| 立体视图与全屏 | 点击右上角的 **3D**。启用星形按钮后，可用鼠标旋转和缩放。按 **F11** 放大棋盘，按 **Esc** 返回。 |
| 阅读手册 | 按 **?** 或 **F1** 后选择语言。[阅读桌面版手册](assets/pc-client/manual/manual.zh-CN.md)。 |

客户端会记住设置和最近使用的有效 Direct 地址。它还显示整盘棋、当前手番和走棋的计时。

### Spectrum 操作

| 场景 | 操作 |
| --- | --- |
| Setup：移动焦点 | 上下键或 `Q`/`A` 遍历选项；左右键或 `O`/`P` 在同一行的两项间切换（GAME/LINK、IP/PORT、NOTAT/COLOR、VIEW/SOUND、SET/HINT） |
| Setup：更改选项 | 空格或 Enter 在当前位置切换到下一个值并确认。在尚未确认的一行，会接受当前值并移至下一项。 |
| Setup：编辑文本 | 在 CODE、IP、ROOM、TIME 或 NAME 上按空格或 Enter。若 NAME 为空，或 JOIN 下的 ROOM、IP、CODE 为空，可直接输入。按 Caps Shift 加 `5` 至 `8` 中的键或按 BREAK 可退出而不输入。 |
| 棋盘：移动光标 | 方向键（`5`/`6`/`7`/`8`）或 `Q`/`A`/`O`/`P` |
| 棋盘：选择起点或终点 | 空格 |
| 打开输入栏或提交输入 | Enter |
| 打开对局菜单 | **EDIT**（经典键盘上为 `Caps Shift` + `1`） |
| FILE 菜单 | 用 `Q`/`A` 选择存档位。Enter/空格载入已占用的存档位，或保存到空存档位。`S` 保存到所选存档位；覆盖时按 `Y` 确认，`N` 或 BREAK 取消。`E` 删除。 |
| 对局中查看统计（Classic/Next） | 选择 **STATS**，按任意键返回棋盘 |
| 对局结束后 | `S` 打开统计，主机回答 `RESTART? Y/N` |
| 关于画面 | `C` 显示新功能（Classic 和 Spectranext） |

对局菜单有 **FILE · NTWRK · OFFER · THEME · STATS · INFO** 六个选项卡。
用左右键选择选项卡、上下键选择操作、Enter/空格确认。
**OFFER → NOTE** 为当前局面添加私人笔记。
**THEME** 可设置棋盘、棋子（ASSET）、提示、翻转、视图及声音。
**INFO** 可打开帮助或 ABOUT 画面。
对手走棋时 STATS 会保持打开，着法确认后会刷新数据，边框和标题不会重绘。
查看统计时计时和网络连接照常运行。

### 文本命令

| 输入 | 作用 | 适用客户端 |
| --- | --- | --- |
| `e2e4` | 发送坐标记谱的走法 | Qt 和 Spectrum |
| `/draw` | 提和 | Qt 和 Spectrum |
| `/resign` | 认输 | Qt 和 Spectrum |
| `/takeback` | 请求撤回上一步 | Qt 和 Spectrum |
| `/comment 文字` | 按 Y 确认后保存当前局面的私人笔记 | Spectrum |
| `/save [名称]` | 将局面保存到本机 | Qt；Spectrum 使用 FILE |
| `/load [名称]` | 请求从存档恢复局面 | Qt；Spectrum 使用 FILE |

其他文本会作为聊天消息发送。
当兵走到底线时，Qt 和所有 Spectrum 版本都会在目标格显示一枚后和闪烁的光标。
用方向键（在 Spectrum 上也可用常用的导航按键）切换 Q/R/B/N，按 **ENTER** 确认，按 **Esc**（Qt）或 **BREAK**（Spectrum）取消。
通知行显示方向键和 ENTER 的提示，输入行保持空白。
手动输入走法时也可指定升变棋子，例如 `e7e8n`。
Spectrum 的 OFFER 菜单组发出相同的 `/takeback`、`/draw` 和 `/resign` 命令。
由 Stockfish 代弈时，这三项由引擎决定，Qt 会拒绝玩家输入的这些命令。

## 从源码编译

克隆、拉取或切换分支后，请初始化固定版本的 UartZX 依赖：

```sh
git submodule update --init --recursive
```

新检出时使用 `git clone --recurse-submodules`。GitHub 源码压缩包不包含子模块内容。
`make uartzx-updates` 会列出 UartZX 的上游新提交，但不改变固定的版本。

支持的构建入口是仓库中的 Makefile：

```sh
make tap              # 生成 Spectrum Classic 的 TAP + OVL + DAT
make nex              # 生成 Spectrum Next 的独立 NEX
make client-test      # 编译并测试 Qt 客户端
make test             # 在主机上运行共享代码和 Spectrum 测试
```

`make tap` 会把 Classic 文件写到 `release/`。
请将 TAP、OVL 和 DAT 放在一起。
`make nex` 会把独立的 Next 镜像写到 `release/Next/SHATRANJ.nex`。

## 开发

有关构建要求、架构、协议规范和验证步骤，请查阅[开发者文档](docs/README.md)。桌面客户端专用说明见[Qt 指南](client/README.md)。

## 致谢与许可证

- **BERRY 棋子**：基于[Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit)，作者为[BerryArray](https://berryarray.itch.io)。
- **SPICY 棋子**：基于[Chess Pieces](https://spicygame.itch.io/chess-pieces)，作者为[Spicy Game](https://spicygame.itch.io)。
- **PIXEL 棋子**：基于[Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/)，作者为[Ben Rosen](https://benrosen.github.io)。
- **Ikkle 字体**：Spectrum 上的紧凑文字基于 Brixdee 的[Ikkle 4](https://www.dafont.com/es/ikkle-4.font)。
- 第三方代码和美术资源保留原有的许可证和声明。

Shatranj 是按[GNU General Public License v2.0](LICENSE)发布的自由软件。
第三方条款列于[声明文件](THIRD_PARTY_NOTICES.md)。

## 作者

**M. Ignacio Monge Garcia — 2026**

欢迎前往[官方仓库](https://github.com/IgnacioMonge/shatranj)报告问题或提交贡献。

<p align="center"><sub>自 2026 年起，让 ZX Spectrum 玩家在线对弈。</sub></p>
