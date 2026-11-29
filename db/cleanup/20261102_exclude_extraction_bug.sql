-- 2026-11-01〜02 のクロールで、抽出の不具合（本文が1行になり、ほぼすべてのページを学位とみなしていた）
-- によって入った行を論理削除する。詳しくは docs/troubleshooting/2026-11_data_enrichment_issues.md の #1。
--
-- 行は消さずに excluded_reason = 'extraction_bug_20261101' を付ける（抽出の改善に使うため）。
-- 直した抽出でもう一度見つかった行は、db/db_saver.py の upsert が excluded_reason を NULL に戻す。
-- すでに別の理由で除外している行は変えない。何度実行しても同じ結果になる。
UPDATE public.degree_programs
SET excluded_reason = 'extraction_bug_20261101'
WHERE created_at >= '2026-11-01'
  AND excluded_reason IS NULL;
