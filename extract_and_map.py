"""
从抓取的数据中提取餐厅信息，生成整合文档和交互式地图
"""

import json
import re
import time
import urllib.request
import urllib.parse

# ============ 第一步：从主文章提取餐厅列表 ============

def extract_restaurants_from_main(data):
    """从主文章提取所有餐厅信息"""
    text = data['main_article']['text']
    links = data['main_article']['links']

    # 餐厅名来自链接文本
    restaurant_names = [l['text'] for l in links]

    # 按段落分割主文章
    paragraphs = text.split('\n')

    restaurants = []
    seen = set()

    for link in links:
        name = link['text'].strip()
        if not name or name in seen:
            continue
        # 过滤掉明显不是餐厅的链接
        if any(kw in name for kw in ['榜单', '合集', '面馆', '生煎', '小笼', '涮羊肉', '烧鸟地图', '冰淇淋', '好冰', '11家', '7家']):
            # 这些是合集类链接，跳过
            continue
        seen.add(name)

        # 在主文章中找到关于这家餐厅的描述
        description = ""
        for i, p in enumerate(paragraphs):
            if name in p:
                # 取当前段和后面几段作为描述
                desc_parts = []
                for j in range(i, min(i + 5, len(paragraphs))):
                    line = paragraphs[j].strip()
                    if not line:
                        continue
                    desc_parts.append(line)
                    # 遇到下一个餐厅名就停
                    if j > i and any(other_name in line for other_name in seen if other_name != name and len(other_name) > 2):
                        desc_parts.pop()
                        break
                description = ' '.join(desc_parts)
                break

        url = link['url']
        if url.startswith('//'):
            url = 'https:' + url

        restaurants.append({
            'name': name,
            'url': url,
            'description': description[:300] if description else '',
        })

    return restaurants


# ============ 第二步：从二级文章补充餐厅详情 ============

def enrich_from_sub_articles(restaurants, sub_articles):
    """从二级文章中尝试提取地址信息"""
    # 建立餐厅名到对象的映射
    name_map = {r['name']: r for r in restaurants}

    for sa in sub_articles:
        text = sa.get('text', '')
        # 尝试提取地址信息
        # 常见格式: 地址：xxx / 📍xxx / 地址:xxx
        addr_patterns = [
            r'(?:地址|📍|地点|位置)[：:\s]*([^\n]{5,50})',
            r'(?:门店|店址)[：:\s]*([^\n]{5,50})',
        ]

        addresses = []
        for pat in addr_patterns:
            addresses.extend(re.findall(pat, text))

        # 尝试匹配到对应餐厅
        link_text = sa.get('link_text', '')
        if link_text in name_map and addresses:
            name_map[link_text]['address'] = addresses[0].strip()

        # 也在文本中搜索餐厅名附近的地址
        for r in restaurants:
            if r['name'] in text and 'address' not in r:
                # 找餐厅名附近的地址
                idx = text.find(r['name'])
                nearby = text[max(0, idx-100):idx+300]
                for pat in addr_patterns:
                    m = re.search(pat, nearby)
                    if m:
                        r['address'] = m.group(1).strip()
                        break

    return restaurants


# ============ 第三步：地理编码 ============

def geocode_nominatim(query, city="上海"):
    """使用 Nominatim (OpenStreetMap) 免费地理编码"""
    search_query = f"{query} {city}"
    params = urllib.parse.urlencode({
        'q': search_query,
        'format': 'json',
        'limit': 1,
        'countrycodes': 'cn',
    })
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    req = urllib.request.Request(url, headers={
        'User-Agent': 'RestaurantMapper/1.0 (personal project)'
    })
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            results = json.loads(resp.read().decode())
            if results:
                return float(results[0]['lat']), float(results[0]['lon']), results[0].get('display_name', '')
    except Exception as e:
        pass
    return None, None, ''


