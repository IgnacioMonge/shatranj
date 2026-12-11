<p align="center">
  <img src="docs/assets/shatranj-banner.png" alt="Shatranj" width="760">
</p>

<p align="center">
  <strong>ZX Spectrum シリーズと現代のパソコンで楽しむオンラインチェス。</strong><br>
  Direct TCP または MQTT · ZX Spectrum Classic、Next、Spectranext · Windows、macOS、Linux
</p>

<p align="center">
  <img src="https://img.shields.io/badge/%E3%83%90%E3%83%BC%E3%82%B8%E3%83%A7%E3%83%B3-1.5-blue" alt="バージョン 1.5">
  <img src="https://img.shields.io/badge/%E9%80%9A%E4%BF%A1%E6%96%B9%E5%BC%8F-Direct%20TCP%20%7C%20MQTT-2ea44f" alt="通信方式：Direct TCP、MQTT">
  <img src="https://img.shields.io/badge/%E3%83%87%E3%82%B9%E3%82%AF%E3%83%88%E3%83%83%E3%83%97-Windows%20%7C%20macOS%20%7C%20Linux-41cd52" alt="デスクトップ：Windows、macOS、Linux">
  <img src="https://img.shields.io/badge/Spectrum-Classic%20%7C%20Next%20%7C%20Spectranext-d52b1e" alt="Spectrum：Classic、Next、Spectranext">
  <img src="https://img.shields.io/badge/%E3%83%A9%E3%82%A4%E3%82%BB%E3%83%B3%E3%82%B9-GPL--2.0-555" alt="ライセンス：GPL 2.0">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.es.md">Español</a> · <a href="README.fr.md">Français</a> · <a href="README.de.md">Deutsch</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a><br>
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest">ダウンロード</a> ·
  <a href="docs/README.md">開発者向けドキュメント</a> ·
  <a href="client/README.md">Qt クライアントガイド</a>
</p>

---

Shatranj では、初代の 48K Spectrum、Spectrum Next、Spectranext カートリッジを装着した Spectrum、または Windows・macOS・Linux 用 Qt クライアントで通信対局ができます。
すべてのクライアントが同じ通信プロトコルとチェスのルールを使うため、異なる対応機種同士でも対局できます。

Spectrum 同士、Spectrum とパソコン、パソコン同士のどの組み合わせでも遊べます。
ゲスト側からホストに到達できる場合は直接接続し、直接つなぎにくい場合は MQTT のルームを利用します。
アカウント登録や中央の対局サーバーは不要です。

## Shatranj の特徴

|  |  |
| --- | --- |
| **対戦の組み合わせ** | Spectrum ↔ Spectrum、Spectrum ↔ パソコン、パソコン ↔ パソコン |
| **接続方法** | Direct TCP、共通のブローカーとルームを使う MQTT、または Spectranext の MATCH |
| **対応機種** | ZX Spectrum Classic、Spectrum Next、Spectranext、Windows、macOS、Linux |
| **対局機能** | 合法手のヒント、時計、着手履歴、チャット、ドロー、投了、待った、セーブ、対局統計 |
| **棋譜の再現** | PGN や完全な Spectrum の棋譜をオフラインで再現できます。Qt のセーブを開くと保存時の局面が表示されます。 |
| **Stockfish** | デスクトップ版ではどの相手と対戦するときも Stockfish に自分の側を任せられます |
| **中断からの復帰** | Spectrum 版ではフリーズ、リセット、停電で中断した対局を再開できます |
| **共通の対局進行** | どの機種もルール、プロトコル、セッションの進み方が同じです |
| **実機向けの形式** | Classic と Spectranext は TAP + OVL + DAT、Next は単体で動く NEX |

## バージョン 1.5 の新機能 — Move by Move

<p align="center">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="docs/screenshots/shatranj-1.5-hero.png">
    <img src="docs/screenshots/shatranj-1.5-hero.webp" alt="モーフィーの「オペラ座の一局」を ZX Spectrum Classic、Spectrum Next、デスクトップ版で 3D 表示してネット対局している様子" width="880">
  </picture>
