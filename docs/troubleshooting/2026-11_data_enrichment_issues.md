# データ拡充（2026-11-01〜03）で見つかった不具合と調べ方

HTTPS 公開から Observer による seed の追加、分散クローラーでの本番 DB への書き込みまでの間に見つかった不具合のまとめ。
各項目は「症状 → 調べ方 → 原因 → 対処」の順に書く。学習用なので、調べ方のコマンドも残している。

- 状態の凡例：**済**＝直した / **未**＝まだ直していない / **回避**＝その場しのぎの対応だけ
- 秘密情報（.env の値）はコマンド例に出さない。`dotenv_values` で読み込んで使う

## 目次

| # | 分類 | 不具合 | 状態 |
|---|---|---|---|
| 1 | 抽出 | **ほぼすべてのページが学位プログラムとして保存される** | 済（未コミット。Worker にはデプロイ済み） |
| 2 | 抽出 | 学費として年度や無関係な数字を拾う | 未 |
| 3 | クロール | 深さの上限が取得時に効かず、キューが50万件超まで増える | 回避（深さ3・キューを purge） |
| 4 | Worker | t3.micro でメモリ不足（OOM）になり、Worker が強制終了される | 未（1台1プロセスでも再発。#20） |
| 5 | Worker | SQS の受信ハンドルが期限切れになり、削除に失敗して Worker が落ちる | 済（未コミット） |
| 6 | SQS | MessageDeduplicationId が128文字を超えて送信に失敗する | 済 |
| 7 | Producer | 再実行すると 0件しか送らない（重複除外の印が先に付く） | 回避 |
| 8 | Observer | Neon の自動停止で DB 接続が切れ、観測結果が失われる | 済 |
| 9 | Observer | Brave Search の利用上限（402）で TypeError になる | 済 |
| 10 | Observer | 一覧ページ単位の判定で、無関係なサイトまで seed になる | 済 |
| 11 | Observer | 古い seed に無関係なサイトが残っている | 回避 |
| 12 | デプロイ | Caddy が `{env.DOMAIN}` を証明書のドメインにしようとする | 済 |
| 13 | デプロイ | API の .env に *_TABLE が足りない | 済 |
| 14 | デプロイ | クローラー用の EC2 でも docker compose が DOMAIN を必須にする | 回避 |
| 15 | 運用 | 手元の PC のメモリ不足で、長い SSH のコマンドが止められる | 回避 |
| 16 | データ | 大学の国が unknown になる（CA・AU） | 済（未コミット） |
| 17 | テスト | 手元の環境変数によってテストの結果が変わる | 済 |
| 18 | 運用 | Neon 無料プランの容量（512MB）に近づく | 回避（クロールを停止） |
| 19 | データ | URL のクエリだけが違う同じページが、別の行として何度も保存される | 回避（論理削除） |
| 20 | Worker | 1台1プロセスでも OOM が再発し、処理が約1/10に落ちる | 未 |
| 21 | データ | 学位名を含まない行（needs_review）の大半がノイズで、検索結果に出る | 済（未コミット） |

---

## 1. ほぼすべてのページが学位プログラムとして保存される（未）

**症状**

- 1日で degree_programs が 3,569件から 356,312件に増えた。ページ1件につき平均1.1件の行がある
- ランダムに15件見ると、本物のプログラムは3〜4件。ほかは人のページ（`Dr Jane Jones | King's College London`）、FAQ、TOEFL の案内、寮の規約などだった

**調べ方**

1. **件数とペースを見る**。時間ごとの件数を数えて、異常な量かどうかを確かめる
   ```sql
   SELECT date_trunc('hour', created_at) h, count(*) FROM public.degree_programs
   WHERE created_at >= now() - interval '6 hours' GROUP BY 1 ORDER BY 1;
   ```
2. **ページ1件あたりの行数を見る**。1.1件なら「ページを見つけるたびに1件作っている」と分かる
   ```sql
   SELECT avg(n), max(n) FROM (SELECT source_url, count(*) n FROM public.degree_programs
   WHERE created_at >= '2026-11-01' GROUP BY 1) t;
   ```
3. **ランダムに中身を見る**。`ORDER BY random() LIMIT 15` で偏りなく取り出す。件数だけでは質が分からない
4. **URL の形で大まかに分ける**。`CASE WHEN source_url ~* '/(people|staff)/' THEN ...` で分けて数える
   - 結果：course 系 155,247件 / その他 154,479件 / research 25,544件 / people 15,713件