def geocode_restaurants(restaurants):
    """对所有餐厅进行地理编码"""
    total = len(restaurants)
    success = 0

    for i, r in enumerate(restaurants):
        # 优先用地址，否则用餐厅名
        query = r.get('address', r['name'])
        print(f"  [{i+1}/{total}] 编码: {r['name']} -> {query}")

        lat, lon, display = geocode_nominatim(query)

        # 如果地址没找到，试用餐厅名
        if lat is None and 'address' in r:
            lat, lon, display = geocode_nominatim(r['name'])

        if lat is not None:
            r['lat'] = lat
            r['lon'] = lon
            r['geocoded_address'] = display
            success += 1
            print(f"    ✅ ({lat:.4f}, {lon:.4f})")
        else:
            print(f"    ❌ 未找到")

        # Nominatim 要求 1 秒间隔
        time.sleep(1.1)

    print(f"\n  地理编码完成: {success}/{total} 成功")
    return restaurants


# ============ 第四步：生成 Markdown 文档 ============

def generate_markdown(restaurants, data):
    """生成整合的 Markdown 文档"""
    md = f"# {data['main_article']['title']}\n\n"
    md += f"> 共收录 **{len(restaurants)}** 家餐厅\n\n"
    md += "---\n\n"

    # 按类别分组（从主文章结构推断）
    categories = {}
    text = data['main_article']['text']

    # 简单分类：按餐厅在文章中出现的顺序和上下文
    current_category = "其他"
    category_keywords = {
        '闽粤': ['粤菜', '闽粤', '潮汕', '广东', '茶餐厅', '大排档', '烧腊', '烧鹅'],
        '闽菜': ['闽菜', '福建', '闽南', '沙县'],
        '川菜': ['川菜', '川味', '川渝', '四川', '重庆'],
        '江西菜': ['江西', '赣'],
        '湘菜': ['湘菜', '湖南', '湘'],
        '云南菜': ['云南', '滇', '傣'],
        '广西菜': ['广西', '桂林'],
        '江浙菜': ['江浙', '绍兴', '温州', '淮扬', '镇江'],
        '本帮菜/上海菜': ['本帮', '上海菜', '席家', '豪生', '上海面'],
        '北方菜': ['东北', '烧烤', '吉林', '山东', '胶东', '山西', '西安', '西北', '驴肉'],
        '日料': ['日料', '烧鸟', '仙霞路'],
        '东南亚菜': ['泰国', '泰式', '东南亚'],
        '西餐/酒吧': ['汉堡', 'bistro', '法餐', '西餐', '酒吧', 'cafe', '鸡尾酒'],
    }

    for r in restaurants:
        matched = False
        for cat, keywords in category_keywords.items():
            if any(kw in r.get('description', '') or kw in r['name'] for kw in keywords):
                if cat not in categories:
                    categories[cat] = []
                categories[cat].append(r)
                matched = True
                break
        if not matched:
            if '其他' not in categories:
                categories['其他'] = []
            categories['其他'].append(r)

    idx = 1
    for cat, items in categories.items():
        md += f"## {cat}\n\n"
        for r in items:
            md += f"### {idx}. {r['name']}\n\n"
            if r.get('address'):
                md += f"- **地址**: {r['address']}\n"
            if r.get('geocoded_address'):
                md += f"- **位置**: {r['geocoded_address']}\n"
            if r.get('description'):
                md += f"- **简介**: {r['description']}\n"
            md += f"- **详细测评**: [点击查看]({r['url']})\n"
            md += "\n"
            idx += 1

    return md


# ============ 第五步：生成 HTML 地图 ============

