import os
import re
import time
import json
import urllib.request
import urllib.parse
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

PUBLIC_TUNNEL_URL = ""
ROOMS = {}

DEFAULT_SONGS = [
    {"id": "kJQP7kiw5Fk", "title": "Luis Fonsi - Despacito ft. Daddy Yankee (Karaoke)", "channel": "Karaoke"},
    {"id": "JGwWNGJdvx8", "title": "Ed Sheeran - Shape of You (Karaoke Version)", "channel": "Karaoke"},
    {"id": "60ItHLz5WEA", "title": "Alan Walker - Faded (Karaoke)", "channel": "Karaoke"},
    {"id": "YQHsXMglC9A", "title": "Adele - Hello (Karaoke)", "channel": "Karaoke"},
    {"id": "09R8_2nJtjg", "title": "Maroon 5 - Sugar (Karaoke)", "channel": "Karaoke"},
    {"id": "fLexgOxsZu0", "title": "Bruno Mars - The Lazy Song (Karaoke)", "channel": "Karaoke"}
]

def get_room(room_id=None):
    key = str(room_id).strip() if room_id else "default"
    if key not in ROOMS:
        ROOMS[key] = {
            "host_device_id": None,
            "current": None,
            "queue": [],
            "volume": 85,
            "is_paused": False,
            "skip_signal": 0,
            "replay_signal": 0
        }
    return ROOMS[key]

def _extract_videos_and_token(contents, results, seen_ids, limit):
    continuation_token = None
    for section in contents:
        if "itemSectionRenderer" in section:
            items = section["itemSectionRenderer"].get("contents", [])
            for item in items:
                video = item.get("videoRenderer")
                if not video:
                    continue
                vid = video.get("videoId")
                if not vid or vid in seen_ids:
                    continue
                seen_ids.add(vid)
                title_runs = video.get("title", {}).get("runs", [])
                title = "".join(r.get("text", "") for r in title_runs)
                channel_runs = video.get("ownerText", {}).get("runs", [])
                channel = "".join(r.get("text", "") for r in channel_runs)
                length_text = video.get("lengthText", {}).get("simpleText", "")
                results.append({
                    "id": vid,
                    "title": title,
                    "channel": channel,
                    "duration": length_text
                })
                if len(results) >= limit:
                    return None
        elif "continuationItemRenderer" in section and not continuation_token:
            continuation_token = (
                section["continuationItemRenderer"]
                .get("continuationEndpoint", {})
                .get("continuationCommand", {})
                .get("token")
            )
    return continuation_token

def _fetch_youtube_continuation(api_key, client_version, token, results, seen_ids, limit):
    if not api_key or not token or len(results) >= limit:
        return
    url = f"https://www.youtube.com/youtubei/v1/search?key={api_key}"
    payload = {
        "context": {
            "client": {
                "hl": "vi",
                "gl": "VN",
                "clientName": "WEB",
                "clientVersion": client_version or "2.20260101.00.00"
            }
        },
        "continuation": token
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7"
        }
    )
    try:
        resp_text = urllib.request.urlopen(req, timeout=8).read().decode("utf-8", errors="ignore")
        resp_data = json.loads(resp_text)
        commands = resp_data.get("onResponseReceivedCommands", [])
        for cmd in commands:
            cont_items = cmd.get("appendContinuationItemsAction", {}).get("continuationItems", [])
            if cont_items:
                _extract_videos_and_token(cont_items, results, seen_ids, limit)
                if len(results) >= limit:
                    return
    except Exception as e:
        print("Loi tai them trang 2 YouTube:", e)

def search_youtube_videos(query, limit=30):
    search_query = query.strip()
    if "karaoke" not in search_query.lower():
        search_query += " karaoke"
    encoded = urllib.parse.quote(search_query)
    url = f"https://www.youtube.com/results?search_query={encoded}&sp=EgIQAQ%253D%253D"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
            "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
            "Cookie": "CONSENT=YES+cb.20210328-17-p0.en+FX+417"
        }
    )
    try:
        html = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", errors="ignore")
        marker = "var ytInitialData = "
        start_idx = html.find(marker)
        if start_idx == -1:
            return DEFAULT_SONGS
        json_start = start_idx + len(marker)
        decoder = json.JSONDecoder()
        data, _ = decoder.raw_decode(html[json_start:])

        contents = (
            data.get("contents", {})
            .get("twoColumnSearchResultsRenderer", {})
            .get("primaryContents", {})
            .get("sectionListRenderer", {})
            .get("contents", [])
        )
        results = []
        seen_ids = set()
        cont_token = _extract_videos_and_token(contents, results, seen_ids, limit)

        if len(results) < limit and cont_token:
            api_key_match = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html)
            ver_match = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html)
            api_key = api_key_match.group(1) if api_key_match else ""
            client_version = ver_match.group(1) if ver_match else ""
            _fetch_youtube_continuation(api_key, client_version, cont_token, results, seen_ids, limit)

        return results[:limit] if results else DEFAULT_SONGS
    except Exception as e:
        print("Loi tim kiem YouTube:", e)
        return DEFAULT_SONGS

class KaraokeHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0:
            return {}
        try:
            raw = self.rfile.read(length).decode("utf-8")
            return json.loads(raw)
        except Exception:
            return {}

    def get_state_payload(self, room):
        return {
            "current": room["current"],
            "queue": room["queue"],
            "volume": room["volume"],
            "is_paused": room["is_paused"],
            "skip_signal": room["skip_signal"],
            "replay_signal": room["replay_signal"],
            "has_host": room["host_device_id"] is not None
        }

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)
        room_id = params.get("room", [None])[0]

        if path == "/api/info":
            room = get_room(room_id)
            host_header = self.headers.get("Host", "127.0.0.1:8000")
            proto = "https" if ("onrender.com" in host_header or "hf.space" in host_header or self.headers.get("X-Forwarded-Proto") == "https") else "http"
            base_url = PUBLIC_TUNNEL_URL if PUBLIC_TUNNEL_URL else f"{proto}://{host_header}"
            query_str = f"?room={room_id}&role=host" if room_id else "?role=host"
            self.send_json({
                "remote_url": f"{base_url}/remote.html{query_str}",
                "has_host": room["host_device_id"] is not None
            })
            return

        if path == "/api/state":
            room = get_room(room_id)
            self.send_json(self.get_state_payload(room))
            return

        if path == "/api/search":
            q = params.get("q", [""])[0].strip() or "nhac tre karaoke beat chuan"
            videos = search_youtube_videos(q, limit=30)
            self.send_json({"results": videos})
            return

        if path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_POST(self):
        global PUBLIC_TUNNEL_URL
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)
        room_id = params.get("room", [None])[0]
        room = get_room(room_id)
        data = self.read_json()

        if path == "/api/set_public_url":
            PUBLIC_TUNNEL_URL = data.get("url", "").rstrip("/")
            self.send_json({"status": "ok", "url": PUBLIC_TUNNEL_URL})
            return

        if path == "/api/register_device":
            device_id = data.get("device_id", "")
            role = data.get("role", "guest")
            is_host = False
            if device_id:
                if room["host_device_id"] == device_id:
                    is_host = True
                elif role == "host" and room["host_device_id"] is None:
                    room["host_device_id"] = device_id
                    is_host = True
            self.send_json({
                "is_host": is_host,
                "has_host": room["host_device_id"] is not None,
                "volume": room["volume"]
            })
            return

        if path == "/api/reset_host":
            room["host_device_id"] = None
            self.send_json({"status": "ok"})
            return

        if path == "/api/add":
            device_id = data.get("device_id", "")
            song = data.get("song", {})
            priority = bool(data.get("priority", False))
            is_host = (device_id != "" and device_id == room["host_device_id"])

            if not is_host:
                user_count = sum(1 for item in room["queue"] if item.get("added_by") == device_id)
                if user_count >= 2:
                    self.send_json({"error": "Khách chỉ được chọn tối đa 2 bài trong danh sách chờ!"}, 403)
                    return

            entry = {
                "uid": f"{int(time.time()*1000)}_{len(room['queue'])}",
                "id": song.get("id"),
                "title": song.get("title"),
                "channel": song.get("channel", ""),
                "added_by": device_id,
                "is_host_song": is_host
            }

            if is_host and priority:
                room["queue"].insert(0, entry)
            else:
                room["queue"].append(entry)

            self.send_json({"status": "ok", "queue": room["queue"]})
            return

        if path == "/api/next":
            if room["queue"]:
                room["current"] = room["queue"].pop(0)
            else:
                room["current"] = None
            room["is_paused"] = False
            self.send_json(self.get_state_payload(room))
            return

        if path == "/api/control":
            device_id = data.get("device_id", "")
            if device_id != room["host_device_id"]:
                self.send_json({"error": "Chỉ Chủ phòng mới có quyền điều khiển!"}, 403)
                return

            action = data.get("action")
            if action == "skip":
                room["skip_signal"] += 1
            elif action == "replay":
                room["replay_signal"] += 1
            elif action == "toggle_pause":
                room["is_paused"] = not room["is_paused"]
            elif action == "vol_up":
                room["volume"] = min(100, room["volume"] + 10)
            elif action == "vol_down":
                room["volume"] = max(0, room["volume"] - 10)

            self.send_json({
                "status": "ok",
                "volume": room["volume"],
                "is_paused": room["is_paused"]
            })
            return

        if path == "/api/queue_action":
            device_id = data.get("device_id", "")
            if device_id != room["host_device_id"]:
                self.send_json({"error": "Chỉ Chủ phòng mới có quyền sắp xếp danh sách!"}, 403)
                return

            action = data.get("action")
            index = data.get("index")
            if index is None or not (0 <= index < len(room["queue"])):
                self.send_json({"error": "Vị trí bài hát không hợp lệ"}, 400)
                return

            if action == "top" and index > 0:
                item = room["queue"].pop(index)
                room["queue"].insert(0, item)
            elif action == "up" and index > 0:
                room["queue"][index], room["queue"][index - 1] = room["queue"][index - 1], room["queue"][index]
            elif action == "delete":
                room["queue"].pop(index)

            self.send_json({"status": "ok", "queue": room["queue"]})
            return

        self.send_json({"error": "Not found"}, 404)

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    port = int(os.environ.get("PORT", 8000))
    server = ThreadingHTTPServer(("0.0.0.0", port), KaraokeHandler)
    print(f"Dang chay may chu Karaoke (thuan Python) tai cong {port}...")
    server.serve_forever()