5. **コードをたどる**。「ページ → DB の行」の流れを、保存側からさかのぼる
   - `record_writer.py` → `db/json_to_rows.py`（`transform_records_to_rows`）→ `dataclass.add_extracted_record` → `crawlworker.run_url_task`
   - `run_url_task` では `page_record["degrees"]` が空でなければ保存する。そこで `extract_info` を読む
6. **実際のページで再現する**。問題のページを取得して、同じ関数に通す。改行で区切った場合と比べる
   ```python
   import collections, types, httpx
   from bs4 import BeautifulSoup
   from crawler.crawlworker import extract_info
   html = httpx.get("https://www.kcl.ac.uk/people/dr-jane-jones", follow_redirects=True).text
   soup = BeautifulSoup(html, "html.parser")
   text = soup.get_text(separator=" ", strip=True)          # Worker と同じ取り出し方
   s = types.SimpleNamespace(extraction_drop_stats=collections.Counter())
   print(len(text.splitlines()), extract_info(s, text, soup.title.get_text()))
   ```

**結果（再現）**

| ページ | `separator=" "`（今のやり方） | `separator="\n"` |
|---|---|---|
| KCL の人のページ | 1行 → PhD として1件（price=7848） | 318行 → 0件 |
| Lakehead の FAQ | 1行 → Master として1件（price=5027） | 254行 → 2件 |
| Swansea のコースページ（本物） | 125行 → 5件 | 1044行 → 2件 |

**原因**

- `crawlworker.run_url_task` が本文を `soup.get_text(separator=" ", strip=True)` で取り出していて、**ページ全体が1行になる**
- `extract_info` は「1行ずつ見て、学位の言葉（degree / graduate / phd など）と数字があれば学位の行とみなす」作りになっている
- ページ全体が1行だと、ナビゲーションの「Undergraduate / Postgraduate」と、どこかの数字があるだけで、どのページも条件を満たしてしまう
- さらに `extract_info` が1件も返さなくても、`json_to_rows.transform_records_to_rows` はタイトルを名前にして1件作る（`if not degrees:` の部分）。ただし `run_url_task` 側で degrees が空のページは保存していないので、今回はこちらの経路は使われていない
- このやり方は 2026-06（`0dc9ecf`）からある。以前は件数が少なかったので目立たなかった

**対処（2026-11-02、未コミット）**

1. `crawlworker.page_text_for_extraction` を追加した。`nav`・`footer`・h1 を含まない `header` などを除いてから、`separator="\n"` で1要素1行にする
2. `should_exclude_course_page` で、パスに people / staff / directory / news / stories / events / publications などを含む URL と、`/research/hub/` を除くようにした
3. テストを追加した：`tests/test_extraction_noise.py`
4. 今回入った行は、`db/cleanup/20261101_classify_programs.sql` と同じ方法で論理削除する。または 11/1 のバックアップから作り直す（未）

**直したあとの確かめ方**

- 今回 DB に入ったページを、カテゴリごとにランダムに選ぶ。変更前と変更後の両方で抽出して、件数を並べる（スクラッチの `eval_extraction.py`）
- 人・ニュース・研究・その他のページは、ほぼすべて 0件になった。本物のコースページ（Sheffield Hallam、UOW、QMUL）は残った

**直す途中で見つかったこと（2つ）**

1. **テストが不具合を再現していなかった**
   - 最初に書いたテスト用の人のページは、古いやり方でも 0件だった。本物の KCL のページと違い、本文に fee などの言葉がなく、数字が学費の文脈ではないとして除かれていたため
   - メニューに「Fees and funding」を足して、古いやり方では 1件・新しいやり方では 0件になることを確かめた
   - **学び**：直したあとに通るだけでなく、直す前のコードで失敗することも確かめる
2. **1ページの処理が100秒以上かかるようになった**
   - QMUL のコースページで、`extract_info` が終わらなくなった
   - `faulthandler.dump_traceback_later(60)` で、止まっている場所を出した。`detect_course_type` が `_keyword_hits` を呼んでいる所だった
   - `detect_course_type` の呼び出し時間を測ると、1回0.23秒だった。1要素1行にしたことで学位の行が671行になり、行ごとにページ全体の本文を数え直していた
   - ページ全体と見出しの数え上げ結果を `functools.lru_cache` で使い回すようにして、5.5秒になった
   - **学び**：1つの関数の入力の形（行の数）を変えると、その先の処理の回数も変わる。直したあとは、時間も測る

