<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>在 ZX Spectrum 系列与现代电脑上联网及离线对弈国际象棋。</strong><br>
  Direct TCP、MQTT 或 MATCH · 内置引擎（CX1.0 / CX+1.0） · ZX Spectrum Classic、Next（2 MB）和 Spectranext · Windows、macOS 和 Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/%E7%89%88%E6%9C%AC-1.6-blue" alt="版本 1.6">
  <img src="https://img.shields.io/badge/%E5%8D%8F%E8%AE%AE-Direct%20TCP%20%7C%20MQTT%20%7C%20MATCH-2ea44f" alt="协议：Direct TCP、MQTT 和 MATCH">
  <img src="https://img.shields.io/badge/%E6%A1%8C%E9%9D%A2-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="桌面系统：Windows、macOS 和 Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum：Classic、Next 和 Spectranext">
  <img src="https://img.shields.io/badge/%E8%AE%B8%E5%8F%AF%E8%AF%81-GPL--3.0--or--later-555" alt="许可证：GPL 3.0 或更高版本">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><img src="https://img.shields.io/badge/%E4%B8%8B%E8%BD%BD-Shatranj%201.6-238636?style=for-the-badge" alt="下载 Shatranj 1.6"></a>
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><img src="https://img.shields.io/badge/%E5%BC%95%E6%93%8E-Shatranj%20CX1.0-8957e5?style=for-the-badge" alt="Shatranj CX1.0 引擎"></a>
</p>

---