def generate_map_html(restaurants):
    """生成基于 Leaflet.js 的交互式地图"""
    geo_restaurants = [r for r in restaurants if r.get('lat') is not None]

    if not geo_restaurants:
        print("⚠️ 没有成功编码的餐厅，无法生成地图")
        return ""

    # 计算中心点
    avg_lat = sum(r['lat'] for r in geo_restaurants) / len(geo_restaurants)
    avg_lon = sum(r['lon'] for r in geo_restaurants) / len(geo_restaurants)

    # 生成标记点 JS
    markers_js = ""
    for r in geo_restaurants:
        name_escaped = r['name'].replace("'", "\\'").replace('"', '\\"')
        desc_escaped = r.get('description', '')[:100].replace("'", "\\'").replace('"', '\\"').replace('\n', ' ')
        addr_escaped = r.get('address', r.get('geocoded_address', '')).replace("'", "\\'").replace('"', '\\"')
        url_escaped = r['url'].replace("'", "\\'")

        popup = f"<b>{name_escaped}</b>"
        if addr_escaped:
            popup += f"<br>📍 {addr_escaped}"
        if desc_escaped:
            popup += f"<br><small>{desc_escaped}</small>"
        popup += f'<br><a href=\\"{url_escaped}\\" target=\\"_blank\\">查看详细测评</a>'

        markers_js += f'  L.marker([{r["lat"]}, {r["lon"]}]).addTo(map).bindPopup("{popup}");\n'

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>上海美食地图 - 100+家真爱好店</title>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
        #header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white; padding: 20px; text-align: center;
        }}
        #header h1 {{ font-size: 24px; margin-bottom: 5px; }}
        #header p {{ font-size: 14px; opacity: 0.9; }}
        #map {{ height: calc(100vh - 80px); width: 100%; }}
        .leaflet-popup-content {{ max-width: 280px; line-height: 1.5; }}
        .leaflet-popup-content b {{ font-size: 15px; color: #333; }}
        .leaflet-popup-content a {{ color: #667eea; }}
    </style>
</head>
<body>
    <div id="header">
        <h1>🍜 上海美食地图</h1>
        <p>浓缩11年的上海吃喝精华 | 共标注 {len(geo_restaurants)} 家餐厅</p>
    </div>
    <div id="map"></div>
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script>
        var map = L.map('map').setView([{avg_lat}, {avg_lon}], 12);
        L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
            attribution: '&copy; OpenStreetMap contributors',
            maxZoom: 18
        }}).addTo(map);

{markers_js}
    </script>
</body>
</html>"""
    return html


# ============ 主流程 ============

def main():
    print("📊 正在读取抓取数据...")
    with open("/Users/zhukai/restaurants/raw_data.json", encoding="utf-8") as f:
        data = json.load(f)

    print("🔍 正在提取餐厅列表...")
    restaurants = extract_restaurants_from_main(data)
    print(f"   提取到 {len(restaurants)} 家餐厅")

    print("📝 正在从二级文章补充地址信息...")
    restaurants = enrich_from_sub_articles(restaurants, data['sub_articles'])
    addr_count = sum(1 for r in restaurants if 'address' in r)
    print(f"   {addr_count} 家餐厅有地址信息")

    print("🌍 正在进行地理编码（这需要一些时间）...")
    restaurants = geocode_restaurants(restaurants)

    print("\n📄 正在生成 Markdown 文档...")
    md = generate_markdown(restaurants, data)
    md_path = "/Users/zhukai/restaurants/上海美食指南.md"
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"   已保存到: {md_path}")

    print("🗺️ 正在生成交互式地图...")
    html = generate_map_html(restaurants)
    if html:
        html_path = "/Users/zhukai/restaurants/上海美食地图.html"
        with open(html_path, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"   已保存到: {html_path}")

    # 保存结构化数据
    json_path = "/Users/zhukai/restaurants/restaurants.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(restaurants, f, ensure_ascii=False, indent=2)
    print(f"   结构化数据已保存到: {json_path}")

    geo_count = sum(1 for r in restaurants if r.get('lat'))
    print(f"\n{'='*50}")
    print(f"✅ 全部完成！")
    print(f"   餐厅总数: {len(restaurants)}")
    print(f"   成功标注地图: {geo_count}")
    print(f"   文档: {md_path}")
    print(f"   地图: /Users/zhukai/restaurants/上海美食地图.html")


if __name__ == "__main__":
    main()