3. **本物のプログラムのページまで 0件になった**
   - 75件で比べ直すと、Adelaide の `Bachelor of Music (Honours)` が 6件 → 0件になっていた
   - そのページの、学位の言葉や fee・$ を含む行を出して見た。学位名の行には数字がなく、学費（`$47,400`）は離れた別の行にあった。「数字のない学位の行は除く」という条件で、54行すべてが除かれていた（`extraction_drop_stats` の `dropped_non_numeric=54`）
   - この条件は、ページ全体が1行だった頃は、たまたま満たされていた。古いやり方でも学費は 2026 や 1036 で、正しい値は取れていなかった
   - タイトルに学位名（Bachelor / MSc / PhD / Hons など。`TITLE_DEGREE_PATTERN`）があるページでは、数字のない行も残すようにした。Undergraduate / Postgraduate は案内のページのタイトルにも使われるので、学位名に入れていない
   - **学び**：ノイズが減ったかだけでなく、本物が残っているかも同じサンプルで見る。比べるときは同じ URL で比べ直す（ランダムに選び直すと、変更の効果とサンプルの違いが混ざる）

**最終的な比較（同じ72ページ）**

| カテゴリ | ページ数 | 変更前に保存 | 変更後に保存 |
|---|---|---|---|
| course 系 | 15 | 14 | 5（Chester BSc、Adelaide BMus、Liverpool Catalan など） |
| その他 | 12 | 12 | 2 |
| ニュース | 15 | 15 | 0 |
| 研究 | 15 | 14 | 2 |
| 人 | 15 | 15 | 0 |

- 変更後に残ったノイズ：国別の案内（Morocco）、学生の体験談、PhD の奨学金の募集、研究のイベント
- 学費の抽出（#2）はまだ直していない

なお、1つのコースのページから学位の行が16件取れても（入学要件の「UK 2:1 degree」など）、DB の一意キー `(university_id, source_url, program_name, course_type, is_online)` で1行にまとまる

## 2. 学費として年度や無関係な数字を拾う（未）

**症状**：#1 の再現で、price に 7848・5027・2027・2026・2015 が入った

**調べ方**

- #1 の再現結果の price を見る
- DB で、学費が 2000〜2099 の行を数える（新しい行のうち学費が付いた 10,889件中 288件）

**原因**

- `extract_info` の `price_pattern` は、最初に見つかった4桁以上の数字を学費にする
- 年度を除く処理は `detect_range_values` にしかなく、price には効いていない
- 通貨の記号がない数字（`currency=None`）も、近くに fee などの言葉があれば残る

**対処（案）**：price にも年度の除外を入れる。通貨の記号か通貨コードがない数字は学費にしない

## 3. 深さの上限が取得時に効かず、キューが50万件超まで増える（未）

**症状**：producer が 38,473件を送ったあと、SQS のキューが 148,939件 → 515,947件まで増え続けた

**調べ方**

- SQS のキューの件数を、時間を空けて2回見る
  ```python
  q.get_queue_attributes(QueueUrl=..., AttributeNames=["ApproximateNumberOfMessages", "ApproximateNumberOfMessagesNotVisible"])
  ```
- `grep -rn max_depth` で、深さの上限をどこで確かめているかを探す。見つかったのは `dataclass/dataclass.py:164`（`enqueue`）だけだった

**原因**

- `ETL_WORKER_MAX_DEPTH=5` で、大学1校から数千ページたどる設定になっていた
- 深さは「リンクをキューに追加するとき」にしか確かめていない。受け取ったメッセージの深さは確かめないので、上限を下げても、キューにある深いメッセージはそのまま取得される

**対処（案）**

- 深さを2〜3にする
- キューを purge して、producer を `DEDUP_ENABLED=0` で再実行する
- または Worker で、受け取ったメッセージの深さが上限を超えていたら、取得せずに削除する

## 4. t3.micro でメモリ不足（OOM）になり、Worker が強制終了される（未）

**症状**：各 Worker のコンテナが、1日で45〜60回再起動した。コンテナの終了コードは 0 で、ログにエラーも出ていない

