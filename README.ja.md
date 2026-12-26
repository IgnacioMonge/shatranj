<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>ZX Spectrum シリーズと現代のパソコンで楽しむオンライン＆オフラインチェス。</strong><br>
  Direct TCP・MQTT・MATCH · 内蔵エンジン（CX1.0 / CX+1.0） · ZX Spectrum Classic、Next（2 MB）、Spectranext · Windows、macOS、Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/%E3%83%90%E3%83%BC%E3%82%B8%E3%83%A7%E3%83%B3-1.6-blue" alt="バージョン 1.6">
  <img src="https://img.shields.io/badge/%E9%80%9A%E4%BF%A1%E6%96%B9%E5%BC%8F-Direct%20TCP%20%7C%20MQTT%20%7C%20MATCH-2ea44f" alt="通信方式：Direct TCP、MQTT、MATCH">
  <img src="https://img.shields.io/badge/%E3%83%87%E3%82%B9%E3%82%AF%E3%83%88%E3%83%83%E3%83%97-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="デスクトップ：Windows、macOS、Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum：Classic、Next、Spectranext">
  <img src="https://img.shields.io/badge/%E3%83%A9%E3%82%A4%E3%82%BB%E3%83%B3%E3%82%B9-GPL--3.0--or--later-555" alt="ライセンス：GPL 3.0 以降">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center">
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><img src="https://img.shields.io/badge/%E3%83%80%E3%82%A6%E3%83%B3%E3%83%AD%E3%83%BC%E3%83%89-Shatranj%201.6-238636?style=for-the-badge" alt="Shatranj 1.6 をダウンロード"></a>
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><img src="https://img.shields.io/badge/%E3%82%A8%E3%83%B3%E3%82%B8%E3%83%B3-Shatranj%20CX1.0-8957e5?style=for-the-badge" alt="Shatranj CX1.0 エンジン"></a>
</p>

---

