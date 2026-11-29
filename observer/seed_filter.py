"""検索で見つかった候補 URL が「大学の本体サイト」かどうかを1件ずつ判定する。

Observer は大学名で検索した結果から seed の候補を作るため、候補には大学と関係のないサイト
（クロスワードの解答・スポーツチーム・求人・別の国の大学の学部サイトなど）が混ざる。
seed_adder はここで判定を通った候補だけを seed_urls に登録する。

判定の条件（上から順に）:
1. 大学ではないドメイン（EXCLUDED_DOMAINS: 大学の連合・出願窓口・研究所・雑誌・同じ大学の別ドメイン）と、
   スポーツチームなど大学名を含む別サイト（NON_MAIN_SITE_WORDS）は除く
2. 大学の本体だけを残す。サブドメインは除く（www. は可）。例: athletics.concordia.edu は除く
3. 一覧ページの国が分かる情報源（SOURCE_COUNTRY）は、その国の大学ドメインだけを残す
   （UK *.ac.uk / AU *.edu.au / NZ *.ac.nz / JP *.ac.jp / CA *.ca / IE *.ie）
   国が分からない情報源は、大学用のドメイン（*.edu / *.ac.xx / *.edu.xx）だけを残す
4. 大学専用ではない国ドメイン（CA・IE）は、検索した大学名とドメインが一致するものだけを残す
   （名前の単語を含む、または頭文字で始まる。例: Carleton University → carleton.ca、
   University of British Columbia → ubc.ca）
"""
from __future__ import annotations

import collections
import re
from typing import Iterable, Optional
from urllib.parse import urlparse

# 情報源（一覧ページ）の URL の一部 → (国, その国の大学ドメインの形)
SOURCE_COUNTRY: dict[str, tuple[str, str]] = {
    "List_of_universities_in_the_United_Kingdom": ("UK", r"[a-z0-9-]+\.ac\.uk"),
    "gov.uk/check-university-award-degree": ("UK", r"[a-z0-9-]+\.ac\.uk"),
    "studyaustralia.gov.au": ("AU", r"[a-z0-9-]+\.edu\.au"),
    "studywithnewzealand.govt.nz": ("NZ", r"[a-z0-9-]+\.ac\.nz"),
    "hea.ie": ("IE", r"[a-z0-9-]+\.ie"),
    "List_of_universities_in_Canada": ("CA", r"[a-z0-9-]+\.ca"),
    "cicic.ca": ("CA", r"[a-z0-9-]+\.ca"),
    "mext.go.jp": ("JP", r"[a-z0-9-]+\.ac\.jp"),
}
# 国が分からない情報源で使う、大学用のドメインの形
ACADEMIC_DOMAIN = r"[a-z0-9-]+\.(edu|ac\.[a-z]{2}|edu\.[a-z]{2})"
# 大学専用ではない国ドメイン。大学名との一致も求める
NAME_MATCH_REQUIRED = {"CA", "IE"}

EXCLUDED_DOMAINS = {
    # 大学ではない団体（進学情報・大学の連合・出願窓口）
    "prospects.ac.uk", "russellgroup.ac.uk", "universities-scotland.ac.uk", "unialliance.ac.uk",
    "hedd.ac.uk", "ncuk.ac.uk", "studyinwales.ac.uk",
    "uac.edu.au", "vtac.edu.au", "universitiesaustralia.edu.au",
    # 研究所
    "crick.ac.uk", "wiserd.ac.uk",
    # 大学ランキングの雑誌
    "macleans.ca",
    # 同じ大学の別ドメイン（もう一方を残す）
    "bris.ac.uk", "worc.ac.uk", "wlv.ac.uk",
}

# 大学名を含んでいても大学の本体ではないサイト（スポーツチームなど）。ドメインの先頭のラベルに含まれていたら除く
NON_MAIN_SITE_WORDS = ("athletic", "sport", "thunderbird")
_STOP_WORDS = {"university", "of", "the", "college", "and", "institute", "school", "technology", "for", "in", "at",
               "saint", "st"}
_QUERY_SUFFIX = re.compile(r"\s+(official( site)?|公式)$")


def source_country(source_url: str) -> Optional[tuple[str, str]]:
    """情報源の URL から (国, その国の大学ドメインの形) を返す。分からなければ None。"""
    return next((v for k, v in SOURCE_COUNTRY.items() if k in (source_url or "")), None)


def bare_host(url: str) -> str:
    """URL のホストを小文字・www. なしで返す。"""
    return urlparse(url or "").netloc.lower().split(":")[0].removeprefix("www.")


def names_by_host(hits: Iterable[dict]) -> dict[str, set[str]]:
    """検索結果から {ホスト: そのホストが見つかった検索の大学名} を作る。"""
    names: dict[str, set[str]] = collections.defaultdict(set)
    for hit in hits or []:
        host = bare_host(str(hit.get("url", "")))
        name = _QUERY_SUFFIX.sub("", str(hit.get("query", ""))).strip()
        if host and name:
            names[host].add(name)
    return names


def _name_tokens(name: str) -> list[str]:
    return [t for t in re.findall(r"[a-z]+", name.lower()) if t not in _STOP_WORDS and len(t) >= 4]


def _initials(name: str) -> str:
    return "".join(w[0] for w in re.findall(r"[a-z]+", name.lower()) if w not in {"of", "the", "and", "de"})


def matches_university_name(host: str, names: Iterable[str]) -> bool:
    """ドメインの先頭のラベルが、大学名の単語を含むか、頭文字で始まるか。"""
    label = host.split(".")[0]
    for name in names:
        initials = _initials(name)
        if any(t in label for t in _name_tokens(name)) or (len(initials) >= 2 and label.startswith(initials)):
            return True
    return False


def judge_root(root_url: str, *, source_url: str, names: Iterable[str] = ()) -> tuple[bool, str]:
    """候補が大学の本体サイトなら (True, 国)、そうでなければ (False, 除外の理由) を返す。"""
    host = bare_host(root_url)
    if not host:
        return False, "no_host"
    if host in EXCLUDED_DOMAINS:
        return False, "excluded_domain"
    if any(w in host.split(".")[0] for w in NON_MAIN_SITE_WORDS):
        return False, "not_main_site"
    known = source_country(source_url)
    if known is None:
        if not re.fullmatch(ACADEMIC_DOMAIN, host):
            return False, "not_academic_domain_or_subdomain"
        return True, "unknown"
    country, pattern = known
    if not re.fullmatch(pattern, host):
        return False, "not_country_university_domain_or_subdomain"
    if country in NAME_MATCH_REQUIRED and not matches_university_name(host, names):
        return False, "name_mismatch"
    return True, country