**調べ方**

1. `docker ps` で Up の時間が短いことに気づく。`docker inspect -f "{{.RestartCount}} {{.State.OOMKilled}}"` で再起動の回数を見る
   - `OOMKilled=false` だったので、最初はメモリ不足ではないと思った
2. ログにエラーが出ていなかったので、**カーネルのログを見る**
   ```bash
   sudo journalctl -k --since -24h | grep -c "Out of memory: Killed"     # 1台あたり 75〜102回
   sudo journalctl -k --since -24h | grep "Out of memory: Killed" | grep -o "anon-rss:[0-9]*kB"
   ```
3. `free -m` でメモリの合計（908MB）を見る

**原因**

- t3.micro（メモリ 908MB）で、Worker 2プロセス × 32並列を動かしていた。1プロセスが最大 約510MB まで増えた
- コンテナのメモリ上限ではなく、ホスト全体のメモリ不足（`global_oom`）でカーネルが python のプロセスを止めていた。そのため docker の `OOMKilled` は false のままだった
- `restart: unless-stopped` で自動的に再起動するので、処理は続いているように見えた

**対処（案）**：1台1プロセスにする / 並列数を16に下げる / t3.small にする / compose に `mem_limit` を付ける

**学び**：`OOMKilled=false` でもメモリ不足のことがある。プロセスが黙って消えたら `journalctl -k`（または `dmesg`）を見る

## 5. SQS の受信ハンドルが期限切れになり、削除に失敗して Worker が落ちる（未）

**症状**：`botocore.exceptions.ClientError: An error occurred (InvalidParameterValue) when calling the DeleteMessage operation ... Reason: The receipt handle has expired.` 1プロセスあたり2〜10回

**調べ方**

- `docker logs -t <container> > /tmp/w.log` でログを保存する。`grep -B2 -A25 Traceback` で例外の前後を見る
- `grep -c "DeleteMessage operation"` で回数を数える

**原因**

- 可視性タイムアウト（180秒）を延ばすのは、Crawl-delay を待つ間だけ（`_extend_visibility_if_needed`）。取得や抽出に時間がかかると、削除する前にタイムアウトが切れる
- `_process_message` の最後の `task_queue.delete_task` が try の外にあるので、例外で consumer が止まり、Worker 全体が終了する

**対処（2026-11-02）**：削除の失敗をつかまえて、`[WORKER][WARN] could not delete message` を出すだけにした（`crawler/distributed/worker.py`）。メッセージは、タイムアウトのあと別の Worker がもう一度処理する。テストは `tests/test_worker.py` の `test_delete_failure_does_not_raise`。処理中にも可視性タイムアウトを延ばすのは、まだやっていない

## 再開の手順（2026-11-02 に実行したもの）

#1〜#5 を直したあと、次の順で再開した。

1. **今回入った行を論理削除する**：`db/cleanup/20261102_exclude_extraction_bug.sql`（356,260行に `extraction_bug_20261101` を付けた）
   - 直した抽出でもう一度見つかった行は、`db_saver` の upsert が除外を外して戻す
   - upsert の確認でつまずいた点：トランザクションの中で実行して ROLLBACK したのに、値が戻らなかった。`_insert_programs_rows` が中で `conn.commit()` していたため。テストに使った1行は手で戻した
   - **学び**：本番で「実行して ROLLBACK」で確かめるときは、呼ぶ関数が中で commit しないかを先に確かめる
2. **SQS を purge する**（521,453件）
3. **Valkey の重複除外の印（`seen:*`）を消す**
   - 印の有効期限は30日なので、残っていると、深さ3までのリンクも「処理済み」としてキューに入らない
   - 1回の `UNLINK` で複数のキーを消そうとして、`ClusterCrossSlotError: Keys in request don't hash to the same slot` になった。ElastiCache Serverless はクラスター構成なので、1つのコマンドで扱うキーは同じスロットにある必要がある
   - 1キーずつの `UNLINK` を、パイプライン（`transaction=False`）でまとめて送って消した（1,127,494件）
