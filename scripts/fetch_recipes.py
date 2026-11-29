import json
import os
import re
import sys
import urllib.parse
import urllib.request

API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
CHANNEL_HANDLE = "@sanpiryoron"
OUTPUT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "recipes.json")

TAG_KEYWORDS = [
    "鶏もも", "鶏むね", "手羽", "ささみ", "豚バラ", "豚ロース", "豚薄切り", "豚肉", "牛肉", "ひき肉",
    "ブリ", "鮭", "サバ", "アジ", "イワシ", "タラ", "牡蠣", "エビ", "イカ", "タコ", "アサリ",
    "ナス", "小松菜", "キャベツ", "大根", "白菜", "玉ねぎ", "長ねぎ", "ピーマン", "トマト",
    "じゃがいも", "にんじん", "ごぼう", "れんこん", "きのこ", "しめじ", "しいたけ",
    "豆腐", "厚揚げ", "油揚げ", "卵", "生姜", "ニンニク", "ご飯", "うどん", "そば"
]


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


def iso_duration_to_mmss(iso: str) -> str:
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return ""
    h, mn, s = int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3) or 0)
    if h > 0:
        return f"{h}:{mn:02d}:{s:02d}"
    return f"{mn}:{s:02d}"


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
    if ("【材料】" not in desc and "[材料]" not in desc) or ("【作り方】" not in desc and "[作り方]" not in desc):
        return None

    # Extract recipe title & servings from line starting with ■ or ▪
    servings = "2〜3人前"
    recipe_title = title
    m_header = re.search(r"[■▪▪️]\s*([^\n]+)", desc)
    if m_header:
        header_line = m_header.group(1).strip()
        m_serv = re.search(r"[（(]([^）)]+人前[^）)]*)[）)]", header_line)
        if m_serv:
            servings = m_serv.group(1).strip()
            recipe_title = re.sub(r"[（(][^）)]+[）)]", "", header_line).strip() or title
        else:
            recipe_title = header_line

    # Split ingredients and steps blocks
    m_ing = re.search(r"(?:【材料】|\[材料\])\s*\n([\s\S]*?)(?=【作り方】|\[作り方\])", desc)
    m_step = re.search(r"(?:【作り方】|\[作り方\])\s*\n([\s\S]*?)(?=\n\s*(?:【賛否両論|http|#|$))", desc)
    if not m_ing or not m_step:
        return None

    ing_block = m_ing.group(1).strip()
    step_block = m_step.group(1).strip()

    ingredients_groups = []
    base_items = []
    for raw_line in ing_block.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Check grouped seasoning like A（...） or B（...）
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
    for raw_line in step_block.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("【") or line.startswith("http") or line.startswith("#"):
            break
        if re.match(r"^[①②③④⑤⑥⑦⑧⑨⑩⑪⑫\d]+[\.．\s]?", line):
            if current_step:
                steps.append(current_step)
            current_step = re.sub(r"^[①②③④⑤⑥⑦⑧⑨⑩⑪⑫\d]+[\.．\s]*", "", line).strip()
        else:
            current_step = f"{current_step} {line}".strip()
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
    recipes = []
    for v in details:
        vid = v.get("id", "")
        snippet = v.get("snippet", {})
        content = v.get("contentDetails", {})
        title = snippet.get("title", "")
        desc = snippet.get("description", "")
        parsed = parse_recipe_description(title, desc)
        if not parsed:
            continue

        recipes.append({
            "id": vid,
            "title": parsed["recipeTitle"],
            "subtitle": title,
            "category": infer_category(title, desc),
            "servings": parsed["servings"],
            "duration": iso_duration_to_mmss(content.get("duration", "")),
            "publishedAt": (snippet.get("publishedAt", "") or "")[:10],
            "url": f"https://www.youtube.com/watch?v={vid}",
            "tags": extract_tags(f"{title} {desc}"),
            "ingredients": parsed["ingredients"],
            "steps": parsed["steps"],
        })

    print(f"Extracted {len(recipes)} recipes with structured descriptions.")
    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(recipes, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
