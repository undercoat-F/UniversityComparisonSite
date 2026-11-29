-- 2026-11-02〜03 のクロール（抽出を直した後、深さ3）で入った行の整理（論理削除）。2026-11-03
-- 詳しくは docs/troubleshooting/2026-11_data_enrichment_issues.md の #19・#20。
--
-- 1. 学位ではないページ（教員・名簿・ニュースなど）と科目（module）を not_program にする
-- 2. 同じ大学・同じプログラム名・同じ is_online の行は1つだけ残し、残りを duplicate にする
--    （URL のクエリだけが違う同じページ、例: Chester の ?removeCourse=… が別の行として保存されていた）
--    残す行の優先順: クエリのない URL > /modules/ を含まない URL > 短い URL > 古い id
--
-- 対象は検索結果に出ている行（excluded_reason が NULL か needs_review）だけ。何度実行しても同じ結果になる。
-- バックアップ: backup_20261103.degree_programs_excluded_reason（id と実行前の excluded_reason）

CREATE SCHEMA IF NOT EXISTS backup_20261103;
CREATE TABLE IF NOT EXISTS backup_20261103.degree_programs_excluded_reason AS
SELECT id, excluded_reason FROM public.degree_programs;

UPDATE public.degree_programs
SET excluded_reason = 'not_program'
WHERE (excluded_reason IS NULL OR excluded_reason = 'needs_review')
  AND (
      source_url ~* '/(faculty-directory|users|people|staff|profiles?|person|directory|news|events?|stories|blog|publications?)(/|$)'
      OR program_name ~* '\mmodules?\M'
  );

WITH ranked AS (
    SELECT
        id,
        row_number() OVER (
            PARTITION BY university_id, lower(btrim(program_name)), is_online
            ORDER BY (source_url LIKE '%?%'), (source_url ~* '/modules?/'), length(source_url), id
        ) AS rn
    FROM public.degree_programs
    WHERE excluded_reason IS NULL OR excluded_reason = 'needs_review'
)
UPDATE public.degree_programs p
SET excluded_reason = 'duplicate'
FROM ranked r
WHERE r.id = p.id
  AND r.rn > 1;