4. **深さを3にする**：`.env.worker` の `ETL_WORKER_MAX_DEPTH=3`
5. **Worker を8台にする**：`terraform.tfvars` の `worker_count = 8` → `terraform apply`（4台追加・変更0・削除0）
6. **8台に配る**：未コミットの変更ファイルと `.env.worker` を scp で配り、イメージをビルドする。新しい EC2 は、docker のインストールが終わるのを待ってから clone する
   - 起動は `docker compose --profile distributed up -d --scale worker=1 worker`
   - 動いているコンテナのイメージ（`docker inspect -f {{.Image}}`）が、ビルドしたイメージと同じかも確かめる
7. **producer を再実行する**：Control Plane の上で `nohup` を付けてバックグラウンドで動かす（手元の SSH が切れても止まらないように。#15）
   ```bash
   nohup sudo docker compose --profile distributed run --rm -T \
     -e SEED_URLS_TABLE=observer.seed_urls_run_20261101 -e DEDUP_ENABLED=0 -e ETL_RECENT_SKIP_MONTHS=0 \
     controlplane > ~/producer_20261102.log 2>&1 < /dev/null &
   ```
   - `ETL_RECENT_SKIP_MONTHS=0`：6か月以内に登録した大学のドメインを飛ばす絞り込みを無効にする。11/1 に登録した大学を飛ばさないため

## 6. MessageDeduplicationId が128文字を超えて送信に失敗する（済）

**症状**：`InvalidParameterValue`（MessageDeduplicationId が長すぎる）

**原因**：`domain:url:depth` をそのまま ID にしていた。長い URL だと128文字を超える

**対処**：SHA-256 の16進（64文字）にした（`crawler/distributed/sqs_queue.py` の `deduplication_id`）。テストは `tests/test_sqs_deduplication_id.py`

## 7. 再実行すると 0件しか送らない（回避）

**症状**：#6 を直して producer を再実行したら `queued initial_tasks=0`

**原因**：producer は、Valkey の重複除外の印（`seen:sha1(url)`）を **送信の前に** 付ける。1回目の実行で送信に失敗した URL にも印が残っていた

**対処**：`-e DEDUP_ENABLED=0` で再実行した。本当は、送信に成功してから印を付けるべき

## 8. Neon の自動停止で DB 接続が切れ、観測結果が失われる（済）

**症状**：Observer が `connection already closed` で落ち、UK・AU・NZ・IE の観測結果が保存されなかった

**原因**：Neon の無料プランは、5分間使われないとコンピュートを止める。Observer は検索の間ずっと同じ接続を持っていて、保存するときには切れていた

**対処**：`observer/observe_log.py` に `_run` を足した。接続エラーなら1回だけつなぎ直して、もう一度実行する。テストは `tests/test_observe_log_reconnect.py`

## 9. Brave Search の利用上限（402）で TypeError になる（済）

**症状**：`402 USAGE_LIMIT_EXCEEDED` のあと TypeError で落ちる

**原因**：`_search_with_provider_fallback` が、失敗したときに何も返さない（None）経路があった

**対処**：空の結果を返し、エラー（brave_failed）を記録するようにした。上限は月 $5 で、12/1 ごろにリセットされる。NZ・IE の検索はそれまで保留

## 10. 一覧ページ単位の判定で、無関係なサイトまで seed になる（済）

**症状**：クロスワードの解答、スポーツチーム、アメリカの学校などが seed に入った

**調べ方**：`observer.seed_urls` の今日の行（id >= 660）をドメインで並べて目で見る。無関係なものに共通する形（サブドメイン、国のドメインではない、大学名と一致しない）を探す

**原因**：昇格の判定（`min_hit_count` など）が一覧ページ単位なので、ページが通ると、そのページの候補が全部 seed になる

**対処**：`observer/seed_filter.py`（`judge_root`）で1件ずつ判定するようにした。`seed_adder` の昇格でも使う。テストは `tests/test_seed_filter.py`

## 11. 古い seed に無関係なサイトが残っている（回避）

**対処**：今回のクロールは、新しく作った `observer.seed_urls_run_20261101`（243件）を `SEED_URLS_TABLE` に指定して使った。古い658件は、あとで `judge_root` で見直す

## 12. Caddy が `{env.DOMAIN}` を証明書のドメインにしようとする（済）

**症状**：`subject does not qualify for certificate: '{env.DOMAIN}'`

**原因**：`{env.X}` は実行時に置き換わるので、サイトのアドレスには使えない。設定を読み込むときに置き換わる `{$X}` を使う