在原版 48K Spectrum、2 MB Spectrum Next、装有 Spectranext 卡带的 Spectrum 或 Windows、macOS、Linux 的 Qt 客户端之间通过 Direct TCP、MQTT 或 Spectranext MATCH 联网对弈，无需账号或中央服务器。身边没有对手时，Shatranj 借助内置的 Z80 国际象棋引擎（[CX1.0 / CX+1.0](https://ignaciomonge.github.io/shatranj/engine/)）在 Spectrum 上离线与你对弈。

## 1.6 版新功能

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-hero.png" alt="在 Spectranext 上打开 Setup，3D 棋盘旁设为 GAME CPU、LEVEL 9 与 THINK 开启；旁边是在 ZX Spectrum 128K 上与 CX1.0 进行的 3D 对局，ANALYSIS 显示正在探索的变例" width="880">
</p>

<p align="center">
  <img src="docs/assets/cx1-results.svg#gh-light-mode-only" alt="Shatranj（CX1.0 / CX+1.0）Classic 每项 300 局（Next 2 MB 为 200 局）。Classic 各自计时：对 Colossus 4.2 得 91.7%，对 Quirkafleeg 2.9 得 77.2%，对 Quirkafleeg NNUE 128K 得 71.2%，对限制 2100 的 Stockfish 19 得 55.0%。Next 2 MB 28 MHz 1-wait：对 Quirkafleeg Next Beta 2 得 79.3%。Classic 双方 10 秒限：对 Colossus 4.2 得 96.7%，对 Quirkafleeg 2.9 得 77.7%" width="880">
  <img src="docs/assets/cx1-results-dark.svg#gh-dark-mode-only" alt="Shatranj（CX1.0 / CX+1.0）Classic 每项 300 局（Next 2 MB 为 200 局）。Classic 各自计时：对 Colossus 4.2 得 91.7%，对 Quirkafleeg 2.9 得 77.2%，对 Quirkafleeg NNUE 128K 得 71.2%，对限制 2100 的 Stockfish 19 得 55.0%。Next 2 MB 28 MHz 1-wait：对 Quirkafleeg Next Beta 2 得 79.3%。Classic 双方 10 秒限：对 Colossus 4.2 得 96.7%，对 Quirkafleeg 2.9 得 77.7%" width="880">
</p>

<p align="center">
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><strong>CX1.0 交互式报告</strong></a> ·
  <a href="docs/engine.md"><strong>引擎指南</strong></a> ·
  <a href="docs/releases/1.6.zh-CN.md"><strong>1.6 版发行说明</strong></a> ·
  <a href="#截图库与棋子样式"><strong>截图库</strong></a> ·
  <a href="#快速开始"><strong>快速开始</strong></a>
</p>

<table>
  <tbody>
    <tr>
      <td><strong>离线与 Shatranj 对弈</strong><br><code>GAME → CPU</code> 在带 divMMC 的 Classic 和 Spectranext 上运行 CX1.0，在 2 MB Next 上运行 CX+1.0（512 KiB 置换表、3 子 KPK 残局库、H=32 8 位 NNUE）。无需网络，无需 PC。</td>
      <td><strong>十个级别与 THINK</strong><br>从 LEVEL 0 入门失误到 LEVEL 9 每步约 10 秒（Next 以 28 MHz 搜索至 13 层）。<strong>THINK</strong> 默认开启，<strong>ANALYSIS</strong> 显示搜索路线。</td>
    </tr>
    <tr>
      <td><strong>开局库与残局知识</strong><br>内置 294 个局面的开局库，并具备象马将杀以及守住经典理论和棋残局的能力。</td>
      <td><strong>保存、继续并复盘 CPU 对局</strong><br>十个独立存档位，可附带私人笔记（<code>OFFER → NOTE</code>）。通过 <code>FILE → SAVE</code> / <code>FILE → LOAD</code> 随时保存或续玩，也可在 <strong>REVIEW</strong> 中回放。</td>
    </tr>
    <tr>
      <td><strong>无网也能启动</strong><br>开机找不到网络的 Spectrum 会自动打开 Setup，随时可直接选择 <strong>CPU</strong> 或 <strong>REVIEW</strong>。</td>
      <td><strong>重绘 3D 棋子与更多手写 Z80</strong><br>Classic 和 Spectranext 上的 CLASSIC 与 SCULPT 轮廓更清晰，走法提示更快，各型号 Spectrum 可用内存更大。</td>
    </tr>
  </tbody>
</table>

## 平台与特性

| 客户端 | 平台 | 网络与离线模式 | 发行形式 |
| --- | --- | --- | --- |
| **Qt 桌面版** | Windows、macOS、Linux | Direct TCP、MQTT、Stockfish 辅助、复盘 | 对应系统的软件包或可执行文件 |
| **ZX Spectrum Classic** | 48K 或 128K ZX Spectrum | Direct TCP、MQTT、离线人机（9 层） | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| **Spectrum Next** | ZX Spectrum Next（2 MB，28 MHz） | Direct TCP、MQTT、离线人机（13 层） | `SHATRANJ.nex`（独立单文件） |
| **Spectranext** | 配有 Spectranext 卡带的 ZX Spectrum | Direct TCP、MQTT、MATCH（固件 1.2+）、离线人机 | 从网上直接启动或通过向导安装 |

- **全平台互通：** 采用相同的棋规、网络协议、合法走法提示、时钟、着法记录、聊天、提和/认输/悔棋、存档恢复与实时对局统计。
- **断线恢复与离线复盘：** Spectrum 客户端可恢复死机、复位或断电中断的对局；**REVIEW** 可离线回放 PGN、Spectrum 完整棋谱和 CPU 存档，桌面版支持 Stockfish 代弈和查看存档。

> [!NOTE]
> **Spectrum 硬件要求：** Classic 和 Next 联网需要通过 UART 连接运行 ESP-AT 固件的 ESP（兼容 ZX-Uno 的 UART 需启用 ESP 发送端 CTS 流控，可用 [NetManZX](https://github.com/IgnacioMonge/NetManZX) 设置）；MQTT/ROOM 需要支持 `AT+CIPRECVMODE` 的 ESP-AT 固件（已在 AT 1.7 与 2.x 上测试）。Next 只需一个独立 NEX 文件，且自 1.6 起**必须为 2 MB 机型**；Spectranext 使用卡带自带网络（固件 1.0+，MATCH 需 1.2+）。`GAME → CPU` 无需网络，但 Classic 仍需 divMMC/esxDOS 载入 OVL 和 DAT。

## 下载与安装

在[最新发行页面](https://github.com/IgnacioMonge/shatranj/releases/latest)下载可直接运行的版本。桌面版按操作系统选择软件包，Classic 下载三文件套装，Next 下载独立 NEX 文件，Spectranext 版本直接通过网址启动。

### 桌面版

下载 Windows、macOS 或 Linux 的软件包，按需解压后启动 Shatranj。两台电脑之间对局无需 Spectrum 硬件。

### ZX Spectrum Classic

将 `SHATRANJ.tap`、`SHATRANJ.OVL` 和 `SHATRANJ.DAT` 复制到 divMMC 卡的同一目录并载入 `SHATRANJ.tap`。游戏解压时，两枚兵会在 `loading` 上方旋转，并停留在屏幕上直到横幅出现。

> [!IMPORTANT]
> 请务必将**同一次构建**的 `SHATRANJ.tap`、`SHATRANJ.OVL` 和 `SHATRANJ.DAT` 放在一起，并保持文件名不变。

### Spectrum Next

将 `SHATRANJ.nex` 复制到 Next 的 SD 卡，并从 NextZXOS 的文件浏览器启动。

> [!IMPORTANT]
> **必须使用 2 MB 版 Spectrum Next。** 自 Shatranj 1.6 起，`SHATRANJ.nex` 将 CX+1.0 的神经网络存入 bank 48–55 并强制要求 2 MB 内存。1 MB 版 Next 无法启动 1.6（包括联网对局），请继续使用 **Shatranj 1.5**。

### Spectranext 卡带

1. 将卡带更新到 **Spectranext 固件 1.0 或更高版本**（过旧时程序停在 `FIRMWARE OUTDATED: SEE README`），按 [Spectranext 官方说明](https://docs.spectranext.net/tutorials/setting-up-mounts)配置卡带与 Wi-Fi。
2. 在 Spectranext 菜单中选择 **Load Resource URL**，输入以下地址之一：
   - `https://ignaciomonge.github.io/shatranj/` — 无需安装直接运行，每次启动从网络获取最新版本。
   - `https://ignaciomonge.github.io/shatranj/install/` — 运行向导安装到卡带本地存储并启动，之后可从本地 XFS 启动 `SHATRANJ.ZX`，再次加载该网址即可更新。
3. 两种方式共享卡带上的设置和存档，更新后也会保留。
4. 使用 **MATCH** 需要 **1.2 或更高版本**固件（较旧支持版本聚焦 MATCH 时会提示 `MATCH NEEDS FIRMWARE 1.2+`，已保存的 MATCH 配置会以 DIRECT 打开）。

> [!NOTE]
> GitHub Releases 中的 ZIP 压缩包**不能**作为 Spectranext 资源挂载，请使用上述 HTTPS 地址。

## 快速开始

### 人机对战

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-cpu-setup.png" alt="Spectrum 的 Setup 中 GAME 设为 CPU、CORE 设为 CX1.0、THINK 开启且 LEVEL 为 9" width="480">
</p>

1. 在 Setup 中将 **GAME** 设为 **CPU**。
2. 选择你的 **COLOR** 和 0 至 9 级 **LEVEL**。**THINK** 默认开启，可根据需要关闭。
3. 选择 **START**。

按 **BREAK** 可让电脑走出目前找到的最佳着法。按 **EDIT** 打开对局菜单：**FILE** 用于保存或继续人机对局，**GAME** 用于重置或退出。操作方式、各级别说明和完整测试结果见 [CX1.0 页面](docs/engine.md)。

### 联网对局（Direct TCP、MQTT 与 MATCH）

1. 在双方设备上启动 Shatranj。
2. 一方选 **Host**，另一方选 **Guest**，两端都选 **Direct** 或 **MQTT**（Spectranext 之间也可选 **LINK MATCH**）。
3. 使用 **Direct TCP** 时，加入方输入主机地址和端口，并确认防火墙和路由允许连接（Direct 不使用 MQTT 服务器）。在 macOS 12+ 上，AirPlay 接收器默认占用 TCP 5000 端口；在 Mac 上做 Direct 主机时，请双方改用其他端口（或关闭 AirPlay 接收器）。
4. 使用 **MQTT** 时，双方连接到同一服务器、端口和房间；房间码第二个字母选择服务器（`C` HiveMQ 默认、`D` Mosquitto、`E` EMQX；不可用时主机改选另一台并发送新房间码）。
5. 使用 **MATCH (Spectranext)** 时，双方需 1.2+ 固件（推荐 1.4）且处于不同公网 IP：主机选 **CREATE**、名字与颜色并启动（显示 `NAME (W)`/`NAME (B)`），对手选 **JOIN** 并启动、用上下键选中主机按 ENTER 或 SPACE（BREAK 取消）。私人对局时主机开启 **CODE ON** 并告知四字符代码（保留在状态栏），加入方启动前填入 **CODE**（错误代码会停留列表并提示 `WRONG CODE`，主机启动后带 `*` 显示）。配对后即走 Shatranj 的 DIRECT 协议；与 Classic、Next 或 Qt 对弈请选 DIRECT 或 MQTT。
6. 主机选择颜色后开局，待手番指示轮到自己时即可用聊天或坐标输入走棋。

## 截图库与棋子样式

### ZX Spectrum 上的 3D

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-classic-3d.png" alt="Spectranext 上的 CLASSIC、ISOMET 和 SCULPT 3D 棋子，各用一种棋盘配色" width="880"><br>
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

### 棋子样式与棋盘主题

在 Spectrum 上，可在 Setup 或对局中的 **THEME** 里选择。在桌面版上，打开 **Preferences → Board**。

#### ZX Spectrum Classic 与 Spectranext

Classic 和 Spectranext 提供三套 16×16 棋子（**BERRY**、**SPICY**、**PIXEL**）和五种配色（**Classic**、**Blue**、**Green**、**Cyan**、**Magenta**）。

将 **VIEW** 设为 **3D** 后，Setup 中的 **SET** 和对局中的 **THEME → ASSET** 提供三套 3D 棋子：**CLASSIC**（Shatranj 2）、**ISOMET**（方形底座的等距造型）和 **SCULPT**（雕塑造型）。

<p align="center">
  <img src="docs/assets/piece-sets-3d.png#gh-light-mode-only" alt="ZX Spectrum 棋盘上的 CLASSIC、ISOMET 和 SCULPT 3D 棋子样式" width="760">
  <img src="docs/assets/piece-sets-3d-dark.png#gh-dark-mode-only" alt="ZX Spectrum 棋盘上的 CLASSIC、ISOMET 和 SCULPT 3D 棋子样式" width="760">
</p>

<table>
  <tr>
    <th>2D 棋子样式</th>
    <th>棋盘主题</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="BERRY、SPICY 和 PIXEL 棋子样式" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Classic、Blue、Green、Cyan 和 Magenta 棋盘主题" width="620"></td>
  </tr>
</table>

#### ZX Spectrum Next

Next 客户端使用 16×16 硬件精灵，提供三套源自 Lichess 的棋子（**California**、**MPChess**、**TotoY**）和五种 RGB333 棋盘主题（**Black & White**、**Blue 3**、**Green**、**Brown**、**Wood**）。将 **VIEW** 设为 **3D** 后，每套棋子都有自己的 3D 造型，棋盘为 640×256。

<table>
  <tr>
    <th>Next 棋子样式</th>
    <th>Next 棋盘主题</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Spectrum Next 上的 California、MPChess 和 TotoY 棋子" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Spectrum Next 上的 Black &amp; White、Blue 3、Green、Brown 和 Wood 主题" width="620"></td>
  </tr>
</table>

#### 桌面版

Qt 客户端提供六套棋子（**california**、**gioco**、**kiwen-suwi**、**merida**、**mpchess**、**totoy**）和五种棋盘纹理。每套棋子也都有用于 **View: 3D board** 的 3D 造型。

## 使用 Shatranj 与参考手册

由主机开始对局；双方都可以提和、悔棋或提议从兼容存档恢复对局，只有轮到的一方能走棋。

结束后不会自动再赛，只有主机可以提议新开一局（Spectrum 上显示 `S:STATS  RESTART? Y/N` 与 `S:STATS  WAITING OPPONENT`，拒绝或按 BREAK 结束会话；Qt 双方都有 **Game stats**，主机有 **Restart Game**）。统计涵盖已完成的每步用时和吃子，载入后从该局面开始统计。

离线复盘不会修改原文件：在 Spectrum 上选 **REVIEW** 和 **LOAD** 即可打开存档或 `/SYS/CONFIG`（Spectranext 为 `/CFG`）下的 `.PGN`（FAT SD 卡支持长文件名并显示如 `TORNEO~2` 的短名，扩展名不区分大小写）。TYPE 标明 PGN/STJ，**F** 切换星标收藏，**O/P** 或方向键逐步移动，**Q/A** 跳至开局/终局，**PLAY → GOTO** 跳至指定回合，**AUTO** 与 **EVERY**（1–99 秒）控制自动播放，**NOTES** 显示 PGN/STJ2 注释，**INFO** 显示对局资料，**THEME** 可翻转棋盘、切换 2D/3D 与记谱方式，**SAVE** 保存复盘偏好。在桌面版先断开连接，再点 **Review**。

<details>
<summary><strong>桌面版操作</strong>（Qt 客户端、Stockfish 代弈、3D 视图与手册）</summary>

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

</details>

<details>
<summary><strong>Spectrum 操作</strong>（Setup 按键、棋盘光标、FILE 菜单与选项卡）</summary>

| 场景 | 操作 |
| --- | --- |
| Setup：移动焦点 | 上下键或 `Q`/`A` 遍历选项；左右键或 `O`/`P` 在同一行的两项间切换（GAME/LINK、IP/PORT、NOTAT/COLOR、VIEW/SOUND、SET/HINT） |
| Setup：更改选项 | 空格或 Enter 在当前位置切换到下一个值（或触发操作行） |
| Setup：编辑文本 | 在 CODE、IP、ROOM、TIME 或 NAME 上按空格或 Enter。若 NAME 为空，或 JOIN 下的 ROOM、IP、CODE 为空，可直接输入。按 Caps Shift 加 `5` 至 `8` 中的键或按 BREAK 可退出而不输入。 |
| 棋盘：移动光标 | 方向键（`5`/`6`/`7`/`8`）或 `Q`/`A`/`O`/`P` |
| 棋盘：选择起点或终点 | 空格 |
| 打开输入栏或提交输入 | Enter |
| 打开对局菜单 | **EDIT**（经典键盘上为 `Caps Shift` + `1`） |
| FILE 菜单 | 用 `Q`/`A` 选择存档位。Enter/空格载入已占用的存档位，或保存到空存档位。`S` 保存到所选存档位；覆盖时按 `Y` 确认，`N` 或 BREAK 取消。`E` 删除。 |
| 对局中查看统计 | 选择 **STATS**，按任意键返回棋盘 |
| 对局结束后 | `S` 打开统计，主机回答 `RESTART? Y/N` |
| 关于画面 | `C` 显示新功能（Classic 和 Spectranext） |

对局菜单有 **FILE · NTWRK · OFFER · THEME · STATS · INFO** 六个选项卡。用左右键选择选项卡、上下键选择操作、Enter/空格确认。在 CPU 对局中，选项卡为 **FILE**（SAVE、LOAD）、**GAME**（RESET、LEAVE）、**OFFER**、**THEME**、**STATS** 和 **INFO**（THINK 在 Setup 中设置）。**OFFER → NOTE** 为当前局面添加私人笔记。**THEME** 可设置棋盘、棋子（ASSET）、提示、翻转、视图及声音。**INFO** 可打开帮助或 ABOUT 画面。对手走棋时 STATS 会保持打开，着法确认后只刷新数据而不重绘边框和标题，计时和网络连接照常运行。

</details>

<details>
<summary><strong>文本命令与升变</strong>（<code>/draw</code>、<code>/resign</code>、<code>/takeback</code>、<code>/comment</code>）</summary>

| 输入 | 作用 | 适用客户端 |
| --- | --- | --- |
| `e2e4` | 发送坐标记谱的走法 | Qt 和 Spectrum |
| `/draw` | 提和 | Qt 和 Spectrum |
| `/resign` | 认输 | Qt 和 Spectrum |
| `/takeback` | 请求撤回上一步 | Qt 和 Spectrum |
| `/comment 文字` | 按 Y 确认后保存当前局面的私人笔记 | Spectrum |
| `/save [名称]` | 将局面保存到本机 | Qt；Spectrum 使用 FILE |
| `/load [名称]` | 请求从存档恢复局面 | Qt；Spectrum 使用 FILE |

其他文本会作为聊天消息发送。当兵走到底线时，Qt 会在目标格旁显示四种棋子：直接点击一枚，或用 Q/R/B/N 或方向键选择后按 **Enter** 确认，按 **Esc** 取消。所有 Spectrum 版本都会在目标格显示一枚后和闪烁的光标：用方向键或常用的导航按键切换 Q/R/B/N，按 **ENTER** 确认，按 **BREAK** 取消。在 Spectrum 上，通知行显示方向键和 ENTER 的提示，输入行保持空白。手动输入走法时也可指定升变棋子，例如 `e7e8n`。Spectrum 的 OFFER 菜单组发出相同的 `/takeback`、`/draw` 和 `/resign` 命令。由 Stockfish 代弈时，这三项由引擎决定，Qt 会拒绝玩家输入的这些命令。

</details>

<details>
<summary><strong>从源码编译与开发文档</strong>（<code>make tap</code>、<code>make nex</code>、<code>make test</code>、<code>make client-test</code>）</summary>

克隆、拉取或切换分支后，请初始化固定版本的 UartZX 依赖：

```sh
git submodule update --init --recursive
```

新检出时使用 `git clone --recurse-submodules`。GitHub 源码压缩包不包含子模块内容。`make uartzx-updates` 会列出 UartZX 的上游新提交，但不改变固定的版本。

`make nex` 使用主机上的 C++17 编译器（`CXX`）构建随附的 TramaZX 压缩工具。构建 Qt 客户端需要 Qt 6.10 或更高版本。

支持的构建入口是仓库中的 Makefile：

```sh
make tap              # 生成 Spectrum Classic 的 TAP + OVL + DAT
make nex              # 生成 Spectrum Next 的独立 NEX
make client-test      # 编译并测试 Qt 客户端
make test             # 在主机上运行共享代码和 Spectrum 测试
```

`make tap` 会把 Classic 文件写到 `release/`。请将 TAP、OVL 和 DAT 放在一起。`make nex` 会把独立的 Next 镜像写到 `release/Next/SHATRANJ.nex`。

有关构建要求、架构、协议规范和验证步骤，请查阅[开发者文档](docs/README.md)。桌面客户端专用说明见[Qt 指南](client/README.md)。

</details>

## 致谢与许可证

- **BERRY 棋子**：基于[Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit)，作者为[BerryArray](https://berryarray.itch.io)。
- **SPICY 棋子**：基于[Chess Pieces](https://spicygame.itch.io/chess-pieces)，作者为[Spicy Game](https://spicygame.itch.io)。
- **PIXEL 棋子**：基于[Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/)，作者为[Ben Rosen](https://benrosen.github.io)。
- **Ikkle 字体**：Spectrum 上的紧凑文字基于 Brixdee 的[Ikkle 4](https://www.dafont.com/es/ikkle-4.font)。
- 第三方代码和美术资源保留原有的许可证和声明。

Shatranj 是按[GNU General Public License v3.0](LICENSE)或更高版本发布的自由软件。第三方条款列于[声明文件](THIRD_PARTY_NOTICES.md)。

## 作者

**M. Ignacio Monge Garcia — 2026**

欢迎前往[官方仓库](https://github.com/IgnacioMonge/shatranj)报告问题或提交贡献。

<p align="center"><sub>自 2026 年起，让 ZX Spectrum 玩家在线对弈。</sub></p>
