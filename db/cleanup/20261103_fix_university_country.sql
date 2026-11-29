-- country が unknown の大学に、クロールで使った seed の country を引き継ぐ。2026-11-03
-- 詳しくは docs/troubleshooting/2026-11_data_enrichment_issues.md の #16。
-- ドメインは先頭の www. を除いて比べる。seed にない大学（.com・.org の専門学校など）は unknown のまま。
-- 何度実行しても同じ結果になる。
UPDATE public.universities u
SET country = s.country,
    updated_at = now()
FROM (
    SELECT DISTINCT ON (lower(regexp_replace(domain, '^www\.', '')))
        lower(regexp_replace(domain, '^www\.', '')) AS domain,
        country
    FROM observer.seed_urls_run_20261101
    ORDER BY lower(regexp_replace(domain, '^www\.', '')), id
) s
WHERE u.country = 'unknown'
  AND s.domain = lower(regexp_replace(split_part(split_part(u.url, '://', 2), '/', 1), '^www\.', ''));
