"""Observer の観測結果（seed_observe_results）から、大学の本体サイトだけを seed に登録する（2026-11-01）。

Observer の昇格（seed_adder.promote_high_quality_targets_from_stage）は一覧ページ単位で判定し、通ると
そのページの候補を全部 seed にするため、検索で見つかった無関係なサイト（クロスワード・スポーツ・求人・
別の国の大学の学部サイトなど）まで登録されていた。ここでは候補を1件ずつ次の条件で選ぶ。

判定の条件は observer/seed_filter.py（Observer の昇格でも同じ判定を使う）。

あわせて、今日の Observer の昇格で登録されたカナダの seed のうち、上の条件に合わないものを enabled=0 にする
（行は残す）。

使い方（リポジトリのルートで。.env の PARENT_DB_OWNER_CONNECTION を使う）:
    python -m db.cleanup.20261101_curate_observer_seeds          # 件数と一覧を表示するだけ
    python -m db.cleanup.20261101_curate_observer_seeds --apply  # 登録・無効化を実行する
"""
from __future__ import annotations

import argparse
import collections
import json
from urllib.parse import urlparse

import psycopg2
from dotenv import dotenv_values

from observer.seed_filter import bare_host, judge_root, names_by_host

# 今日（2026-11-01）の Observer の昇格で登録された seed の id 範囲（これより前は既存の seed）
TODAY_PROMOTED_MIN_ID = 660


def select_university_roots(rows) -> dict[str, tuple[str, str]]:
    """観測結果の行から {ドメイン（www. なし）: (国, root_url)} を返す。判定は observer/seed_filter.py。"""
    selected: dict[str, tuple[str, str]] = {}
    for source_url, roots, hits in rows:
        hits = hits if isinstance(hits, list) else json.loads(hits or "[]")
        roots = roots if isinstance(roots, list) else json.loads(roots or "[]")
        hit_names = names_by_host(hits)
        for root in roots:
            host = bare_host(root)
            ok, country = judge_root(root, source_url=source_url, names=hit_names.get(host, ()))
            # 情報源の国が分からない行（gov.ie の学校一覧など）は、この日の選別では使わない
            if ok and country != "unknown":
                selected.setdefault(host, (country, root.rstrip("/")))
    return selected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="登録・無効化を実行する（省略時は表示だけ）")
    args = parser.parse_args()

    conn = psycopg2.connect(dotenv_values(".env")["PARENT_DB_OWNER_CONNECTION"])
    cur = conn.cursor()
    # 情報源ごとに最新の観測結果（候補があるもの）を使う
    cur.execute(
        """
        SELECT source_url, root_seed_urls, hits FROM observer.seed_observe_results
        WHERE id IN (
            SELECT max(id) FROM observer.seed_observe_results
            WHERE jsonb_array_length(root_seed_urls::jsonb) > 0
            GROUP BY source_url
        )
        """
    )
    selected = select_university_roots(cur.fetchall())

    cur.execute("SELECT id, domain FROM observer.seed_urls")
    existing = {}
    for seed_id, domain in cur.fetchall():
        existing.setdefault(domain.lower().removeprefix("www."), []).append(seed_id)

    to_add = {h: v for h, v in selected.items() if h not in existing}
    keep_ids = {i for h in selected for i in existing.get(h, [])}
    cur.execute("SELECT id, domain FROM observer.seed_urls WHERE id >= %s AND enabled = 1", (TODAY_PROMOTED_MIN_ID,))
    to_disable = [(i, d) for i, d in cur.fetchall() if i not in keep_ids]

    print(f"add: {len(to_add)} {collections.Counter(c for c, _ in to_add.values())}")
    for host in sorted(to_add):
        print(f"  + {to_add[host][0]} {to_add[host][1]}")
    print(f"disable (today's promoted, not a university main site): {len(to_disable)}")
    print("  - " + ", ".join(sorted(d for _, d in to_disable)))

    if not args.apply:
        print("dry run: --apply で実行する")
        return
    for host, (country, root_url) in sorted(to_add.items()):
        cur.execute(
            """
            INSERT INTO observer.seed_urls (country, domain, root_url, depth)
            VALUES (%s, %s, %s, 1)
            ON CONFLICT (domain, root_url) DO NOTHING
            """,
            (country, urlparse(root_url).netloc, root_url),
        )
    cur.execute(
        "UPDATE observer.seed_urls SET enabled = 0, updated_at = CURRENT_TIMESTAMP WHERE id = ANY(%s)",
        ([i for i, _ in to_disable],),
    )
    conn.commit()
    print("applied")


if __name__ == "__main__":
    main()
