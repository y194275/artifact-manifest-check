# Artifact Manifest Check

ビルド成果物や検証用ファイルを、明示的に指定したものだけSHA-256で記録・照合する小さなオフラインツールです。CI成果物の引き渡し、リリース前の確認、検証結果の再現性向上を想定しています。

Python 3.10以上、標準ライブラリのみ。外部通信・API・認証情報・商用製品への接続は不要です。

```sh
python manifest_check.py create --root dist --output manifest.json report.txt
python manifest_check.py verify --root dist manifest.json
python -B -m unittest -v
```

dist内にサンプルreport.txtを用意して実行してください。--output は新しいUTF-8ファイルを作成し、既存ファイルを上書きしません。省略すると標準出力にJSONを出力します。対象は明示されたファイルだけで、ディレクトリを自動収集しません。照合成功は終了コード0、照合失敗は1です。

ハッシュは改変検知に役立ちますが、署名や真正性の証明ではありません。攻撃者が書き換えられるディレクトリでの使用や、同時変更に対する完全な保護は想定していません。マニフェストに含まれるファイル名・ハッシュも公開前に確認してください。

## 動作確認

同じ20件のテストを、Windows・LinuxではPython 3.10〜3.14、macOS arm64ではPython 3.12で実行しました。macOSではシンボリックリンク試験を1件スキップしています。GitHub Actions上の結果とは区別してください。

## ライセンス

この独立ツールの利用条件はLICENSEをご確認ください。