</p>

- **すべての画面で 3D。** Classicと Spectranext は CLASSIC、ISOMET、SCULPT の駒を描きます。Next では CALIF、MPCHESS、TOTOY にそれぞれ専用の 3D モデルがあります。デスクトップ版ではカメラを回転・ズームできます。VIEW は Setup でも対局中でも切り替えられます。
- **オフラインで振り返る。** PGN や Spectrum の保存対局を、Spectrum でもデスクトップ版でも 1 手ずつ確認できます。Spectrum では **GOTO** で指定の手へ移動、**AUTO** で自動再生、**F** でお気に入りに登録できます。
- **自分だけのメモ。** Spectrum では **OFFER → NOTE** で局面にメモを付けられます。メモは対局と一緒に保存され、Spectrum やデスクトップ版で振り返るときに再び表示されます。
- **Spectrum で好きな駒に昇格。** クイーン、ルーク、ビショップ、ナイトをマス上でプレビューしてから確定します。
- **サウンドとリアルタイム統計。** AY の効果音（または 48K のスピーカー）が相手の手、チェック、提案、チャットを知らせます。Classic と Next では対局中も **STATS** を開いたままにできます。
- **対戦相手と出会いやすく。** MQTT ブローカーが停止しても、ホストは 2 つの予備から 1 つを選び、新しいルームコードを共有します。Spectranext の MATCH 対局は 4 文字のコードで非公開にできます。
- **6 か国語。** デスクトップ版のマニュアル（**F1**）とこのガイドは、英語、スペイン語、フランス語、ドイツ語、中国語、日本語で読めます。

<p align="center">
  <a href="docs/releases/1.5.ja.md"><strong>1.5 リリースノート</strong></a> ·
  <a href="https://github.com/IgnacioMonge/shatranj/releases/latest"><strong>Shatranj 1.5 をダウンロード</strong></a>
</p>

## 目次

