"""
使用高德地图 Web API 对餐厅进行地理编码
高德的 POI 搜索对中国餐厅名非常准确
"""

import json
import time
import urllib.request
import urllib.parse

# 高德地图 Web API Key（免费申请，每日配额充足）
# 如果没有 key，可以用搜索 API 的方式
AMAP_KEY = ""  # 留空则使用备用方案

def search_amap_poi(name, city="上海"):
    """使用高德 POI 搜索"""
    if not AMAP_KEY:
        return search_fallback(name, city)

    params = urllib.parse.urlencode({
        'key': AMAP_KEY,
        'keywords': name,
        'city': city,
        'citylimit': 'true',
        'types': '050000|060000|070000|080000',  # 餐饮相关
        'output': 'json',
    })
    url = f"https://restapi.amap.com/v3/place/text?{params}"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            data = json.loads(resp.read().decode())
            if data.get('pois'):
                poi = data['pois'][0]
                lon, lat = poi['location'].split(',')
                return float(lat), float(lon), poi.get('address', '')
    except Exception as e:
        print(f"    高德API错误: {e}")
    return None, None, ''


def search_fallback(name, city="上海"):
    """备用方案：使用 Nominatim 但更精确的搜索"""
    # 先搜索 "餐厅名 上海"
    queries = [
        f"{name} 餐厅 {city}",
        f"{name} {city}",
    ]

    for q in queries:
        params = urllib.parse.urlencode({
            'q': q,
            'format': 'json',
            'limit': 3,
            'countrycodes': 'cn',
            'viewbox': '120.85,30.68,122.12,31.87',  # 上海范围
            'bounded': 1,
        })
        url = f"https://nominatim.openstreetmap.org/search?{params}"
        req = urllib.request.Request(url, headers={
            'User-Agent': 'RestaurantMapper/1.0'
        })
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                results = json.loads(resp.read().decode())
                if results:
                    lat = float(results[0]['lat'])
                    lon = float(results[0]['lon'])
                    # 验证在上海范围内
                    if 30.68 <= lat <= 31.87 and 120.85 <= lon <= 122.12:
                        return lat, lon, results[0].get('display_name', '')
        except:
            pass
        time.sleep(1.1)

    return None, None, ''


def main():
    print("📊 读取餐厅数据...")
    with open("/Users/zhukai/restaurants/restaurants.json", encoding="utf-8") as f:
        restaurants = json.load(f)

    print(f"🌍 对 {len(restaurants)} 家餐厅重新进行地理编码（限定上海范围）...\n")

    success = 0
    for i, r in enumerate(restaurants):
        # 用餐厅名搜索
        name = r['name']
        print(f"  [{i+1}/{len(restaurants)}] {name}")

        lat, lon, addr = search_fallback(name, "上海")

        if lat is not None:
            r['lat'] = lat
            r['lon'] = lon
            if addr:
                r['geocoded_address'] = addr
            success += 1
            print(f"    ✅ ({lat:.4f}, {lon:.4f})")
        else:
            # 清除之前可能错误的编码
            r.pop('lat', None)
            r.pop('lon', None)
            r.pop('geocoded_address', None)
            print(f"    ❌ 未找到")

        time.sleep(1.1)

    print(f"\n地理编码完成: {success}/{len(restaurants)} 在上海范围内")

    # 保存
    with open("/Users/zhukai/restaurants/restaurants.json", "w", encoding="utf-8") as f:
        json.dump(restaurants, f, ensure_ascii=False, indent=2)

    # 重新生成地图
    generate_map(restaurants)
    print("✅ 地图已更新")


def generate_map(restaurants):
    geo_restaurants = [r for r in restaurants if r.get('lat') is not None]

    if not geo_restaurants:
        print("⚠️ 没有可标注的餐厅")
        return

    avg_lat = sum(r['lat'] for r in geo_restaurants) / len(geo_restaurants)
    avg_lon = sum(r['lon'] for r in geo_restaurants) / len(geo_restaurants)

    markers_js = ""
    for r in geo_restaurants:
        name_escaped = r['name'].replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"').replace('\n', ' ')
        desc = r.get('description', '')[:100].replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"').replace('\n', ' ')
        addr = r.get('address', r.get('geocoded_address', '')).replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"').replace('\n', ' ')[:60]
        url = r.get('url', '').replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"')

        popup = f"<b>{name_escaped}</b>"
        if addr:
            popup += f"<br>📍 {addr}"
        if desc:
            popup += f"<br><small>{desc}</small>"
        if url:
            popup += f'<br><a href=\\"{url}\\" target=\\"_blank\\">查看详细测评</a>'

        markers_js += f'  L.marker([{r["lat"]}, {r["lon"]}]).addTo(markers).bindPopup("{popup}");\n'

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>上海美食地图 - 100+家真爱好店</title>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.css" />
    <link rel="stylesheet" href="https://unpkg.com/leaflet.markercluster@1.5.3/dist/MarkerCluster.Default.css" />
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif; }}
        #header {{
            background: linear-gradient(135deg, #e74c3c 0%, #c0392b 100%);
            color: white; padding: 15px 20px; display: flex; justify-content: space-between; align-items: center;
        }}
        #header h1 {{ font-size: 20px; }}
        #header .stats {{ font-size: 13px; opacity: 0.9; }}
        #map {{ height: calc(100vh - 55px); width: 100%; }}
        .leaflet-popup-content {{ max-width: 300px; line-height: 1.6; font-size: 13px; }}
        .leaflet-popup-content b {{ font-size: 15px; color: #c0392b; }}
        .leaflet-popup-content a {{ color: #e74c3c; text-decoration: none; }}
        .leaflet-popup-content a:hover {{ text-decoration: underline; }}
    </style>
</head>
<body>
    <div id="header">
        <h1>🍜 上海美食地图</h1>
        <span class="stats">共标注 {len(geo_restaurants)} / {len(restaurants)} 家餐厅</span>
    </div>
    <div id="map"></div>
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script src="https://unpkg.com/leaflet.markercluster@1.5.3/dist/leaflet.markercluster.js"></script>
    <script>
        var map = L.map('map').setView([{avg_lat}, {avg_lon}], 12);
        L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
            attribution: '&copy; OpenStreetMap',
            maxZoom: 18
        }}).addTo(map);

        var markers = L.markerClusterGroup();
{markers_js}
        map.addLayer(markers);
    </script>
</body>
</html>"""

    with open("/Users/zhukai/restaurants/上海美食地图.html", "w", encoding="utf-8") as f:
        f.write(html)


if __name__ == "__main__":
    main()
