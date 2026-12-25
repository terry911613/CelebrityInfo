#!/usr/bin/env python3
"""
從 Wikidata 產生名人生日資料 (birthdays.json)。

用法:
    python3 -m venv .venv && .venv/bin/pip install -r scripts/requirements.txt
    .venv/bin/python scripts/build_data.py

資料來源:Wikidata (CC0)。知名度以 Wikipedia 各語言條目數 (sitelinks) 估算。
人工修正請寫在 overrides.json(會覆蓋/移除自動產生的資料)。
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone

import opencc

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, ".cache")
ENDPOINT = "https://query.wikidata.org/sparql"
UA = "CelebrityBirthdayDataBuilder/1.0 (https://github.com/terry911613/CelebrityInfo)"

# (篩選代碼, Wikidata 國籍 QID 列表, 最低 sitelinks 門檻, 每日上限)
TARGETS = [
    ("TW", ["Q865"], 2, 30),
    ("JP", ["Q17"], 12, 25),
    ("KR", ["Q884"], 6, 25),
    ("US", ["Q30"], 35, 25),
]
# 其他國家:只放全球知名人物(放在「全部」)
OTHERS = [
    ("Q148", 25),   # 中國
    ("Q8646", 4),   # 香港
    ("Q14773", 4),  # 澳門
    ("Q145", 40),   # 英國
    ("Q142", 50),   # 法國
    ("Q183", 50),   # 德國
    ("Q38", 50),    # 義大利
    ("Q29", 50),    # 西班牙
    ("Q16", 40),    # 加拿大
    ("Q408", 40),   # 澳洲
    ("Q334", 15),   # 新加坡
    ("Q833", 15),   # 馬來西亞
    ("Q869", 20),   # 泰國
    ("Q159", 60),   # 俄羅斯
    ("Q155", 50),   # 巴西
    ("Q414", 50),   # 阿根廷
    ("Q668", 50),   # 印度
    ("Q31", 50),    # 比利時
    ("Q55", 50),    # 荷蘭
    ("Q39", 50),    # 瑞士
    ("Q34", 50),    # 瑞典
    ("Q96", 50),    # 墨西哥
    ("Q36", 50),    # 波蘭
    ("Q40", 50),    # 奧地利
    ("Q27", 40),    # 愛爾蘭
    ("Q664", 40),   # 紐西蘭
    ("Q928", 30),   # 菲律賓
    ("Q881", 30),   # 越南
    ("Q252", 30),   # 印尼
]
OTHERS_CAP = 20
MIN_YEAR = 1800

CODE_NAMES = {"TW": "台灣", "JP": "日本", "KR": "韓國", "US": "美國"}
CODE_PRIORITY = ["TW", "JP", "KR", "US"]

s2tw = opencc.OpenCC("s2tw")
s2twp = opencc.OpenCC("s2twp")



def sparql(query, tag):
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, tag + ".json")
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    data = urllib.parse.urlencode({"query": query}).encode()
    for attempt in range(6):
        try:
            req = urllib.request.Request(ENDPOINT, data=data, headers={
                "User-Agent": UA,
                "Accept": "application/sparql-results+json",
                "Content-Type": "application/x-www-form-urlencoded",
            })
            with urllib.request.urlopen(req, timeout=180) as r:
                rows = json.load(r)["results"]["bindings"]
            with open(path, "w") as f:
                json.dump(rows, f)
            time.sleep(1)
            return rows
        except Exception as e:  # noqa: BLE001
            wait = 10 * (attempt + 1)
            print(f"  [{tag}] 失敗 ({e}),{wait} 秒後重試", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"查詢失敗:{tag}")


def qid(uri):
    return uri.rsplit("/", 1)[-1]


def fetch_candidates(country_qid, threshold):
    # 先只取名單與 sitelinks(輕量查詢),再分批取生日,避免大國查詢逾時
    q = f"""
    SELECT ?p ?s WHERE {{
      ?p wdt:P27 wd:{country_qid}; wikibase:sitelinks ?s.
      FILTER(?s >= {threshold})
      ?p wdt:P31 wd:Q5.
    }}"""
    base = sparql(q, f"list_{country_qid}_{threshold}")
    sl = {qid(r["p"]["value"]): r["s"]["value"] for r in base}
    rows = []
    for i, batch in enumerate(chunks(sorted(sl), 400)):
        values = " ".join(f"wd:{x}" for x in batch)
        q = f"""
        SELECT ?p ?dob ?dod WHERE {{
          VALUES ?p {{ {values} }}
          ?p p:P569/psv:P569 [wikibase:timeValue ?dob; wikibase:timePrecision 11].
          OPTIONAL {{ ?p wdt:P570 ?dod. }}
        }}"""
        for r in sparql(q, f"dob_{country_qid}_{threshold}_{i}"):
            r["s"] = {"value": sl[qid(r["p"]["value"])]}
            rows.append(r)
    out = {}
    for r in rows:
        pid = qid(r["p"]["value"])
        dob = r["dob"]["value"]
        if dob.startswith("-"):
            continue
        try:
            y, m, d = int(dob[0:4]), int(dob[5:7]), int(dob[8:10])
        except ValueError:
            continue
        if y < MIN_YEAR or m == 0 or d == 0:
            continue
        dod = None
        if "dod" in r and not r["dod"]["value"].startswith("-"):
            try:
                dod = int(r["dod"]["value"][0:4])
            except ValueError:
                pass
        if pid in out:
            # 多個生日值時保留第一個
            if dod and not out[pid]["dy"]:
                out[pid]["dy"] = dod
            continue
        out[pid] = {"id": pid, "s": int(r["s"]["value"]), "y": y, "m": m, "d": d, "dy": dod}
    return out


def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


LABEL_LANGS = ["zh-tw", "zh-hant", "zh-hk", "zh-mo", "zh", "zh-hans", "zh-cn", "zh-sg", "ja", "en", "ko"]


def fetch_labels(ids):
    labels = defaultdict(dict)
    langs = ",".join(f'"{l}"' for l in LABEL_LANGS)
    for i, batch in enumerate(chunks(sorted(ids), 300)):
        values = " ".join(f"wd:{x}" for x in batch)
        q = f"""
        SELECT ?p ?l WHERE {{
          VALUES ?p {{ {values} }}
          ?p rdfs:label ?l. FILTER(LANG(?l) IN ({langs}))
        }}"""
        for r in sparql(q, f"labels_{len(ids)}_{i}"):
            labels[qid(r["p"]["value"])][r["l"]["xml:lang"]] = r["l"]["value"]
    return labels


def fetch_occupations(ids):
    occ = defaultdict(list)
    for i, batch in enumerate(chunks(sorted(ids), 300)):
        values = " ".join(f"wd:{x}" for x in batch)
        q = f"SELECT ?p ?o WHERE {{ VALUES ?p {{ {values} }} ?p wdt:P106 ?o. }}"
        for r in sparql(q, f"occ_{len(ids)}_{i}"):
            occ[qid(r["p"]["value"])].append(qid(r["o"]["value"]))
    return occ


def fetch_countries(ids):
    c = defaultdict(list)
    for i, batch in enumerate(chunks(sorted(ids), 300)):
        values = " ".join(f"wd:{x}" for x in batch)
        q = f"SELECT ?p ?c WHERE {{ VALUES ?p {{ {values} }} ?p wdt:P27 ?c. }}"
        for r in sparql(q, f"ctry_{len(ids)}_{i}"):
            c[qid(r["p"]["value"])].append(qid(r["c"]["value"]))
    return c


def entity_zh_labels(ids, tag):
    """取得職業、國家等實體的繁中標籤。"""
    out = {}
    langs = '"zh-tw","zh-hant","zh-hk","zh","zh-hans","zh-cn"'
    for i, batch in enumerate(chunks(sorted(ids), 300)):
        values = " ".join(f"wd:{x}" for x in batch)
        q = f"""
        SELECT ?e ?l WHERE {{
          VALUES ?e {{ {values} }}
          ?e rdfs:label ?l. FILTER(LANG(?l) IN ({langs}))
        }}"""
        tmp = defaultdict(dict)
        for r in sparql(q, f"{tag}_{len(ids)}_{i}"):
            tmp[qid(r["e"]["value"])][r["l"]["xml:lang"]] = r["l"]["value"]
        for e, ls in tmp.items():
            out[e] = pick_zh(ls, phrase=True)
    return out


def pick_zh(ls, phrase=False):
    conv = s2twp if phrase else s2tw
    for lang in ("zh-tw", "zh-hant"):
        if lang in ls:
            return ls[lang]
    for lang in ("zh-hk", "zh-mo"):
        if lang in ls:
            return ls[lang]
    for lang in ("zh", "zh-hans", "zh-cn", "zh-sg"):
        if lang in ls:
            return conv.convert(ls[lang])
    return None


def pick_name(ls, primary):
    zh = pick_zh(ls)
    if zh:
        return zh
    if primary == "JP" and "ja" in ls:
        return ls["ja"]
    return ls.get("en") or ls.get("ja") or ls.get("ko")


# 職業名稱的人工修正(Wikidata 標籤有時太學術或不符台灣用語)
OCC_FIX = {
    "電視演員": "演員", "電影演員": "演員", "舞台演員": "演員", "配音演員": "聲優",
    "聲優": "聲優", "歌手": "歌手", "創作歌手": "創作歌手", "藝人": "藝人",
    "政治人物": "政治人物", "政治家": "政治人物", "足球運動員": "足球員",
    "籃球運動員": "籃球員", "棒球運動員": "棒球員", "網球運動員": "網球選手",
    "模特兒": "模特兒", "時裝模特兒": "模特兒", "偶像": "偶像",
    "唱片藝術家": "歌手", "錄音藝術家": "歌手", "流行歌手": "歌手",
    "電影導演": "導演", "電視主持人": "主持人", "節目主持人": "主持人",
    "作曲家": "作曲家", "詞曲作家": "詞曲創作者", "詞曲作者": "詞曲創作者",
    "漫畫家": "漫畫家", "小說家": "小說家", "作家": "作家",
    "企業家": "企業家", "商人": "商人", "演員": "演員",
}
# 太籠統、不顯示的職業
OCC_SKIP = {"人", "人類", "藝術家", "表演者", "表演藝術家", "演藝人員", "學生"}
# 不適合出現在「同一天生日」App 的人物(犯罪者、色情產業等),依職業 QID 排除
EXCLUDE_OCC = {
    "Q484188", "Q931260", "Q1154323", "Q15883433", "Q2159907", "Q5659979",   # 殺人犯/罪犯
    "Q22962951", "Q26267537", "Q12414919", "Q11075015", "Q55983771",         # 強姦犯/恐怖分子/戰犯/刺客
    "Q10591707", "Q10384029", "Q2543769",                                    # 詐騙/毒販
    "Q488111", "Q1079215", "Q8380347", "Q10846391", "Q17456089", "Q17456111",  # 色情產業
    "Q109357238", "Q135004907", "Q3286043", "Q852857", "Q14915751",
}
# 知名度加權:讓台灣使用者較熟悉的人物排前面
BOOST = {"TW": 2.5, "JP": 1.6, "KR": 1.6, "US": 1.0}
OTHER_BOOST = {"香港": 2.0, "澳門": 2.0, "中國": 1.3, "新加坡": 1.3, "馬來西亞": 1.3}
OTHER_DEFAULT_BOOST = 0.8
# 足球員等條目常由機器人大量建立,sitelinks 偏高,降低權重
SPORTS_JOBS = {"足球員", "足球領隊"}
SPORTS_PENALTY = 0.6
# 職業顯示優先順序(其餘依出現頻率)
OCC_FIRST = ["政治人物"]


def main():
    people = {}
    tags = defaultdict(set)
    for code, qids, threshold, _ in TARGETS:
        for c in qids:
            print(f"取得 {code} ({c}) 候選名單…")
            for pid, p in fetch_candidates(c, threshold).items():
                people.setdefault(pid, p)
                tags[pid].add(code)
    for c, threshold in OTHERS:
        print(f"取得其他國家 {c} 候選名單…")
        for pid, p in fetch_candidates(c, threshold).items():
            people.setdefault(pid, p)
            tags[pid]  # noqa: B018 (確保存在)

    # 先依每日上限裁切,減少後續查詢量
    by_day = defaultdict(list)
    for pid, p in people.items():
        by_day[(p["m"], p["d"])].append(p)
    keep = set()
    caps = {code: cap for code, _, _, cap in TARGETS}
    for day, ps in by_day.items():
        ps.sort(key=lambda p: -p["s"])
        for code in caps:
            for p in [p for p in ps if code in tags[p["id"]]][: caps[code] + 10]:
                keep.add(p["id"])
        for p in [p for p in ps if not tags[p["id"]]][: OTHERS_CAP + 10]:
            keep.add(p["id"])
    ids = sorted(keep)
    print(f"共 {len(ids)} 位候選,取得名稱/職業/國籍…")

    labels = fetch_labels(ids)
    occs = fetch_occupations(ids)
    ctrs = fetch_countries(ids)
    occ_ids = {o for v in occs.values() for o in v}
    ctr_ids = {c for v in ctrs.values() for c in v}
    occ_names = entity_zh_labels(occ_ids, "occlabel")
    ctr_names = entity_zh_labels(ctr_ids, "ctrlabel")
    ctr_names.update({"Q865": "台灣", "Q17": "日本", "Q884": "韓國", "Q30": "美國",
                      "Q148": "中國", "Q8646": "香港", "Q14773": "澳門", "Q145": "英國",
                      "Q13426199": "中華民國", "Q15180": "蘇聯", "Q174193": "英國",
                      "Q161885": "英國", "Q43287": "德國", "Q713750": "西德", "Q16957": "東德",
                      "Q34266": "俄羅斯", "Q188712": "日本", "Q423": "北韓"})

    occ_freq = Counter()
    for pid in ids:
        for o in set(occs.get(pid, [])):
            occ_freq[o] += 1

    def occ_label(o):
        n = occ_names.get(o)
        if not n:
            return None
        n = OCC_FIX.get(n, n)
        return None if n in OCC_SKIP else n

    overrides_path = os.path.join(ROOT, "overrides.json")
    overrides = {"remove": [], "edit": {}}
    if os.path.exists(overrides_path):
        with open(overrides_path) as f:
            overrides.update(json.load(f))
    removed = set(overrides.get("remove", []))

    records = []
    for pid in ids:
        if pid in removed or EXCLUDE_OCC & set(occs.get(pid, [])):
            continue
        p = people[pid]
        t = [c for c in CODE_PRIORITY if c in tags[pid]]
        primary = t[0] if t else None
        name = pick_name(labels.get(pid, {}), primary)
        if not name:
            continue
        en = labels.get(pid, {}).get("en")
        if primary:
            nat = CODE_NAMES[primary]
        else:
            cs = [ctr_names.get(c) for c in ctrs.get(pid, []) if ctr_names.get(c)]
            nat = cs[0] if cs else "其他"
        # 職業:依資料集中出現頻率排序,取前 2 個不重複的名稱
        jobs = []
        for o in sorted(set(occs.get(pid, [])), key=lambda o: (occ_label(o) not in OCC_FIRST, -occ_freq[o])):
            n = occ_label(o)
            if n and n not in jobs:
                jobs.append(n)
            if len(jobs) == 2:
                break
        rec = {
            "id": pid, "name": name, "m": p["m"], "d": p["d"], "y": p["y"],
            "nat": nat, "tags": t, "jobs": jobs,
            "rank": round(p["s"] * (BOOST[primary] if primary else OTHER_BOOST.get(nat, OTHER_DEFAULT_BOOST))
                          * (SPORTS_PENALTY if SPORTS_JOBS & set(jobs) else 1)),
        }
        if en and en != name:
            rec["en"] = en
        if p["dy"]:
            rec["dy"] = p["dy"]
        rec.update(overrides.get("edit", {}).get(pid, {}))
        records.append(rec)

    # 套用每日上限並排序
    final = []
    by_day = defaultdict(list)
    for r in records:
        by_day[(r["m"], r["d"])].append(r)
    for day, rs in by_day.items():
        rs.sort(key=lambda r: -r["rank"])
        chosen = {}
        for code, cap in caps.items():
            for r in [r for r in rs if code in r["tags"]][:cap]:
                chosen[r["id"]] = r
        for r in [r for r in rs if not r["tags"]][:OTHERS_CAP]:
            chosen[r["id"]] = r
        final.extend(sorted(chosen.values(), key=lambda r: -r["rank"]))
    final.sort(key=lambda r: (r["m"], r["d"], -r["rank"]))

    version = int(datetime.now(timezone.utc).strftime("%Y%m%d%H"))
    out = {
        "version": version,
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "source": "Wikidata (CC0)",
        "people": final,
    }
    with open(os.path.join(ROOT, "birthdays.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    with open(os.path.join(ROOT, "meta.json"), "w", encoding="utf-8") as f:
        json.dump({"version": version, "updated": out["updated"], "count": len(final)}, f)
    days = Counter((r["m"], r["d"]) for r in final)
    print(f"完成:{len(final)} 位,{len(days)} 天,每日最少 {min(days.values())} 位")


if __name__ == "__main__":
    main()