**対処**：Caddyfile を `{$DOMAIN}` にした

## 13. API の .env に *_TABLE が足りない（済）

**対処**：`.env.api` に `PUBLIC_SCHEMA` と4つの `*_TABLE` を足した。調べ方：`grep -n "os.getenv\|os.environ" search/*.py` で、API が読む環境変数をすべて出して .env と比べる

## 14. クローラー用の EC2 でも docker compose が DOMAIN を必須にする（回避）

**原因**：docker-compose.yml の `${DOMAIN:?}` は、どのサービスを起動するときでも確かめられる

**対処**：クローラーの .env に `DOMAIN=localhost` を入れた。compose ファイルを web 用とクローラー用に分ければ不要になる

## 15. 手元の PC のメモリ不足で、長い SSH のコマンドが止められる（回避）

**対処**：EC2 側の処理は完了していた（producer のログで確認）。長い処理は EC2 の上で `docker compose run -d` などバックグラウンドで動かし、手元はログを見るだけにする

## 16. 大学の国が unknown になる（済）

**症状**：CA・AU の大学の country が unknown になる（149校）

**原因**：大学の国はページの URL から推測していて（`guess_country_from_url`）、`.uk`・`.edu`・`.jp` しか判定していなかった

**対処**
- `db/cleanup/20261103_fix_university_country.sql`：seed（`observer.seed_urls_run_20261101`）の country を、ドメイン（先頭の www. を除く）が一致する大学に引き継いだ（61校：CA 45・AU 16）
- `guess_country_from_url` に `.ca`・`.au`・`.nz`・`.ie` を追加し、テスト（`GuessCountryTest`）を足した
- 残りの unknown 88校は seed にない `.com`・`.org` の専門学校などで、以前のデータの残り

## 17. 手元の環境変数によってテストの結果が変わる（済）

**症状**：`.env` に `SEARCH_DISCOVERY_*` を入れたら `tests/test_seed_searcher.py` が落ちた

**対処**：テストの `setUp` で該当する環境変数を消すようにした。`test_seed_searcher` を単独で実行すると落ちるのは以前からの問題（dotenv を差し替えているため）

## 18. Neon 無料プランの容量（512MB）に近づく（未）

**調べ方**
```sql
SELECT pg_size_pretty(pg_database_size(current_database()));
SELECT relname, pg_size_pretty(pg_total_relation_size(relid)) FROM pg_statio_user_tables
ORDER BY pg_total_relation_size(relid) DESC LIMIT 6;
```

**状況**：202MB。そのうち degree_programs が 185MB。#1 のペースだと2〜3日で上限に届く。#1 を直して不要な行を消せば戻る

**2026-11-03**：再開後のクロールで 324MB まで増えたため、クロールを止めた。論理削除（UPDATE）とバックアップの表で 355MB になった。PostgreSQL の UPDATE は古い行を残す（MVCC）ので、論理削除でも容量は増える。不要になった行や `backup_*` の表を物理削除し、`VACUUM` すると再利用できるようになる

## 19. URL のクエリだけが違う同じページが、別の行として何度も保存される（回避）

**症状**：Chester が 11,394行あるのに、プログラム名は458種類しかない。11/1 以降の行は 147,154件だが、大学とプログラム名の組み合わせでは 71,992件

**調べ方**
```sql
-- 大学ごとに「行数」と「名前の種類」を比べる。差が大きい大学は重複が多い
SELECT u.name, count(*), count(DISTINCT lower(dp.program_name))
FROM public.degree_programs dp JOIN public.universities u ON u.id = dp.university_id
WHERE dp.created_at >= '2026-11-01' AND dp.excluded_reason IS NULL
GROUP BY 1 ORDER BY 2 DESC LIMIT 6;
```
そのあと、重複の多い大学の行をランダムに見て、source_url を比べた

**原因**
- Chester のコース検索のページには `?removeCourse=122754` のようなクエリが付いたリンクがあり、クエリが違うと別の URL として扱われる
- DB の自然キーに source_url が入っているので、同じページが URL の数だけ別の行になる
- Northumbria の `/courses/…/modules/…` のように、コースの下のページでも同じプログラム名が保存される

**対処（今回）**：`db/cleanup/20261103_dedupe_and_noise.sql` で、同じ大学・同じプログラム名・同じ is_online の行を1つだけ残し、残りを `duplicate` にした（64,384行）。残す行は、クエリのない URL、`/modules/` を含まない URL、短い URL の順に選ぶ

