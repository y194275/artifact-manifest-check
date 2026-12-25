# Artifact Manifest Check

**コピーしたファイルやバックアップが元の状態と同じか、アップロードせずに確認できます。**

ファイルの変更・欠損・追加をSHA-256で検出する無料のオフラインツールです。バックアップ、USBメモリへのコピー、AIで作成した成果物、配布用ファイルなどに使えます。

[English](README.md) · [利用例](EXAMPLES.md) · [更新履歴](CHANGELOG.md)

## 画面操作で使う（初心者向け）

Python 3.10以上とTkinterが必要です。GitHubからZIPをダウンロードして展開します。Windowsでは `launch-gui.bat` をダブルクリックできます。ターミナルから起動する場合は次のコマンドを使います。

```sh
python manifest_check.py gui
```

1. 確認したいフォルダを選択します。
2. 基準を記録するJSONファイルの保存先を、対象フォルダの外に指定します。
3. 「基準を作成」を押します。
4. コピー後や更新後にフォルダと保存したJSONを選び、「フォルダを確認」を押します。

結果には一致・変更・欠損・追加・エラーの件数が表示されます。画面右上で日本語と英語を切り替えられます。対象ファイルを変更したり外部へ送信したりしません。Tkinterがない環境ではコマンド版を利用できます。現時点でPython不要の実行ファイルは配布していません。

## コマンドで使う

フォルダ全体を確認する場合：

```sh
python manifest_check.py snapshot --root dist --output dist-manifest.json
python manifest_check.py check --root dist dist-manifest.json
```

AIやCIから使う場合は `--json` を付けると構造化された結果を受け取れます。従来の `create` と `verify` は引き続き利用できます。v1マニフェストでも `check --strict` で未登録ファイルを確認できます。

```sh
python manifest_check.py check --root dist dist-manifest.json --json
```

終了コードは一致が0、差分やエラーが1、引数エラーが2です。`--jobs` で1〜16の並列数を指定できます（標準4）。高速化効果はストレージやファイル構成に依存します。

## 任意のインストール

リポジトリを展開した場所で `python -m pip install .` を実行すると、`artifact-manifest-check` コマンドを使用できます。ビルド時の依存ライブラリ取得は発生する場合がありますが、実行時の外部依存はありません。PyPIへの登録はまだ行っていません。

## 注意事項

自分で管理する、処理中に変更されないフォルダを対象にしてください。フォルダ全体の検証では隠しファイルも含みます。空のフォルダ自体は記録しません。シンボリックリンクや特殊ファイルなどは拒否し、不完全な走査を成功扱いしません。

元のJSONファイルは信頼できる場所に保管してください。このツールはバックアップ、電子署名、マルウェア検査、競合に対して完全に安全なサンドボックスの代替ではありません。ファイル名・サイズ・ハッシュがJSONに含まれるため共有前に内容をご確認ください。対象は最大10,000ファイル、JSONは最大4MiBです。

## テスト・ライセンス

```sh
python -B -m unittest -v
```

GitHub Actionsの結果は[こちら](https://github.com/y194275/artifact-manifest-check/actions)。ライセンスはMITです。
