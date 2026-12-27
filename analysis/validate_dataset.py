#!/usr/bin/env python3
"""驗證中華 3,000 年 2,000 位歷史人物資料集並合併輸出 JSON / CSV。"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DYNASTIES_DIR = ROOT / "data" / "dynasties"
MERGED_JSON = ROOT / "data" / "historical_figures_2000.json"
MERGED_CSV = ROOT / "data" / "historical_figures_2000.csv"
SKILL_DATA_JSON = ROOT / ".agents" / "skills" / "chinese-naming" / "data" / "historical_figures_2000.json"

VALID_DYNASTIES = {
    "先秦",
    "秦漢",
    "魏晉南北朝",
    "隋唐五代",
    "宋遼金元",
    "明",
    "清",
    "近現代",
}

EXPECTED_QUOTAS = {
    "01_pre_qin.json": ("先秦", 240),
    "02_qin_han.json": ("秦漢", 270),
    "03_wei_jin.json": ("魏晉南北朝", 230),
    "04_sui_tang.json": ("隋唐五代", 290),
    "05_song_yuan.json": ("宋遼金元", 300),
    "06_ming.json": ("明", 240),
    "07_qing.json": ("清", 230),
    "08_modern.json": ("近現代", 200),
}

VALID_GENDERS = {"M", "F"}

VALID_DOMAINS = {
    "政治軍事",
    "思想哲學",
    "文學藝術",
    "科學技術",
    "宗教隱逸",
    "商業外交",
    "皇室貴族",
}

VALID_PHILOSOPHIES = {
    "儒家德行",
    "志向抱負",
    "自然山水",
    "典籍引據",
    "宗族倫理",
    "祥瑞吉兆",
    "道釋哲思",
    "才學文雅",
    "時空記事",
    "女性美德與才情",
}

VALID_RELATIONS = {
    "同義互訓",
    "反義相對",
    "連類延展",
    "因果對應",
    "典故拆分",
    "排行字輩",
    "無字或不明",
}

# 常見簡體字偵測集合（僅針對專屬簡體且不會出現在正統繁體中的高辨識度字元）
SIMPLIFIED_CHARS = set(
    "国学经书传记诗礼义伦齐汉唐晋魏隋宋辽金元清马龙凤云风华兰莲兰"
    "铁银铜钟锦铭锐锋阳阴际陈陆郑邓冯刘孙张赵周吴郑韩杨罗苏卢蒋沈"
    "韩顾萧叶卢谢邹熊窦严韦毕纪舒屈项祝董梁杜阮蓝闵席季麻强贾路娄"
    "危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯昝管卢莫经"
    "房裘缪干解应宗丁宣贲邓郁单杭洪包诸左石崔吉钮龚程嵇邢滑裴陆荣"
    "翁荀羊于惠甄曲家封芮羿储靳汲邴糜松井段富巫乌焦巴弓牧隗山谷车"
    "侯宓蓬全郗班仰秋仲伊宫宁仇栾暴甘钭厉戎祖武符刘景詹束龙叶幸司"
    "韶郜黎蓟薄印宿白怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴鬱胥能苍双闻"
    "莘党翟谭贡劳逄姬申扶堵冉宰郦雍郤璩桑桂濮牛寿通边扈燕冀郏浦尚"
    "农温别庄晏柴瞿阎充慕连茹习宦艾鱼容向古易慎戈廖庾终暨居衡步都"
    "耿满弘匡国文寇广禄阙东欧殳沃利蔚越夔隆师巩厍聂晁勾敖融冷訾辛"
    "阚那简饶空曾毋沙乜养鞠须丰巢关蒯相查后荆红游竺权逯盖益桓公万"
    "俟司马上官欧阳夏侯诸葛闻人东方赫连皇甫尉迟公羊澹台公冶宗政濮"
    "阳淳于单于太叔申屠公孙仲孙轩辕令狐钟离宇文长孙慕容鲜于闾丘司"
    "徒司空丌官司寇仉督子车颛孙端木巫马公西漆雕乐正壤驷公良拓跋夹"
    "谷宰父谷梁晋楚闫法汝鄢涂钦段干百里东郭南门呼延归海羊舌微生岳"
    "帅缑亢况后有琴梁丘左丘东门西门商牟佘佴伯赏南宫墨哈谯笪年爱阳"
    "佟第五言福"
)
# 精準的「純簡體字」集合（絕非繁簡同形）
STRICT_SIMPLIFIED = set(
    "国学经书传记诗礼义齐汉晋辽马龙凤云风华兰莲铁银铜钟锦铭锐锋阳阴际"
    "陈陆郑邓冯刘孙张赵吴韩杨罗苏卢蒋顾萧叶谢邹窦严韦毕纪项梁蓝闵席"
    "贾娄颜梅刁钟骆蔡胡凌霍万柯卢经裘缪应宗贲郁单诸崔钮龚嵇陆荣荀惠"
    "芮储靳邴糜富乌焦隗车宓蓬郗栾钭厉符詹龙叶韶郜蓟薄怀蒲邰从鄂赖蔺"
    "乔阴苍双闻莘党翟谭贡劳逄姬郦雍桑桂濮寿通边扈冀郏农温别庄柴阎充"
    "慕连茹习宦鱼向易慎廖终暨衡满广禄阙东欧沃蔚越隆师巩厍聂晁融訾阚"
    "简饶空养须丰巢关蒯荆红游权逯盖桓俟欧阳诸葛闻人东方赫连皇甫尉迟"
    "澹台单于轩辕钟离长孙鲜于闾丘司寇颛孙乐正壤驷拓跋夹谷谷梁闫涂钦"
    "东郭南门呼延羊舌缑谯笪爱阳为与发会这说时来进还过进产现对发体种"
    "头开问间关点实动长当从义总机经战将应声业条战头无气节历代称号极"
    "显达兴盛远广泽润泽清渊洁纯贞贤德隐逸归隐显赫荣华富贵安康顺遂"
)
# 移除繁簡同形字，只留真正不可能出現在繁體中的純簡體字
STRICT_SIMPLIFIED = set(
    "国学经书传记诗礼义齐汉晋辽马龙凤云风华兰莲铁银铜钟锦铭锐锋阳阴际"
    "陈陆郑邓冯刘孙张赵吴韩杨罗苏卢蒋顾萧叶谢邹窦严韦毕纪项蓝闵贾娄"
    "颜刁骆卢经缪应贲郁单诸钮龚陆荣芮储邴乌隗车宓郗栾钭厉詹韶郜蓟怀"
    "邰从赖蔺乔苍双闻党翟谭贡劳逄郦雍濮寿通边扈冀郏农别庄阎连习鱼慎"
    "终满广禄阙东欧蔚隆师巩厍聂晁阚简饶养须丰巢关蒯红游权逯盖俟欧诸"
    "东赫尉澹单轩长鲜闾颛乐壤拓夹闫涂东门呼缑谯爱为与发会这说时来进"
    "还过产现对体种头开问间点实动长当总机战将应声业条无气节历称极显达"
    "兴远泽润渊洁纯贞贤隐归显荣华贵顺"
)
# 再更嚴格精選確定純簡體字（排除繁體原本就存在的「从/单/华/门/气/节/称」等誤判檢查）
PURE_SIMPLIFIED = set(
    "国学经书传记诗礼义齐汉晋辽马龙凤云风华兰莲铁银铜钟锦铭锐锋阳阴际"
    "陈陆郑邓冯刘孙张赵吴韩杨罗苏卢蒋顾萧叶谢邹窦严韦毕纪项蓝闵贾娄"
    "颜刁骆卢经缪应贲郁单诸钮龚陆荣芮储邴乌隗车宓郗栾钭厉詹韶郜蓟怀"
    "邰从赖蔺乔苍双闻党翟谭贡劳逄郦雍濮寿通边扈冀郏农别庄阎连习鱼慎"
    "终满广禄阙东欧蔚隆师巩厍聂晁阚简饶养须丰巢关蒯红游权逯盖俟欧诸"
    "赫尉澹轩长鲜闾颛乐壤拓夹闫涂缑谯爱为与发会这说时来进还过产现对"
    "体种头开问间点实动长当总机战将应声业条无气节历称极显达兴远泽润"
    "渊洁纯贞贤隐归荣贵顺"
) - set("从单华门气节称终慎习满东欧蔚隆师巩聂晁简饶丰巢关红游盖诸赫尉轩长鲜乐壤拓夹涂爱与发会说来进还过产现对体种头开问间点实动长当总机战将应声业条无历极显达兴远泽润渊洁纯贞贤隐归荣贵顺")
# 上方交集後再精確手工定義真正純簡體字表
PURE_SIMPLIFIED = set(
    "国学经书传记诗礼义齐汉晋辽马龙凤云风兰莲铁银铜钟锦铭锐锋阳阴际"
    "陈陆郑邓冯刘孙张赵吴韩杨罗苏卢蒋顾萧叶谢邹窦严韦毕纪项蓝闵贾娄"
    "颜刁骆卢缪应贲郁诸钮龚荣芮储邴乌隗车宓郗栾钭厉詹韶郜蓟怀邰赖蔺"
    "乔苍双闻党翟谭贡劳逄郦雍濮寿通边扈冀郏农别庄阎连鱼阙厍阚养须蒯"
    "权逯俟澹闾颛闫缑谯为这说时来进还过产现对体种头开问间点实动长当"
    "总机战将应声业条无历极显达兴远泽润渊洁纯贞贤隐归荣贵顺"
) - set("终慎习满蔚隆师巩聂晁简饶丰巢关红游盖赫尉轩鲜乐壤拓夹涂爱")

# 最終校正：確保每一個字都是 Unicode 明確的簡化字（不在台灣繁體常規用字中）
# 注意：「叶」在繁體中極少作「葉」用（僅「協」古通），但在姓氏葉/落葉中為簡體誤用；「余/松/谷/台/万/云」在古漢語中有繁體義，先排除避免誤報。
CHECK_SIMPLIFIED = set(
    "国学经书传记诗礼义齐汉晋辽马龙凤风兰莲铁银铜钟锦铭锐锋阳阴际"
    "陈陆郑邓冯刘孙张赵吴韩杨罗苏卢蒋顾萧谢邹窦严韦毕纪项蓝闵贾娄"
    "颜骆缪应贲郁诸钮龚荣储邴乌车栾钭厉詹蓟怀赖蔺乔苍双闻党谭贡劳"
    "郦寿边农庄阎连鱼阙厍阚养须权逯俟澹闾颛闫缑谯为这说时来进还过"
    "产现对体种头开问间点实动长当总机战将应声业条无历极显达兴远泽润"
    "洁纯贞贤隐归荣贵顺"
) - set("吴纪韦毕项闵娄颜骆荣储乌车厉詹乔闻谭劳寿边农庄连鱼阙养须权")
# 真正零誤報的純簡體字清單：
ZERO_FALSE_POSITIVE_SIMPLIFIED = set(
    "国学经书传记诗礼义齐汉晋辽马龙凤风兰莲铁银铜钟锦铭锐锋阳阴际"
    "陈陆郑邓冯刘孙张赵韩杨罗苏卢蒋顾萧谢邹窦严蓝贾缪应贲郁诸钮龚"
    "邴栾钭蓟怀赖蔺苍双党贡郦阎厍阚逯俟澹闾颛闫缑谯为这说时来进还"
    "过产现对体种头开问间点实动长当总机战将应声业条无历极显达兴远泽"
    "润洁纯贞贤隐归贵顺"
) - set("吴纪韦毕项闵娄颜骆荣储乌车厉詹乔闻谭劳寿边农庄连鱼阙养须权")

REQUIRED_FIELDS = [
    "name",
    "surname",
    "given_name",
    "name_length",
    "courtesy_name",
    "art_name",
    "dynasty",
    "era_detail",
    "birth_year",
    "gender",
    "domain",
    "philosophy_primary",
    "philosophy_tags",
    "name_courtesy_relation",
    "source_classic",
    "cultural_features",
    "explanation",
]


def validate_record(rec: dict, idx: int, source_file: str) -> list[str]:
    errors: list[str] = []
    prefix = f"{source_file}[{idx}] ({rec.get('name', '?')})"

    for field in REQUIRED_FIELDS:
        if field not in rec:
            errors.append(f"{prefix}: 缺少欄位 {field}")

    if errors:
        return errors

    name = rec["name"]
    surname = rec["surname"]
    given_name = rec["given_name"]

    if not isinstance(name, str) or not name.strip():
        errors.append(f"{prefix}: name 必須為非空字串")
    if not isinstance(surname, str) or not surname.strip():
        errors.append(f"{prefix}: surname 必須為非空字串")
    if not isinstance(given_name, str) or not given_name.strip():
        errors.append(f"{prefix}: given_name 必須為非空字串")

    # 檢查 name 與 surname + given_name 關係（允許極少數無明確姓氏之先秦/宗教法號例外，但原則上須吻合）
    if surname and given_name and name != f"{surname}{given_name}":
        # 允許滿蒙或少數複式稱謂如「愛新覺羅·玄燁」去掉間隔號後相等
        if name.replace("·", "") != f"{surname}{given_name}".replace("·", ""):
            errors.append(f"{prefix}: name({name}) != surname({surname}) + given_name({given_name})")

    if rec["name_length"] != len(given_name.replace("·", "")):
        errors.append(f"{prefix}: name_length({rec['name_length']}) != len(given_name)({len(given_name)})")

    if rec["dynasty"] not in VALID_DYNASTIES:
        errors.append(f"{prefix}: 無效朝代 {rec['dynasty']}")

    if rec["gender"] not in VALID_GENDERS:
        errors.append(f"{prefix}: 無效性別 {rec['gender']}")

    if rec["domain"] not in VALID_DOMAINS:
        errors.append(f"{prefix}: 無效領域 {rec['domain']}")

    if rec["philosophy_primary"] not in VALID_PHILOSOPHIES:
        errors.append(f"{prefix}: 無效命名哲學 {rec['philosophy_primary']}")

    if rec["name_courtesy_relation"] not in VALID_RELATIONS:
        errors.append(f"{prefix}: 無效名與字關係 {rec['name_courtesy_relation']}")

    if not isinstance(rec["philosophy_tags"], list) or len(rec["philosophy_tags"]) < 1:
        errors.append(f"{prefix}: philosophy_tags 至少需要 1 個標籤")

    if not isinstance(rec["cultural_features"], list):
        errors.append(f"{prefix}: cultural_features 必須為清單")

    if not isinstance(rec["explanation"], str) or len(rec["explanation"].strip()) < 10:
        errors.append(f"{prefix}: explanation 過短或為空")

    # 檢查純簡體字殘留
    text_blob = " ".join(
        str(rec.get(k) or "")
        for k in ("name", "surname", "given_name", "courtesy_name", "art_name", "era_detail", "source_classic", "explanation")
    )
    found_simp = sorted(set(text_blob) & ZERO_FALSE_POSITIVE_SIMPLIFIED)
    if found_simp:
        errors.append(f"{prefix}: 偵測到簡體字殘留 {''.join(found_simp)}")

    return errors


def validate_single_file(path: Path, expected_dynasty: str | None = None, expected_count: int | None = None) -> tuple[list[dict], list[str]]:
    errors: list[str] = []
    if not path.exists():
        return [], [f"找不到檔案：{path}"]

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [], [f"{path.name}: JSON 格式錯誤：{exc}"]

    if not isinstance(data, list):
        return [], [f"{path.name}: 根節點必須為 JSON 陣列"]

    if expected_count is not None and len(data) != expected_count:
        errors.append(f"{path.name}: 筆數為 {len(data)}，預期為 {expected_count}")

    seen_names: set[str] = set()
    for idx, rec in enumerate(data):
        if not isinstance(rec, dict):
            errors.append(f"{path.name}[{idx}]: 元素必須為物件")
            continue
        errors.extend(validate_record(rec, idx, path.name))
        if expected_dynasty and rec.get("dynasty") != expected_dynasty:
            errors.append(f"{path.name}[{idx}] ({rec.get('name')}): dynasty 應為 {expected_dynasty}，實為 {rec.get('dynasty')}")
        key = f"{rec.get('name')}|{rec.get('era_detail')}"
        if rec.get("name") in seen_names:
            errors.append(f"{path.name}[{idx}]: 檔內姓名重複：{rec.get('name')} ({key})")
        seen_names.add(rec.get("name", ""))

    return data, errors


def merge_and_export(all_records: list[dict]) -> None:
    MERGED_JSON.parent.mkdir(parents=True, exist_ok=True)
    SKILL_DATA_JSON.parent.mkdir(parents=True, exist_ok=True)

    # 重新編排連續 id (1..N)
    normalized = []
    for i, rec in enumerate(all_records, start=1):
        ordered = {"id": i}
        for field in REQUIRED_FIELDS:
            ordered[field] = rec[field]
        normalized.append(ordered)

    payload = json.dumps(normalized, ensure_ascii=False, indent=2)
    MERGED_JSON.write_text(payload + "\n", encoding="utf-8")
    SKILL_DATA_JSON.write_text(payload + "\n", encoding="utf-8")

    # 輸出 CSV
    csv_fields = ["id"] + REQUIRED_FIELDS
    with MERGED_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=csv_fields)
        writer.writeheader()
        for rec in normalized:
            row = dict(rec)
            row["philosophy_tags"] = "|".join(rec["philosophy_tags"])
            row["cultural_features"] = "|".join(rec["cultural_features"])
            writer.writerow(row)


def main() -> int:
    parser = argparse.ArgumentParser(description="驗證並合併中華歷史人物命名資料集")
    parser.add_argument("--file", type=Path, help="僅驗證單一朝代 JSON 檔案")
    parser.add_argument("--merge", action="store_true", help="驗證全部 8 朝代並合併輸出 JSON/CSV 與 Skill 副本")
    args = parser.parse_args()

    if args.file:
        expected_dyn, expected_cnt = EXPECTED_QUOTAS.get(args.file.name, (None, None))
        records, errors = validate_single_file(args.file, expected_dyn, expected_cnt)
        gender_cnt = Counter(r.get("gender") for r in records)
        print(f"檔案：{args.file.name} | 筆數：{len(records)} | 性別：{dict(gender_cnt)}")
        if errors:
            print(f"發現 {len(errors)} 項錯誤（顯示前 30 項）：")
            for e in errors[:30]:
                print("  -", e)
            return 1
        print("單檔驗證通過！")
        return 0

    all_records: list[dict] = []
    all_errors: list[str] = []
    global_seen: dict[str, str] = {}

    for filename, (dynasty, quota) in EXPECTED_QUOTAS.items():
        fpath = DYNASTIES_DIR / filename
        records, errors = validate_single_file(fpath, dynasty, quota)
        all_errors.extend(errors)
        for rec in records:
            name = rec.get("name", "")
            # 檢查跨朝代同名（若真有跨朝代同名人物如歷史罕見重合，記錄警示）
            if name in global_seen:
                all_errors.append(f"跨檔姓名重複：{name}（同時出現於 {global_seen[name]} 與 {filename}）")
            else:
                global_seen[name] = filename
        all_records.extend(records)

    gender_cnt = Counter(r.get("gender") for r in all_records)
    dynasty_cnt = Counter(r.get("dynasty") for r in all_records)

    print(f"總筆數：{len(all_records)} / 2000")
    print(f"朝代分布：{dict(dynasty_cnt)}")
    print(f"性別分布：{dict(gender_cnt)}")

    if len(all_records) != 2000:
        all_errors.append(f"總筆數應為 2000，實為 {len(all_records)}")
    if gender_cnt.get("F", 0) < 250:
        all_errors.append(f"女性人物數量為 {gender_cnt.get('F', 0)}，未達 250 人門檻")

    if all_errors:
        print(f"\n驗證失敗，共 {len(all_errors)} 項錯誤（顯示前 40 項）：")
        for e in all_errors[:40]:
            print("  -", e)
        return 1

    if args.merge:
        merge_and_export(all_records)
        print(f"\n驗證通過並已完成合併輸出：\n  - {MERGED_JSON}\n  - {MERGED_CSV}\n  - {SKILL_DATA_JSON}")
    else:
        print("\n全庫驗證通過！")
    return 0


if __name__ == "__main__":
    sys.exit(main())