- [バージョン 1.5 の新機能 — Move by Move](#バージョン-15-の新機能--move-by-move)
- [対応機種と通信方式](#対応機種と通信方式)
- [ダウンロード](#ダウンロード)
- [インストール](#インストール)
- [クイックスタート](#クイックスタート)
- [画面ギャラリー](#画面ギャラリー)
- [駒のセットと盤のテーマ](#駒のセットと盤のテーマ)
- [Shatranj の使い方](#shatranj-の使い方)
- [ソースからビルドする](#ソースからビルドする)
- [開発](#開発)
- [クレジットとライセンス](#クレジットとライセンス)

## 対応機種と通信方式

| クライアント | 対応機種 | 通信方式 | 配布形式 |
| --- | --- | --- | --- |
| Qt デスクトップ版 | Windows、macOS、Linux | Direct TCP、MQTT | OS 別パッケージまたは実行ファイル |
| ZX Spectrum Classic | 48K または 128K の ZX Spectrum | Direct TCP、MQTT | `SHATRANJ.tap` + `SHATRANJ.OVL` + `SHATRANJ.DAT` |
| Spectrum Next | ZX Spectrum Next | Direct TCP、MQTT | `SHATRANJ.nex` |
| Spectranext | Spectranext カートリッジを装着した ZX Spectrum | Direct TCP、MQTT、MATCH（ファームウェア 1.2 以降） | ウェブから直接起動、またはガイド付きインストール |

Direct TCP はピアツーピア方式です。ゲストからホストのアドレスとポートに接続できる必要があります。MQTT では直接の着信接続は不要で、双方が同じブローカーとルームに接続します。

### Spectrum 側で必要な機器

Classic と Next での通信対局には、ESP-AT ファームウェアを搭載した ESP と対応する UART 接続が必要です。
Classic では OVL と DAT を読み込むために divMMC/esxDOS も使います。
ZX-Uno 互換 UART を使う場合は ESP の送信側で CTS フロー制御を有効にしてください。
[NetManZX](https://github.com/IgnacioMonge/NetManZX)で設定できます。
Next 版は NEX ファイル一つをコピーするだけです。
Spectranext 版はカートリッジ自身の通信機能を使い、ファームウェア 1.0 以降（MATCH は 1.2 以降）が必要です。
ウェブアドレスから直接起動するか、インストーラーを使えます。

## ダウンロード

すぐに遊べる各機種のパッケージは[最新リリース](https://github.com/IgnacioMonge/shatranj/releases/latest)から入手できます。パソコンは OS に合うもの、Classic は三つのファイル一式、Next は単体の NEX を選びます。Spectranext 版はウェブアドレスから起動します。[Spectranext カートリッジ](#spectranext-カートリッジ)の項を参照してください。

## インストール

### デスクトップ

Windows、macOS、Linux 用のパッケージをダウンロードし、必要なら展開して Shatranj を起動します。パソコン同士で対局する場合は Spectrum の実機は不要です。

### ZX Spectrum Classic

`SHATRANJ.tap`、`SHATRANJ.OVL`、`SHATRANJ.DAT` を名前を変えずに divMMC カードの同じディレクトリに置き、`SHATRANJ.tap` をロードします。

### Spectrum Next

`SHATRANJ.nex` を Next の SD カードにコピーし、NextZXOS のファイルブラウザーから起動します。

### Spectranext カートリッジ

1. カートリッジを **Spectranext ファームウェア 1.0 以降**に更新してください。
   古いファームウェアでは `FIRMWARE OUTDATED: SEE README` と表示されて停止します。
   [Spectranext 公式の手順](https://docs.spectranext.net/tutorials/setting-up-mounts)に従い、カートリッジと Wi-Fi を設定します。
2. Spectranext のメニューで **Load Resource URL** を選び、次のいずれかを入力します。
   - <code>https://ignaciomonge.github.io/shatranj/</code> はインストールせずに直接遊ぶためのアドレスです。
     起動のたびにウェブから読み込むので、常に最新版が動きます。
   - <code>https://ignaciomonge.github.io/shatranj/install/</code> はガイド付きインストーラーを起動します。
     Shatranj をカートリッジ内に保存して起動します。
     以後はローカル XFS の `SHATRANJ.ZX` から起動でき、更新時は再びこのアドレスを読み込みます。
3. どちらの方法でも設定とセーブはカートリッジ内に保存されます。二つの起動方法で共有され、更新後も残ります。
4. **MATCH** には **1.2 以降**のファームウェアを使います。
   それより古い対応ファームウェアでは LINK の選択肢が DIRECT と MQTT になり、項目を選ぶと `MATCH NEEDS FIRMWARE 1.2+` と表示されます。
   保存済みの MATCH 設定は DIRECT として開きます。

GitHub Releases の ZIP は Spectranext にマウントできるリソースではありません。上記の HTTPS アドレスを入力してください。

## クイックスタート

1. 双方の機器で Shatranj を起動します。
2. 一方で **Host**、もう一方で **Guest** を選びます。
3. 両方で **Direct** または **MQTT** を選びます。
4. Direct の場合はゲスト側にホストのアドレスとポートを入力します。MQTT の場合は双方で同じブローカー、ポート、ルームを指定します。
5. ホストが駒の色を選んで対局を始めます。ゲストは接続を待ち、手番表示が自分になったら指します。
6. 対局中はチャット欄や Spectrum の文字入力欄で相手と会話できます。

### MATCH (Spectranext)

双方にファームウェア 1.2 以降（1.4 推奨）の Spectranext カートリッジと、それぞれ異なるグローバル IP アドレスが必要です。
Setup で **LINK MATCH** を選びます。
ホストが **CREATE**、名前、色を選んで開始すると、ロビーに `NAME (W)` または `NAME (B)` と表示されます。
相手は **JOIN** で開始し、上下キーでホストを選んで ENTER または SPACE を押します。
BREAK で取り消せます。

非公開対局ではホストが Setup で **CODE ON** を選び、表示された 4 文字のコードを相手に伝えます。
コードはステータス行にも残ります。
ゲストは開始前に **CODE** に入力します。
START を押すと、ホストが `*` 印付きで一覧に表示されます。
コードが違う場合は `WRONG CODE` と表示され、一覧は開いたままです。

MATCH はファームウェアのサービスでカートリッジ同士を引き合わせ、その後は Shatranj の DIRECT 対局プロトコルを使います。
Classic、Next、Qt が相手の場合は、両方のクライアントで DIRECT または MQTT を選んでください。

### Direct TCP

ホストは設定した TCP ポートで待ち受けます。
アドレスとポートをゲストに伝え、ファイアウォールとルーティングが接続を許可しているか確認します。
Direct では MQTT ブローカーを使いません。

### MQTT

両方のクライアントが同じブローカーとルームに接続します。
直接のピアツーピア接続が難しくても、双方がブローカーに到達できれば MQTT が使えます。
ルームコードの 2 文字目がブローカーを表し、`C` は HiveMQ（初期値）、`D` は Mosquitto、`E` は EMQX です。
障害時はホストが別のブローカーを選び、新しいコードを相手に伝えます。

## 画面ギャラリー

### ZX Spectrum の 3D

<p align="center">
  <img src="docs/screenshots/shatranj-1.5-classic-3d.png" alt="ZX Spectrum Classic で 3D 表示した CLASSIC、ISOMET、SCULPT の駒。それぞれ盤の配色が異なる" width="880"><br>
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

## 駒のセットと盤のテーマ

Spectrum では Setup か、対局中の **THEME** で選びます。デスクトップ版では **Preferences → Board** を開きます。

### ZX Spectrum Classic と Spectranext

Classic と Spectranext には 16×16 の駒が 3 セット（**BERRY**、**SPICY**、**PIXEL**）、配色が 5 種類（**Classic**、**Blue**、**Green**、**Cyan**、**Magenta**）あります。

**VIEW** を **3D** にすると、Setup と対局メニューの **SET** で **CLASSIC**（Shatranj 2）、**ISOMET**（正方形の台座を持つ等角投影の駒）、**SCULPT**（彫刻風の駒）を選べます。

<table>
  <tr>
    <th>駒のセット</th>
    <th>盤のテーマ</th>
  </tr>
  <tr>
    <td align="center" width="34%"><img src="docs/assets/piece-sets.png" alt="BERRY、SPICY、PIXEL の駒" width="280"></td>
    <td align="center" width="66%"><img src="docs/assets/board-themes.png" alt="Classic、Blue、Green、Cyan、Magenta の盤テーマ" width="620"></td>
  </tr>
</table>

### ZX Spectrum Next

Next 版は 16×16 のハードウェアスプライトを使います。
Lichess 由来の駒は **California**、**MPChess**、**TotoY** の 3 種類、RGB333 の盤テーマは **Black & White**、**Blue 3**、**Green**、**Brown**、**Wood** の 5 種類です。
**VIEW** を **3D** にすると、各セットに専用の 3D 駒が付き、盤は 640×256 になります。

<table>
  <tr>
    <th>Next の駒のセット</th>
    <th>Next の盤テーマ</th>
  </tr>
  <tr>
    <td align="center" width="36%"><img src="docs/assets/next-piece-sets.png" alt="Spectrum Next の California、MPChess、TotoY の駒" width="300"></td>
    <td align="center" width="64%"><img src="docs/assets/next-board-themes.png" alt="Spectrum Next の Black & White、Blue 3、Green、Brown、Wood の盤テーマ" width="620"></td>
  </tr>
</table>

### デスクトップ

Qt クライアントには 6 つの駒セット（**california**、**gioco**、**kiwen-suwi**、**merida**、**mpchess**、**totoy**）と 5 種類の盤テクスチャがあります。どのセットにも **View: 3D board** 用の 3D 駒があります。

## Shatranj の使い方

対局はホストが開始します。どちらのプレイヤーもドロー、待った、互換性のあるセーブからの再開を申し出ることができます。手番として表示されている側だけが指せます。

終局後に自動で再戦することはなく、新しい対局を提案できるのはホストです。
Spectrum は結果を表示し、次のキー入力でホストには `S:STATS  RESTART? Y/N`、ゲストには `S:STATS  WAITING OPPONENT` を表示します。
S で統計を開き、任意のキーで戻ります。
ホストが Y を押すと再戦を提案します。
断るか BREAK を押すと双方のセッションが終了します。
Qt の **Game stats** はどちらも使え、ホストには **Restart Game** もあります。
統計には完了した手番ごとの消費時間と取った駒が含まれます。
セーブを読み込んだ場合はその局面からの集計になります。

### 棋譜を再現する

棋譜の再現はオフラインで行え、元ファイルは変わりません。
Spectrum では Setup の GAME を **REVIEW** にして **LOAD** を押します。
一覧にはセーブと、`/SYS/CONFIG` にコピーした各 `.PGN` ファイル（Spectranext は `/CFG`）が並びます。
Classic・Next の FAT 形式の SD カードでは PGN の長いファイル名を保持できます。
一覧には `TORNEO~2` のような短い別名が表示され、拡張子の大文字と小文字は区別されません。
TYPE 欄は PGN か STJ かを示します。
**F** でお気に入りを登録・解除でき、登録した名前の前に星が付きます。
**SAVE** で次回起動時の REVIEW 設定を保存します。
O/P または矢印キーで一手ずつ移動し、Q/A で最初・最後の局面に飛びます。
**PLAY → GOTO** は指定した手数へ移動します。
**AUTO** は開いた時点で再生を開始し、**EVERY** は間隔を 1～99 秒で設定します。
**NOTES** は PGN のコメントや STJ2 のメモ、**INFO** は対局情報を表示します。
**THEME** で盤の反転、2D・3D の切り替え、棋譜表記の変更ができます。

パソコンでは切断して **Review** を押します。
初期配置から始まる 1 局分の PGN、または Spectrum の完全な棋譜を一手ずつ再現できます。
Qt のセーブは保存時の局面で開きます。

### デスクトップ版の操作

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

### Spectrum 版の操作

| 場面 | 操作 |
| --- | --- |
| Setup：項目間を移動 | 上下または `Q`/`A` で項目を順に移動。左右または `O`/`P` で同じ行の 2 項目を移動（GAME/LINK、IP/PORT、NOTAT/COLOR、VIEW/SOUND、SET/HINT） |
| Setup：設定値を変える | スペースまたは Enter で次の値に切り替えてその場で確定。未確定の行では表示中の値を確定して先に進みます。 |
| Setup：文字入力 | CODE、IP、ROOM、TIME、NAME でスペースまたは Enter。空の NAME（JOIN では空の ROOM、IP、CODE も対象）には直接入力できます。Caps Shift + `5`～`8` または BREAK で入力せずに戻ります。 |
| 盤：カーソルを移動 | カーソルキー（`5`/`6`/`7`/`8`）または `Q`/`A`/`O`/`P` |
| 盤：移動元・移動先を選択 | スペース |
| 入力欄を開く・送信する | Enter |
| 対局メニューを開く | **EDIT**（従来のキーボードでは `Caps Shift` + `1`） |
| FILE メニュー | `Q`/`A` でスロットを選びます。Enter/スペースで使用中のスロットを読み込むか、空きスロットに保存します。`S` は選択中のスロットに保存し、上書きは `Y` で確定、`N` または BREAK で取り消します。`E` で削除。 |
| 対局中の統計（Classic・Next） | **STATS** を選び、任意のキーで盤に戻る |
| 終局後 | `S` で統計を開き、ホストが `RESTART? Y/N` に回答 |
| 製品情報画面 | `C` で新機能を表示（Classic・Spectranext） |

対局メニューのタブは **FILE · NTWRK · OFFER · THEME · STATS · INFO** です。
左右でタブ、上下で操作を選び、Enter/スペースで確定します。
**OFFER → NOTE** は局面に自分用のメモを付けます。
**THEME** には盤、駒（ASSET）、ヒント、反転、表示、音の設定があります。
**INFO** からヘルプや ABOUT 画面を開けます。
STATS は相手が指しても開いたままで、着手が確定すると枠や見出しを描き直さずに数値を更新します。
見ている間も時計は進み、接続は維持されます。

### テキストコマンド

| 入力 | 動作 | 対応機種 |
| --- | --- | --- |
| `e2e4` | 座標で着手を送信 | Qt・Spectrum |
| `/draw` | ドローを提案 | Qt・Spectrum |
| `/resign` | 投了 | Qt・Spectrum |
| `/takeback` | 直前の手を戻すよう依頼 | Qt・Spectrum |
| `/comment 本文` | Y で確定し、局面に自分用のメモを保存 | Spectrum |
| `/save [名前]` | 局面を自分の機器に保存 | Qt。Spectrum は FILE を使用 |
| `/load [名前]` | 保存局面からの再開を提案 | Qt。Spectrum は FILE を使用 |

その他の文字列はチャットとして送信されます。
ポーンが最終段に届くと、Qt とすべての Spectrum 版で移動先のマスにクイーンと点滅カーソルが表示されます。
矢印キー（Spectrum は通常の移動キーも可）で Q/R/B/N を切り替え、**ENTER** で確定、**Esc**（Qt）または **BREAK**（Spectrum）で取り消します。
通知行に矢印と ENTER の説明が出て、入力行は空のままです。
直接入力では `e7e8n` のように昇格する駒も指定できます。
Spectrum の OFFER グループは同じ `/takeback`、`/draw`、`/resign` コマンドを送ります。
Stockfish が指しているときは引き受けた側の判断もエンジンに任せるため、Qt はこの三つの入力を受け付けません。

## ソースからビルドする

クローン、プル、ブランチ切り替えの後に、固定版の UartZX 依存関係を初期化します。

```sh
git submodule update --init --recursive
```

新しくクローンする場合は `git clone --recurse-submodules` を使います。
GitHub のソースアーカイブにはサブモジュールの中身が含まれません。
`make uartzx-updates` は固定版を変えずに UartZX の新しい変更を一覧表示します。

ビルドにはリポジトリの Makefile を使います。

```sh
make tap              # Spectrum Classic の TAP + OVL + DAT
make nex              # Spectrum Next 用の単体 NEX
make client-test      # Qt のビルドとテスト
make test             # 共通部分と Spectrum 部分をホスト上でテスト
```

`make tap` は Classic 用ファイルを `release/` に出力します。
TAP、OVL、DAT は一緒に保管してください。
`make nex` は Next 用の単体イメージを `release/Next/SHATRANJ.nex` に出力します。

## 開発

ビルド要件、設計、プロトコル仕様、検証方法は[開発者向けドキュメント](docs/README.md)にまとまっています。
デスクトップ版に固有の手順は[Qt ガイド](client/README.md)を参照してください。

## クレジットとライセンス

- **BERRY の駒**：[Chess Pieces 16×16 One-bit](https://berryarray.itch.io/chess-pieces-16x16-one-bit)（作者：[BerryArray](https://berryarray.itch.io)）を基にしています。
- **SPICY の駒**：[Chess Pieces](https://spicygame.itch.io/chess-pieces)（作者：[Spicy Game](https://spicygame.itch.io)）を基にしています。
- **PIXEL の駒**：[Pixel Art Chess Pieces](https://benrosen.github.io/posts/pixel-art-chess-pieces/)（作者：[Ben Rosen](https://benrosen.github.io)）を基にしています。
- **Ikkle フォント**：Spectrum の小型文字は Brixdee の[Ikkle 4](https://www.dafont.com/es/ikkle-4.font)を基にしています。
- 第三者のコードと画像には各作者の元のライセンスと表記が適用されます。

Shatranj は[GNU General Public License v2.0](LICENSE)で公開されている自由ソフトウェアです。
第三者の利用条件は[権利表記のファイル](THIRD_PARTY_NOTICES.md)で確認できます。

## 作者

**M. Ignacio Monge Garcia — 2026**

不具合報告やコントリビューションは[公式リポジトリ](https://github.com/IgnacioMonge/shatranj)で受け付けています。

<p align="center"><sub>2026 年から、ZX Spectrum をオンラインチェスの世界へ。</sub></p>