**対処（案）**：リンクを見つけた時点でクエリを取り除く（`canonicalize_url` は重複判定にしか使っていない）。または、保存のときに同じ名前の行をまとめる

## 20. 1台1プロセスでも OOM が再発し、処理が約1/10に落ちる（未）

**症状**：再開直後は1台あたり10分に1,400〜1,900件を処理していたが、約20時間後には60〜200件に落ちた。SQS の残りは 91,240件から 151,035件に増えた

**調べ方**
```bash
# 各 Worker で、直近12時間のカーネルの OOM の回数と、直近10分の処理件数を数える
sudo journalctl -k --since "-12h" | grep -c "Out of memory"
sudo docker compose logs --since 10m worker 2>&1 | grep -c completed
```

**分かったこと**
- 12時間で1台あたり16〜26回、カーネルが worker を止めていた（コンテナは自動で再起動するので、`docker compose ps` では `Up 2 minutes` などに見える）
- 性能計測（Mock）では1プロセスの最大メモリは 110〜124MB だった。本物のサイトでは約510MB まで増える。ページの大きさ、BeautifulSoup の木、大きな sitemap などが原因の候補（未検証）
- 処理が落ちたのは OOM による再起動のほか、残りのタスクが少数の大きなドメインに偏ったことも考えられる（SQS FIFO は同じドメインのタスクを1つずつ処理するため。未検証）

**対処（案）**：compose に `mem_limit` を付けて早めに再起動させる / 窓口を16に下げる / t3.small にする / 大きいページ（例: 2MB 超）は解析しない。プロセスのメモリの推移と、そのとき処理していた URL を記録して原因を確かめる

## 21. 学位名を含まない行（needs_review）の大半がノイズで、検索結果に出る（済）

**症状**：`20261101_classify_programs.sql` を再実行すると、needs_review が 32,914行（11/1 以降）になった。ランダムに20件見ると、本物は3件ほど。Capilano の科目コード（`IDF 240`）、教員のページ、留学の案内など。検索の初期表示（last_seen の新しい順）の先頭に出る

**原因**：needs_review は「確認待ち」の印で、検索結果から除外しない（`search/searcher.py` の `VISIBLE_PROGRAM_CONDITION`）。以前は数百件だったので問題にならなかった

**対処**：`VISIBLE_PROGRAM_CONDITION` を `dp.excluded_reason IS NULL` にして、needs_review も検索結果から除外した。本物も約1割（推定3,000件）消えるが、表示の質を優先した。行は残っているので、抽出を直したあとに見直せる

---

## 調べ方の共通の流れ（今回使ったもの）

1. **量を見る**：件数、時間ごとのペース、キューの件数。2回測って、増えているのか減っているのかを見る
2. **中身をランダムに見る**：`ORDER BY random()`。上から見ると偏る
3. **大まかに分ける**：URL の形、例外の種類などで分けて数える（`CASE WHEN`、`grep -c`、`sort | uniq -c`）
4. **流れをさかのぼる**：保存する側から、データを作った関数までコードをたどる
5. **小さく再現する**：問題のページ1件を取得して、同じ関数に通す。条件を1つだけ変えて比べる（`separator=" "` と `"\n"`）
6. **アプリの外も見る**：アプリのログにエラーがなければ、カーネル（`journalctl -k`）、docker（`docker inspect`）、クラウド（SQS の属性）を見る

## よく使ったコマンド

```bash
# Worker の状態（Ubuntu の EC2。docker は sudo が必要な場合がある）
ssh -i ~/UniversityComparisonKey.pem ubuntu@<IP>
sudo docker ps --format "{{.Names}} {{.Status}}"
sudo docker inspect -f "{{.RestartCount}} {{.State.OOMKilled}} {{.State.ExitCode}}" <container>
sudo docker logs --since 10m <container> | wc -l        # 動いているか（直近10分の行数）
sudo docker logs -t <container> 2>&1 | grep -B2 -A25 Traceback
sudo journalctl -k --since -24h | grep "Out of memory"
free -m

# Worker の停止と再開
cd ~/UniversityComparisonSite && sudo docker compose stop worker
cd ~/UniversityComparisonSite && sudo docker compose up -d worker
```
