import json
import os
import re
import sys
import urllib.parse
import urllib.request

API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
CHANNEL_HANDLE = "@sanpiryoron"
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "recipes.json")
SHORTS_MAX_SECONDS = 185

TAG_KEYWORDS = [
    "鶏もも", "鶏むね", "手羽", "ささみ", "豚バラ", "豚ロース", "豚薄切り", "豚肉", "牛肉", "ひき肉",
    "ブリ", "鮭", "サバ", "アジ", "イワシ", "タラ", "牡蠣", "エビ", "イカ", "タコ", "アサリ",
    "ナス", "小松菜", "キャベツ", "大根", "白菜", "玉ねぎ", "長ねぎ", "ピーマン", "トマト",
    "じゃがいも", "にんじん", "ごぼう", "れんこん", "きのこ", "しめじ", "しいたけ",
    "豆腐", "厚揚げ", "油揚げ", "卵", "生姜", "ニンニク", "ご飯", "うどん", "そば"
]

CIRCLED_MAP = {c: i + 1 for i, c in enumerate("①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳")}
STEP_PREFIX_RE = re.compile(r"^(?:([①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳])|(\d+)[\.．\)）])([ \t　]*)(.*)$")
REF_PARTICLE_RE = re.compile(r"^[のとをにへがはもや、,・〜～]")
ING_HEADER_RE = re.compile(r"(?:【\s*材料\s*】|\[\s*材料\s*\]|＜\s*材料\s*＞|<\s*材料\s*>|■\s*材料|◆\s*材料)")
STEP_HEADER_RE = re.compile(r"(?:【\s*作り方\s*】|\[\s*作り方\s*\]|＜\s*作り方\s*>|<\s*作り方\s*>|■\s*作り方|◆\s*作り方)")


def match_new_step(line: str, expected_next: int) -> tuple[int, str] | None:
    """Return (step_num, body_text) only when line genuinely starts a new step."""
    m = STEP_PREFIX_RE.match(line)
    if not m:
        return None
    circled, digits, space, rest = m.groups()
    num = CIRCLED_MAP[circled] if circled else int(digits)

    # If immediately followed by a Japanese particle/punctuation (e.g. "②の肉を", "①と②を"),
    # it is a back-reference inside a wrapped sentence, not a new step header.
    if not space and REF_PARTICLE_RE.match(rest):
        return None

    # Once steps have started, avoid splitting on a smaller/repeated number (e.g. wrapped "① キャベツ...")
    if expected_next > 1 and num < expected_next:
        return None

    return num, rest.strip()


def api_get(endpoint: str, params: dict) -> dict:
    params["key"] = API_KEY
    url = f"https://www.googleapis.com/youtube/v3/{endpoint}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_uploads_playlist_id(handle: str) -> str:
    data = api_get("channels", {"part": "contentDetails", "forHandle": handle})
    items = data.get("items", [])
    if not items:
        raise RuntimeError(f"Channel not found for handle: {handle}")
    return items[0]["contentDetails"]["relatedPlaylists"]["uploads"]


def get_all_video_ids(playlist_id: str) -> list[str]:
    video_ids = []
    page_token = ""
    while True:
        params = {"part": "contentDetails", "playlistId": playlist_id, "maxResults": 50}
        if page_token:
            params["pageToken"] = page_token
        data = api_get("playlistItems", params)
        for item in data.get("items", []):
            vid = item.get("contentDetails", {}).get("videoId")
            if vid:
                video_ids.append(vid)
        page_token = data.get("nextPageToken", "")
        if not page_token:
            break
    return video_ids


def get_videos_details(video_ids: list[str]) -> list[dict]:
    videos = []
    for i in range(0, len(video_ids), 50):
        batch = video_ids[i:i + 50]
        data = api_get("videos", {"part": "snippet,contentDetails", "id": ",".join(batch)})
        videos.extend(data.get("items", []))
    return videos


def iso_duration_to_seconds(iso: str) -> int:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    h, mn, s = int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3) or 0)
    return h * 3600 + mn * 60 + s


def iso_duration_to_mmss(iso: str) -> str:
    total = iso_duration_to_seconds(iso)
    if total <= 0:
        return ""
    h, rem = divmod(total, 3600)
    mn, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{mn:02d}:{s:02d}"
    return f"{mn}:{s:02d}"


def is_shorts_video(title: str, desc: str, duration_sec: int) -> bool:
    if 0 < duration_sec <= SHORTS_MAX_SECONDS:
        return True
    combined = f"{title} {desc}".lower()
    if "#shorts" in combined or "#ショート" in combined:
        return True
    return False


def normalize_recipe_key(name: str) -> str:
    s = re.sub(r"[【】\[\]「」『』()（）\s　・!！?？~〜\-ー]", "", name or "")
    return s.lower()


def infer_category(title: str, desc: str) -> str:
    text = f"{title} {desc}"
    if any(k in text for k in ["炊き込み", "ご飯", "めし", "丼", "鍋", "汁", "スープ", "うどん", "そば", "ラーメン", "チャーハン"]):
        return "ご飯・鍋"
    if any(k in text for k in ["ブリ", "鮭", "サバ", "アジ", "イワシ", "タラ", "牡蠣", "エビ", "イカ", "タコ", "アサリ", "魚", "刺身"]):
        return "魚介"
    if any(k in text for k in ["鶏", "豚", "牛", "ひき肉", "ミンチ", "唐揚げ", "照り焼き", "生姜焼き", "ハンバーグ", "角煮", "かつ"]):
        return "肉・主菜"
    return "野菜・副菜"