初代の 48K Spectrum、2 MB の Spectrum Next、Spectranext カートリッジを装着した Spectrum、または Windows・macOS・Linux 用 Qt クライアント間で、Direct TCP・MQTT・Spectranext MATCH を使った通信対局がアカウントや中央サーバーなしで楽しめます。対局相手がいないときは、内蔵の Z80 エンジン（[CX1.0 / CX+1.0](https://ignaciomonge.github.io/shatranj/engine/)）によって、Shatranj が Spectrum 本体だけでオフラインの相手を務めます。

## バージョン 1.6 の新機能

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-hero.png" alt="3D 盤の上で GAME を CPU、LEVEL 9、THINK オンにした Spectranext の Setup と、読んでいる手順を ANALYSIS に表示する ZX Spectrum 128K 上の CX1.0 との 3D 対局" width="880">
</p>

<p align="center">
  <img src="docs/assets/cx1-results.svg#gh-light-mode-only" alt="Shatranj（CX1.0 / CX+1.0）Classic 各 300 局（Next 2 MB は 200 局）。Classic 持ち時間：Colossus 4.2 に 91.7%、Quirkafleeg 2.9 に 77.2%、Quirkafleeg NNUE 128K に 71.2%、Stockfish 19（2100）に 55.0%。Next 2 MB 28 MHz 1-wait：Quirkafleeg Next Beta 2 に 79.3%。Classic 双方 10 秒制限：Colossus 4.2 に 96.7%、Quirkafleeg 2.9 に 77.7%" width="880">
  <img src="docs/assets/cx1-results-dark.svg#gh-dark-mode-only" alt="Shatranj（CX1.0 / CX+1.0）Classic 各 300 局（Next 2 MB は 200 局）。Classic 持ち時間：Colossus 4.2 に 91.7%、Quirkafleeg 2.9 に 77.2%、Quirkafleeg NNUE 128K に 71.2%、Stockfish 19（2100）に 55.0%。Next 2 MB 28 MHz 1-wait：Quirkafleeg Next Beta 2 に 79.3%。Classic 双方 10 秒制限：Colossus 4.2 に 96.7%、Quirkafleeg 2.9 に 77.7%" width="880">
</p>

<p align="center">
  <a href="https://ignaciomonge.github.io/shatranj/engine/"><strong>CX1.0 インタラクティブレポート</strong></a> ·
  <a href="docs/engine.md"><strong>エンジンガイド</strong></a> ·
  <a href="docs/releases/1.6.ja.md"><strong>1.6 リリースノート</strong></a> ·
  <a href="#画面ギャラリーと駒セット"><strong>画面ギャラリー</strong></a> ·
  <a href="#クイックスタート"><strong>クイックスタート</strong></a>
</p>

<table>
  <tbody>
    <tr>
      <td><strong>Shatranj とオフライン対局</strong><br><code>GAME → CPU</code> で divMMC 搭載 Classic と Spectranext は CX1.0、2 MB Next は CX+1.0（512 KiB 置換表・3 駒 KPK ビットベース・H=32 8 ビット NNUE）を実行します。ネットワークも PC も不要です。</td>
      <td><strong>10 段階のレベルと THINK</strong><br>初心者向けの LEVEL 0 から 1 手約 10 秒の LEVEL 9 まで（Next は 28 MHz で最大 13 半手探索）。<strong>THINK</strong> は初期設定でオン、<strong>ANALYSIS</strong> に読み筋を表示します。</td>
    </tr>
    <tr>
      <td><strong>定跡ブックと終盤知識</strong><br>294 局面の定跡ブックに加え、ビショップ＋ナイトのメイトや典型的な引き分けの終盤を正しく指します。</td>
      <td><strong>CPU 対局の保存・再開・再現</strong><br>自分用のメモ（<code>OFFER → NOTE</code>）を残せる 10 個の専用スロットに保存し、<code>FILE → SAVE</code> / <code>FILE → LOAD</code> でいつでも保存・再開、<strong>REVIEW</strong> で振り返れます。</td>
    </tr>
    <tr>
      <td><strong>ネットワークなしで起動</strong><br>起動時にネットワークが見つからない Spectrum は自動で Setup を開き、そのまま <strong>CPU</strong> や <strong>REVIEW</strong> を選べます。</td>
      <td><strong>3D 駒の描き直しと手書き Z80 化</strong><br>Classic と Spectranext で CLASSIC と SCULPT の輪郭がすっきりし、着手ヒントの描画と空きメモリが改善しました。</td>
    </tr>
  </tbody>
</table>

## 対応機種と特徴

| クライアント | 対応機種 | 通信方式とオフライン機能 | 配布形式 |
| --- | --- | --- | --- |
| **Qt デスクトップ版** | Windows、macOS、Linux | Direct TCP、MQTT、Stockfish 代打ち、棋譜再現 | OS 別パッケージまたは実行ファイル |
| **ZX Spectrum Classic** | 48K または 128K の ZX Spectrum | Direct TCP、MQTT、CPU オフライン（最大 9 半手） | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| **Spectrum Next** | ZX Spectrum Next（2 MB、28 MHz） | Direct TCP、MQTT、CPU オフライン（最大 13 半手） | `SHATRANJ.nex`（単体動作） |
| **Spectranext** | Spectranext カートリッジを装着した ZX Spectrum | Direct TCP、MQTT、MATCH（FW 1.2 以降）、CPU オフライン | ウェブから直接起動またはガイド付きインストール |

- **全機種で互いに対局可能：** 同じルールと通信プロトコル、合法手ヒント、時計、着手履歴、チャット、ドロー／投了／待った、セーブ／再開、リアルタイム統計を備えています。
- **中断復帰とオフライン再現：** Spectrum 版はフリーズ・リセット・停電から対局を再開でき、**REVIEW** は PGN・完全棋譜・CPU セーブをオフラインで再現します（デスクトップ版は Stockfish 代打ちやセーブ閲覧にも対応）。

> [!NOTE]
> **Spectrum 側の必要機器：** Classic と Next の通信対局には ESP-AT ファームウェア搭載 ESP との UART 接続が必要です（ZX-Uno 互換 UART では [NetManZX](https://github.com/IgnacioMonge/NetManZX) で ESP 送信側の CTS フロー制御を有効にします）。MQTT/ROOM には `AT+CIPRECVMODE` 対応の ESP-AT ファームウェアが必要です（AT 1.7 / 2.x で動作確認）。Next 版は NEX ファイル 1 つだけで、1.6 以降は **2 MB RAM が必須**です。Spectranext 版はカートリッジ自身の通信機能（FW 1.0 以降、MATCH は 1.2 以降）を使います。`GAME → CPU` にネットワークは不要ですが、Classic では OVL と DAT の読み込みに divMMC/esxDOS が必要です。

## ダウンロードとインストール

[最新リリース](https://github.com/IgnacioMonge/shatranj/releases/latest)から各機種用のパッケージを入手できます。パソコンは OS に合うパッケージ、Classic は 3 ファイル一式、Next は単体の NEX を選び、Spectranext 版はウェブアドレスから起動します。

### デスクトップ

Windows、macOS、Linux 用のパッケージをダウンロードし、必要なら展開して Shatranj を起動します。パソコン同士で対局する場合は Spectrum の実機は不要です。

### ZX Spectrum Classic

`SHATRANJ.tap`、`SHATRANJ.OVL`、`SHATRANJ.DAT` を divMMC カードの同じディレクトリに置き、`SHATRANJ.tap` をロードします。ゲームの展開中は `loading` の上で 2 つのポーンが回り、バナーが表示されるまで画面に残ります。

> [!IMPORTANT]
> **同じビルド**の `SHATRANJ.tap`、`SHATRANJ.OVL`、`SHATRANJ.DAT` を名前を変えずに一緒に置いてください。

### Spectrum Next

`SHATRANJ.nex` を Next の SD カードにコピーし、NextZXOS のファイルブラウザーから起動します。

> [!IMPORTANT]
> **2 MB の Spectrum Next が必須です。** Shatranj 1.6 から `SHATRANJ.nex` は CX+1.0 のニューラルネットをバンク 48–55 に格納し、2 MB RAM を必須とします。1 MB の Next では 1.6（通信対局を含む）を起動できないため、**Shatranj 1.5** をそのままお使いください。

### Spectranext カートリッジ

1. カートリッジを **Spectranext ファームウェア 1.0 以降**に更新し（古いファームウェアでは `FIRMWARE OUTDATED: SEE README` で停止）、[Spectranext 公式の手順](https://docs.spectranext.net/tutorials/setting-up-mounts)に従いカートリッジと Wi-Fi を設定します。
2. Spectranext のメニューで **Load Resource URL** を選び、次のいずれかを入力します。
   - `https://ignaciomonge.github.io/shatranj/` — インストールせずに直接起動。毎回ウェブから読み込むため常に最新版が動きます。
   - `https://ignaciomonge.github.io/shatranj/install/` — カートリッジ内のローカル XFS にインストールして起動。以後は `SHATRANJ.ZX` から起動し、更新時は再び読み込みます。
3. どちらの方法でも設定とセーブはカートリッジ内に共有保存され、更新後も残ります。
4. **MATCH** にはファームウェア **1.2 以降**が必要です（それより古い対応版では LINK で選ぶと `MATCH NEEDS FIRMWARE 1.2+` と表示され、保存済みの MATCH 設定は DIRECT で開きます）。

> [!NOTE]
> GitHub Releases の ZIP は Spectranext にマウントできるリソースでは**ありません**。上記の HTTPS アドレスを入力してください。

## クイックスタート

### コンピューターと対局する

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-cpu-setup.png" alt="GAME を CPU、CORE を CX1.0、THINK をオン、LEVEL を 9 にした Spectrum の Setup" width="480">
</p>

1. Setup で **GAME** を **CPU** にします。
2. **COLOR** と 0～9 の **LEVEL** を選びます。**THINK** は初期設定でオンです（必要に応じてオフにしてください）。
3. **START** を押します。

**BREAK** を押すとコンピューターがそれまでの最善手を指します。**EDIT** で対局メニューが開き、**FILE** で CPU 対局の保存・再開、**GAME** でリセットや終了ができます。操作方法、各レベル、全対局結果は[CX1.0 のページ](docs/engine.md)を参照してください。

### 通信対局（Direct TCP・MQTT・MATCH）

1. 双方の機器で Shatranj を起動します。
2. 一方で **Host**、もう一方で **Guest** を選び、両方で **Direct** または **MQTT** を選択します（Spectranext 同士なら **LINK MATCH** も可）。
3. **Direct TCP** はゲスト側にホストのアドレスとポートを入力し、ファイアウォール／ルーティングを確認します（MQTT ブローカー不要）。macOS 12 以降では AirPlay レシーバーが既定で TCP 5000 番を使用するため、Mac で Direct ホストを行う場合は双方で別ポートを選ぶか AirPlay レシーバーをオフにしてください。
4. **MQTT** は双方で同じブローカー・ポート・ルームを指定します。ルームコードの 2 文字目がブローカー（`C` HiveMQ 初期値、`D` Mosquitto、`E` EMQX）で、障害時はホストが別のブローカーを選び新コードを共有します。
5. **MATCH (Spectranext)** は双方にファームウェア 1.2 以降（1.4 推奨）と異なるグローバル IP が必要です。ホストが **CREATE**・名前・色を選んで開始するとロビーに `NAME (W)`/`NAME (B)` と表示され、相手は **JOIN** から上下キーで選んで ENTER/SPACE を押します（BREAK で取消）。非公開対局ではホストが **CODE ON** の 4 文字コードを伝え（ステータス行にも表示）、ゲストが開始前に **CODE** へ入力します（不一致時は `WRONG CODE` のまま一覧に残り、開始済みのホストには `*` が付きます）。マッチング後は DIRECT プロトコルで進行し、Classic・Next・Qt と対戦するときは DIRECT または MQTT を選びます。
6. ホストが駒の色を選んで対局を始め、手番表示が自分になったらチャットや座標入力で進めます。

## 画面ギャラリーと駒セット

### ZX Spectrum の 3D

<p align="center">
  <img src="docs/screenshots/shatranj-1.6-classic-3d.png" alt="Spectranext で 3D 表示した CLASSIC、ISOMET、SCULPT の駒。それぞれ盤の配色が異なる" width="880"><br>
  <sub>Classic と Spectranext：5 種類の盤の配色のうち 3 つで CLASSIC、ISOMET、SCULPT を表示。</sub>
</p>

### Spectrum Next の 3D

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-next-3d.png" alt="Spectrum Next で 3D 表示した CALIF、MPCHESS、TOTOY の駒。赤いひし形が c4 のビショップの合法手を示す" width="880"><br>
  <sub>CALIF は Blue 3、MPCHESS は Green、TOTOY は Wood。赤いひし形は選んだ駒の合法手を示します。</sub>
</p>

### デスクトップ版の 3D

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-desktop-3d.png" alt="デスクトップ版の 3D 盤。Merida、California、Gioco、Kiwen-suwi の駒" width="880"><br>
  <sub>Merida、California、Gioco、Kiwen-suwi。カメラを有効にすると回転とズームができます。</sub>
</p>

### 振り返りとメモ

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-review.png" alt="GAME を REVIEW にした Spectrum の Setup と、盤の横に PGN コメントを表示して 3D で振り返るオペラ座の一局" width="592"><br>
  <sub>Setup で GAME: REVIEW を選び、オペラ座の一局を 3D で振り返ると、PGN コメントが INFO に表示されます。</sub>
</p>

### 駒のセットと盤のテーマ

Spectrum では Setup か、対局中の **THEME** で選びます。デスクトップ版では **Preferences → Board** を開きます。

#### ZX Spectrum Classic と Spectranext

Classic と Spectranext には 16×16 の駒が 3 セット（**BERRY**、**SPICY**、**PIXEL**）、配色が 5 種類（**Classic**、**Blue**、**Green**、**Cyan**、**Magenta**）あります。

**VIEW** を **3D** にすると、Setup の **SET** と対局中の **THEME → ASSET** で 3 種類の 3D 駒（**CLASSIC**（Shatranj 2）、**ISOMET**（正方形の台座を持つ等角投影の駒）、**SCULPT**（彫刻風の駒））を選べます。

<p align="center">
  <img src="docs/assets/piece-sets-3d.png#gh-light-mode-only" alt="ZX Spectrum 盤上の 3D 駒セット CLASSIC、ISOMET、SCULPT" width="760">
  <img src="docs/assets/piece-sets-3d-dark.png#gh-dark-mode-only" alt="ZX Spectrum 盤上の 3D 駒セット CLASSIC、ISOMET、SCULPT" width="760">
</p>

<table>
  <tr>
    <th>2D の駒セット</th>
    <th>盤のテーマ</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="BERRY、SPICY、PIXEL の駒" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Classic、Blue、Green、Cyan、Magenta の盤テーマ" width="620"></td>
  </tr>
</table>

#### ZX Spectrum Next

Next 版は 16×16 のハードウェアスプライトを使います。Lichess 由来の駒は **California**、**MPChess**、**TotoY** の 3 種類、RGB333 の盤テーマは **Black & White**、**Blue 3**、**Green**、**Brown**、**Wood** の 5 種類です。**VIEW** を **3D** にすると、各セットに専用の 3D 駒が付き、盤は 640×256 になります。

<table>
  <tr>
    <th>Next の駒のセット</th>
    <th>Next の盤テーマ</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Spectrum Next の California、MPChess、TotoY の駒" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Spectrum Next の Black &amp; White、Blue 3、Green、Brown、Wood の盤テーマ" width="620"></td>
  </tr>
</table>

#### デスクトップ

Qt クライアントには 6 つの駒セット（**california**、**gioco**、**kiwen-suwi**、**merida**、**mpchess**、**totoy**）と 5 種類の盤テクスチャがあります。どのセットにも **View: 3D board** 用の 3D 駒があります。

## Shatranj の使い方とリファレンス

対局はホストが開始し、双方ともドロー、待った、互換性のあるセーブからの再開を申し出ることができます。手番側だけが指せます。

終局後に自動再戦はなく、ホストだけが再戦を提案できます（Spectrum では結果後に `S:STATS  RESTART? Y/N`／`S:STATS  WAITING OPPONENT` を表示し、断るか BREAK で終了、Qt は双方に **Game stats**、ホストに **Restart Game** を提供）。統計には完了した手番ごとの時間と取った駒が記録されます（途中読込はその局面から集計）。

オフラインの棋譜再現では Spectrum の Setup で **REVIEW** と **LOAD** を選び、セーブや `/SYS/CONFIG`（Spectranext は `/CFG`）の `.PGN` を開きます（FAT SD カード上の長い PGN 名にも対応し、`TORNEO~2` のような短い別名を表示、拡張子の大文字小文字は不問）。TYPE は PGN/STJ を区別し、**F** で星付きのお気に入り登録、**O/P** か矢印で 1 手移動、**Q/A** で最初／最後、**PLAY → GOTO** で指定手数へ移動、**AUTO** と **EVERY**（1～99 秒）で自動再生、**NOTES** で PGN コメントや STJ2 メモ、**INFO** で情報、**THEME** で盤反転・2D/3D・表記切替、**SAVE** で設定保存ができます。パソコンでは切断して **Review** を押します。

<details>
<summary><strong>デスクトップ版の操作</strong>（Qt クライアント・Stockfish・3D カメラ・操作ガイド）</summary>

| 目的 | 操作 |
| --- | --- |
| セッションを設定する | Direct または MQTT と、Host または Guest を選び、アドレスとポート、またはブローカーとルームを入力 |
| 駒を動かす | 移動元、移動先の順にクリック |
| 文字や着手を送る | チャットの入力欄に書き、Enter を押す |
| 保存・復元する | ボタン、または `/save [名前]` と `/load [名前]` を使用 |
| 通信内容を見る | **Log** で送受信メッセージ（RX/TX）を読める形式で表示 |
| 見た目や名前を変える | **Preferences**（歯車、Ctrl+, または Cmd+,）で盤、駒、ヒント、名前、Stockfish を設定 |
| Stockfish に指してもらう | **Preferences > Engine** でインストールし、必要なら着手前の待ち時間を設定。歯車の隣の **♞** を押すと、Stockfish の対局中はボタンが紫になります。 |
| 統計を見る | 対局中または終局後に **Game stats**（棒グラフのボタン）を押す |
| 3D 表示と全画面 | 右上の **3D** を押します。星をオンにするとマウスで回転・ズームできます。**F11** で盤を拡大し、**Esc** で戻ります。 |
| ガイドを読む | **?** または **F1** を押して言語を選びます。[デスクトップ版操作ガイドを読む](assets/pc-client/manual/manual.ja.md)。 |

クライアントは設定と最近使った有効な Direct アドレスを記憶します。対局、手番、着手の各時計も表示します。

</details>

<details>
<summary><strong>Spectrum 版の操作</strong>（Setup・盤カーソル・FILE メニュー・タブ）</summary>

| 場面 | 操作 |
| --- | --- |
| Setup：項目間を移動 | 上下または `Q`/`A` で項目を順に移動。左右または `O`/`P` で同じ行の 2 項目を移動（GAME/LINK、IP/PORT、NOTAT/COLOR、VIEW/SOUND、SET/HINT） |
| Setup：設定値を変える | スペースまたは Enter で次の値に切り替えます（操作行を実行） |
| Setup：文字入力 | CODE、IP、ROOM、TIME、NAME でスペースまたは Enter。空の NAME（JOIN では空の ROOM、IP、CODE も対象）には直接入力できます。Caps Shift + `5`～`8` または BREAK で入力せずに戻ります。 |
| 盤：カーソルを移動 | カーソルキー（`5`/`6`/`7`/`8`）または `Q`/`A`/`O`/`P` |
| 盤：移動元・移動先を選択 | スペース |
| 入力欄を開く・送信する | Enter |
| 対局メニューを開く | **EDIT**（従来のキーボードでは `Caps Shift` + `1`） |
| FILE メニュー | `Q`/`A` でスロットを選びます。Enter/スペースで使用中のスロットを読み込むか、空きスロットに保存します。`S` は選択中のスロットに保存し、上書きは `Y` で確定、`N` または BREAK で取り消します。`E` で削除。 |
| 対局中の統計 | **STATS** を選び、任意のキーで盤に戻る |
| 終局後 | `S` で統計を開き、ホストが `RESTART? Y/N` に回答 |
| 製品情報画面 | `C` で新機能を表示（Classic・Spectranext） |

対局メニューのタブは **FILE · NTWRK · OFFER · THEME · STATS · INFO** です。左右でタブ、上下で操作を選び、Enter/スペースで確定します。CPU 対局のタブは **FILE**（SAVE、LOAD）、**GAME**（RESET、LEAVE）、**OFFER**、**THEME**、**STATS**、**INFO** です（THINK は Setup で設定します）。**OFFER → NOTE** は局面に自分用のメモを付けます。**THEME** には盤、駒（ASSET）、ヒント、反転、表示、音の設定があります。**INFO** からヘルプや ABOUT 画面を開けます。STATS は相手が指しても開いたままで、着手が確定すると枠や見出しを描き直さずに数値を更新し、時計や接続は維持されます。

</details>

<details>
<summary><strong>テキストコマンドと昇格</strong>（<code>/draw</code>・<code>/resign</code>・<code>/takeback</code>・<code>/comment</code>）</summary>

| 入力 | 動作 | 対応機種 |
| --- | --- | --- |
| `e2e4` | 座標で着手を送信 | Qt・Spectrum |
| `/draw` | ドローを提案 | Qt・Spectrum |
| `/resign` | 投了 | Qt・Spectrum |
| `/takeback` | 直前の手を戻すよう依頼 | Qt・Spectrum |
| `/comment 本文` | Y で確定し、局面に自分用のメモを保存 | Spectrum |
| `/save [名前]` | 局面を自分の機器に保存 | Qt。Spectrum は FILE を使用 |
| `/load [名前]` | 保存局面からの再開を提案 | Qt。Spectrum は FILE を使用 |

その他の文字列はチャットとして送信されます。ポーンが最終段に届くと、Qt では移動先の横に 4 種類の駒が表示されます。駒をクリックするか、Q/R/B/N または矢印キーで選んで **Enter** で確定し、**Esc** で取り消します。すべての Spectrum 版では移動先のマスにクイーンと点滅カーソルが表示され、矢印キーまたは通常の移動キーで Q/R/B/N を切り替え、**ENTER** で確定、**BREAK** で取り消します。Spectrum 版では通知行に矢印と ENTER の説明が出て、入力行は空のままです。直接入力では `e7e8n` のように昇格する駒も指定できます。Spectrum の OFFER グループは同じ `/takeback`、`/draw`、`/resign` コマンドを送ります。Stockfish が指しているときは引き受けた側の判断もエンジンに任せるため、Qt はこの三つの入力を受け付けません。

</details>

<details>
<summary><strong>ソースからビルド・開発資料</strong>（<code>make tap</code>・<code>make nex</code>・<code>make test</code>・<code>make client-test</code>）</summary>

クローン、プル、ブランチ切り替えの後に、固定版の UartZX 依存関係を初期化します。

```sh
git submodule update --init --recursive
```

新しくクローンする場合は `git clone --recurse-submodules` を使います。GitHub のソースアーカイブにはサブモジュールの中身が含まれません。`make uartzx-updates` は固定版を変えずに UartZX の新しい変更を一覧表示します。

`make nex` はホストの C++17 コンパイラ（`CXX`）を使って、付属の圧縮ツール TramaZX をビルドします。Qt クライアントのビルドには Qt 6.10 以降が必要です。

ビルドにはリポジトリの Makefile を使います。

```sh
make tap              # Spectrum Classic の TAP + OVL + DAT
make nex              # Spectrum Next 用の単体 NEX
make client-test      # Qt のビルドとテスト
make test             # 共通部分と Spectrum 部分をホスト上でテスト
```

`make tap` は Classic 用ファイルを `release/` に出力します。TAP、OVL、DAT は一緒に保管してください。`make nex` は Next 用の単体イメージを `release/Next/SHATRANJ.nex` に出力します。

ビルド要件、設計、プロトコル仕様、検証方法は[開発者向けドキュメント](docs/README.md)にまとまっています。デスクトップ版に固有の手順は[Qt ガイド](client/README.md)を参照してください。

</details>

## クレジットとライセンス

- **BERRY の駒**：[Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit)（作者：[BerryArray](https://berryarray.itch.io)）を基にしています。
- **SPICY の駒**：[Chess Pieces](https://spicygame.itch.io/chess-pieces)（作者：[Spicy Game](https://spicygame.itch.io)）を基にしています。
- **PIXEL の駒**：[Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/)（作者：[Ben Rosen](https://benrosen.github.io)）を基にしています。
- **Ikkle フォント**：Spectrum の小型文字は Brixdee の[Ikkle 4](https://www.dafont.com/es/ikkle-4.font)を基にしています。
- 第三者のコードと画像には各作者の元のライセンスと表記が適用されます。

Shatranj は[GNU General Public License v3.0](LICENSE)以降で公開されている自由ソフトウェアです。第三者の利用条件は[権利表記のファイル](THIRD_PARTY_NOTICES.md)で確認できます。

## 作者

**M. Ignacio Monge Garcia — 2026**

不具合報告やコントリビューションは[公式リポジトリ](https://github.com/IgnacioMonge/shatranj)で受け付けています。

<p align="center"><sub>2026 年から、ZX Spectrum をオンラインチェスの世界へ。</sub></p>
