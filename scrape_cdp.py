"""
通过 CDP 连接已打开的 Chrome 浏览器，抓取微信公众号文章内容
"""

import json
import time
from playwright.sync_api import sync_playwright


def extract_article(page):
    """从当前页面提取文章信息"""
    result = page.evaluate("""() => {
        const title = document.querySelector('#activity-name')?.innerText?.trim() ||
                      document.querySelector('.rich_media_title')?.innerText?.trim() ||
                      document.title;

        const contentEl = document.querySelector('#js_content') ||
                          document.querySelector('.rich_media_content');
        const text = contentEl ? contentEl.innerText.trim() : '';

        // 提取所有链接
        const links = [];
        if (contentEl) {
            contentEl.querySelectorAll('a[href]').forEach(a => {
                const href = a.getAttribute('href') || '';
                const linkText = a.innerText?.trim() || '';
                if (href && linkText && (href.includes('mp.weixin.qq.com') || href.startsWith('http'))) {
                    links.push({ url: href, text: linkText });
                }
            });
        }

        return { title, text, links };
    }""")
    return result


def main():
    with sync_playwright() as p:
        # 连接到已打开的 Chrome
        print("🔗 正在连接到 Chrome...")
        browser = p.chromium.connect_over_cdp("http://localhost:9222")

        # 获取已打开的页面
        contexts = browser.contexts
        if not contexts:
            print("❌ 没有找到浏览器上下文")
            return

        pages = contexts[0].pages
        print(f"   找到 {len(pages)} 个标签页")

        # 找到微信文章页面
        target_page = None
        for pg in pages:
            url = pg.url
            print(f"   标签页: {url[:80]}")
            if "mp.weixin.qq.com" in url:
                target_page = pg
                break

        if not target_page:
            print("❌ 没找到微信文章页面，请确保已在 Chrome 中打开文章")
            return

        # === 第一步：抓取主文章 ===
        print(f"\n📖 正在读取主文章...")
        main_article = extract_article(target_page)
        print(f"✅ 主文章: {main_article['title']}")
        print(f"   内容长度: {len(main_article['text'])} 字符")
        print(f"   发现 {len(main_article['links'])} 个链接")

        for i, link in enumerate(main_article['links']):
            print(f"   链接 {i+1}: {link['text'][:40]} -> {link['url'][:60]}")

        # === 第二步：逐个打开二级链接 ===
        sub_articles = []
        seen_urls = set()

        wechat_links = [l for l in main_article['links'] if 'mp.weixin.qq.com' in l['url'] or l['url'].startswith('http')]

        for i, link in enumerate(wechat_links):
            link_url = link['url']
            if link_url in seen_urls:
                continue
            seen_urls.add(link_url)

            if link_url.startswith('//'):
                link_url = 'https:' + link_url
            elif not link_url.startswith('http'):
                continue

            print(f"\n📖 [{i+1}/{len(wechat_links)}] 正在抓取: {link['text'][:50]}")

            try:
                # 在同一个标签页导航
                target_page.goto(link_url, wait_until="domcontentloaded", timeout=30000)
                time.sleep(3)

                # 检查是否需要验证
                title = target_page.title()
                if "验证" in title:
                    print("   ⏳ 需要验证，等待30秒请手动完成...")
                    time.sleep(30)

                sub = extract_article(target_page)
                if sub['text']:
                    sub['source_url'] = link_url
                    sub['link_text'] = link['text']
                    sub_articles.append(sub)
                    print(f"   ✅ 成功: {sub['title']} ({len(sub['text'])} 字符)")
                else:
                    print(f"   ⚠️ 内容为空，可能需要验证")
            except Exception as e:
                print(f"   ❌ 失败: {e}")

            time.sleep(2)

        # === 第三步：保存结果 ===
        output = {
            "main_article": main_article,
            "sub_articles": sub_articles
        }

        output_path = "/Users/zhukai/restaurants/raw_data.json"
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(output, f, ensure_ascii=False, indent=2)

        print(f"\n{'='*50}")
        print(f"🎉 抓取完成！")
        print(f"   主文章: 1 篇")
        print(f"   二级文章: {len(sub_articles)} 篇")
        print(f"   数据已保存到: {output_path}")


if __name__ == "__main__":
    main()
