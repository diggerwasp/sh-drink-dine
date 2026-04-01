"""
微信公众号文章抓取脚本
使用 Playwright 驱动真实浏览器，抓取主文章及二级链接中的所有餐厅信息
"""

import json
import time
import re
from playwright.sync_api import sync_playwright


def wait_for_article_content(page, timeout=60):
    """等待文章内容加载，如果遇到验证页面则等待用户手动完成验证"""
    start = time.time()
    while time.time() - start < timeout:
        # 检查是否是验证页面
        title = page.title()
        if "验证" in title or "verify" in title.lower():
            print("  ⏳ 检测到验证页面，请在浏览器中手动完成验证...")
            time.sleep(3)
            continue

        # 检查文章内容是否加载
        content = page.query_selector("#js_content") or page.query_selector(".rich_media_content")
        if content and content.inner_text().strip():
            return True
        time.sleep(1)
    return False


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
                if (href.includes('mp.weixin.qq.com') && linkText) {
                    links.push({ url: href, text: linkText });
                }
            });
        }

        // 也获取 HTML 以便后续解析
        const html = contentEl ? contentEl.innerHTML : '';

        return { title, text, links, html };
    }""")
    return result


def main():
    url = "https://mp.weixin.qq.com/s/F9ZK_8PTIpX9cX0HdIXruA"

    with sync_playwright() as p:
        # 使用有头浏览器，方便手动完成验证
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = context.new_page()

        # === 第一步：抓取主文章 ===
        print(f"📖 正在打开主文章: {url}")
        page.goto(url, wait_until="domcontentloaded")

        if not wait_for_article_content(page):
            print("❌ 主文章加载超时，请检查网络或手动完成验证")
            browser.close()
            return

        # 额外等待确保内容完全加载
        time.sleep(2)

        main_article = extract_article(page)
        print(f"✅ 主文章: {main_article['title']}")
        print(f"   内容长度: {len(main_article['text'])} 字符")
        print(f"   发现 {len(main_article['links'])} 个二级链接")

        # === 第二步：抓取所有二级链接 ===
        sub_articles = []
        seen_urls = set()

        for i, link in enumerate(main_article['links']):
            link_url = link['url']
            if link_url in seen_urls:
                continue
            seen_urls.add(link_url)

            # 处理相对链接
            if link_url.startswith('//'):
                link_url = 'https:' + link_url
            elif not link_url.startswith('http'):
                continue

            print(f"\n📖 [{i+1}/{len(main_article['links'])}] 正在抓取: {link['text'][:50]}")
            print(f"   URL: {link_url[:80]}...")

            try:
                page.goto(link_url, wait_until="domcontentloaded", timeout=30000)
                if wait_for_article_content(page, timeout=30):
                    time.sleep(2)
                    sub = extract_article(page)
                    sub['source_url'] = link_url
                    sub['link_text'] = link['text']
                    sub_articles.append(sub)
                    print(f"   ✅ 成功: {sub['title']} ({len(sub['text'])} 字符)")
                else:
                    print(f"   ⚠️ 加载超时，跳过")
            except Exception as e:
                print(f"   ❌ 抓取失败: {e}")

            # 礼貌延迟
            time.sleep(2)

        browser.close()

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