def extract_tags(text: str) -> list[str]:
    found = [kw for kw in TAG_KEYWORDS if kw in text]
    return found[:6]


def parse_recipe_description(title: str, desc: str) -> dict | None:
    if not desc:
        return None
    m_ing_hdr = ING_HEADER_RE.search(desc)
    if not m_ing_hdr:
        return None

    servings = "2〜3人前"
    recipe_title = title
    m_header = re.search(r"[■▪▪️]\s*([^\n]+)", desc)
    if m_header:
        header_line = m_header.group(1).strip()
        if not header_line.startswith("材料") and not header_line.startswith("作り方"):
            m_serv = re.search(r"[（(]([^）)]+人前[^）)]*)[）)]", header_line)
            if m_serv:
                servings = m_serv.group(1).strip()
                recipe_title = re.sub(r"[（(][^）)]+[）)]", "", header_line).strip() or title
            else:
                recipe_title = header_line

    after_ing = desc[m_ing_hdr.end():]
    lines = after_ing.splitlines()

    ing_lines = []
    step_lines = []
    in_steps = False

    for raw_line in lines:
        line = raw_line.strip()
        if not in_steps:
            if STEP_HEADER_RE.match(line):
                in_steps = True
                continue
            if match_new_step(line, 1) is not None:
                in_steps = True
                step_lines.append(line)
                continue
            if line.startswith("【賛否両論") or line.startswith("http") or line.startswith("#"):
                break
            if line:
                ing_lines.append(line)
        else:
            if not line or line.startswith("【") or line.startswith("[賛否") or line.startswith("http") or line.startswith("#"):
                if step_lines:
                    break
                continue
            step_lines.append(line)

    ingredients_groups = []
    base_items = []
    for line in ing_lines:
        m_grp = re.match(r"^([A-ZＡ-Ｚ](?:[　\s]*※[^（(]*)?)[（(](.+)[）)]$", line)
        if m_grp:
            grp_name = f"合わせ調味料 {m_grp.group(1).strip()}"
            items = [x.strip() for x in re.split(r"[、,]", m_grp.group(2)) if x.strip()]
            if items:
                ingredients_groups.append({"group": grp_name, "items": items})
        else:
            for item in re.split(r"[、,]", line):
                item = item.strip()
                if item:
                    base_items.append(item)

    if base_items:
        ingredients_groups.insert(0, {"group": "基本の材料", "items": base_items})

    steps = []
    current_step = ""
    last_step_num = 0
    for line in step_lines:
        matched = match_new_step(line, last_step_num + 1)
        if matched is not None:
            if current_step:
                steps.append(current_step)
            last_step_num, current_step = matched
        else:
            current_step = f"{current_step}{line}".strip()
    if current_step:
        steps.append(current_step)

    if not ingredients_groups or not steps:
        return None

    return {
        "recipeTitle": recipe_title,
        "servings": servings,
        "ingredients": ingredients_groups,
        "steps": steps,
    }


def main():
    if not API_KEY:
        print("Error: YOUTUBE_API_KEY environment variable is not set.", file=sys.stderr)
        sys.exit(1)

    uploads_id = get_uploads_playlist_id(CHANNEL_HANDLE)
    video_ids = get_all_video_ids(uploads_id)
    print(f"Found {len(video_ids)} total videos in {CHANNEL_HANDLE}")

    details = get_videos_details(video_ids)
    dedup_map: dict[str, tuple[int, dict]] = {}
    skipped_shorts = 0

    for v in details:
        vid = v.get("id", "")
        snippet = v.get("snippet", {})
        content = v.get("contentDetails", {})
        title = snippet.get("title", "")
        desc = snippet.get("description", "")
        iso_dur = content.get("duration", "")
        dur_sec = iso_duration_to_seconds(iso_dur)

        if is_shorts_video(title, desc, dur_sec):
            skipped_shorts += 1
            continue

        parsed = parse_recipe_description(title, desc)
        if not parsed:
            continue

        recipe_obj = {
            "id": vid,
            "title": parsed["recipeTitle"],
            "subtitle": title,
            "category": infer_category(title, desc),
            "servings": parsed["servings"],
            "duration": iso_duration_to_mmss(iso_dur),
            "publishedAt": (snippet.get("publishedAt", "") or "")[:10],
            "url": f"https://www.youtube.com/watch?v={vid}",
            "tags": extract_tags(f"{title} {desc}"),
            "ingredients": parsed["ingredients"],
            "steps": parsed["steps"],
        }

        key = normalize_recipe_key(parsed["recipeTitle"]) or vid
        prev = dedup_map.get(key)
        if prev is None or dur_sec > prev[0]:
            dedup_map[key] = (dur_sec, recipe_obj)

    recipes = [item[1] for item in dedup_map.values()]
    print(f"Skipped {skipped_shorts} shorts; extracted {len(recipes)} unique recipes.")
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(recipes, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
