#!/usr/bin/env python3
"""
假国际品牌检测脚本（修复版）
数据源：Tavily Web Search + 官网 HTTP 校验 + RDAP 域名年龄
修复要点：
  1. 品牌名规范化：正确处理空格/连字符（如 "jack wolfskin" → jack-wolfskin.com）
  2. 官网检查不再硬依赖 whois 模块，域名年龄改用 RDAP 查询
  3. 销售渠道 / 亚马逊销售改用 Tavily 检索（原 Amazon 页面抓取已失效）
  4. 区分「未验证」与「0 分」：外部依赖失败不再当成负面证据
"""

import os
import re
import json
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36")


def _tavily_key():
    return os.environ.get("TAVILY_API_KEY", "").strip()


def tavily_search(query, max_results=10, include_domains=None, search_depth="basic"):
    """调用 Tavily 搜索；无 key 或请求失败返回 None（调用方视为 unverified）"""
    key = _tavily_key()
    if not key:
        return None
    payload = {
        "query": query,
        "api_key": key,
        "max_results": max_results,
        "search_depth": search_depth,
    }
    if include_domains:
        payload["include_domains"] = include_domains
    try:
        r = requests.post("https://api.tavily.com/search", json=payload, timeout=40)
        if r.status_code == 200:
            return r.json()
        print(f"  ⚠️ Tavily HTTP {r.status_code}: {r.text[:100]}")
    except Exception as e:
        print(f"  ⚠️ Tavily 调用失败: {e}")
    return None


def brand_slugs(brand):
    """把品牌名生成候选 domain slug：原样 / 连字符 / 去空格"""
    b = brand.strip().lower()
    outs = []
    for s in (b, b.replace(" ", "-"), b.replace(" ", "")):
        s = re.sub(r"[^a-z0-9-]", "", s)
        if s and s not in outs:
            outs.append(s)
    return outs


def _rdap_age_years(domain):
    """通过 RDAP 取 .com/.net 域名注册年限（带重试，失败返回 0）"""
    host = domain.lower().replace("https://", "").replace("http://", "").split("/")[0]
    core = host[4:] if host.startswith("www.") else host
    tld = "com" if core.endswith(".com") else ("net" if core.endswith(".net") else None)
    if not tld:
        return 0.0
    url = f"https://rdap.verisign.com/{tld}/v1/domain/{core}"
    for _ in range(3):
        try:
            r = requests.get(url, timeout=25,
                             headers={"Accept": "application/rdap+json", "User-Agent": UA})
            if r.status_code == 200:
                for ev in r.json().get("events", []):
                    if ev.get("eventAction") == "registration":
                        dt = datetime.fromisoformat(ev["eventDate"].replace("Z", "+00:00"))
                        return round((datetime.now(timezone.utc) - dt).days / 365.25, 1)
                return 0.0
        except Exception:
            time.sleep(1.5)
    return 0.0


def check_website_exists(brand):
    """检查品牌官网是否存在（域名规范化 + RDAP 年龄 + 多语言）"""
    print("\n🔍 检查项 1/4: 海外官网")

    for slug in brand_slugs(brand):
        for dom in (f"www.{slug}.com", f"{slug}.com"):
            try:
                r = requests.get(f"https://{dom}", timeout=12, allow_redirects=True,
                                 headers={"User-Agent": UA})
                if r.status_code == 200 and len(r.text) > 500:
                    html = r.text
                    title_tag = BeautifulSoup(html[:5000], "html.parser").title
                    title = title_tag.string.strip() if (title_tag and title_tag.string) else ""

                    langs = set()
                    for m in re.findall(r'hreflang=["\']([a-zA-Z-]{2,7})', html[:200000]):
                        langs.add(m.lower()[:2])
                    for m in re.findall(r'<html[^>]+lang=["\']([a-zA-Z-]{2,7})', html[:2000]):
                        langs.add(m.lower()[:2])
                    langs = sorted(x for x in langs if x.isalpha())

                    age = _rdap_age_years(dom)
                    quality = 4.0
                    if "lang=" in html[:5000].lower() or "<html" in html[:5000].lower():
                        quality += 2.0
                    if age >= 3:
                        quality += 2.0
                    if len(langs) >= 2:
                        quality += 2.0

                    return {
                        "found": True,
                        "url": f"https://{dom}",
                        "final_url": r.url,
                        "title": title[:80],
                        "age_years": age,
                        "languages": langs[:6],
                        "quality_score": min(10.0, quality),
                    }
            except Exception:
                continue

    return {
        "found": False,
        "quality_score": 0.0,
        "reasons": [f"官网候选域名均无法访问（{', '.join(brand_slugs(brand))}）"],
    }


def check_sales_channels(brand):
    """检查海外销售渠道（Tavily 检索）"""
    print("\n🔍 检查项 2/4: 海外销售渠道")

    data = tavily_search(f"{brand} official retailer store where to buy", max_results=10)
    if data is None:
        return {"found": False, "status": "unverified", "quality_score": 0.0,
                "reasons": ["Tavily API 不可用，无法验证销售渠道"]}

    results = data.get("results", [])
    urls = [x.get("url", "") for x in results]
    doms = {urlparse(u).netloc.lower() for u in urls if u}
    has_store_page = any("store" in u.lower() for u in urls)
    retailer_hits = [u for u in urls if any(
        k in u.lower() for k in ("amazon.", "decathlon", "rei.com", "boots", "argos", "otto."))]

    score = 0.0
    if results:
        score += 3.0
    if has_store_page:
        score += 2.0
    if len(doms) >= 2:
        score += 1.5
    if retailer_hits:
        score += 2.0

    return {
        "found": bool(results),
        "results_count": len(results),
        "domains": sorted(doms)[:5],
        "has_store_page": has_store_page,
        "sample_urls": urls[:5],
        "quality_score": min(10.0, score),
    }


def check_amazon_sales(brand):
    """检查跨境电商销售记录（Tavily + amazon 域名过滤）"""
    print("\n🔍 检查项 3/4: 跨境电商销售记录")

    platforms_known = ["amazon.com", "amazon.co.uk", "amazon.de",
                       "amazon.fr", "amazon.it", "amazon.es"]

    data = tavily_search(brand, max_results=10, include_domains=platforms_known)
    if data is None:
        return {"found": False, "status": "unverified", "quality_score": 0.0,
                "reasons": ["Tavily API 不可用，无法验证销售记录"]}

    results = data.get("results", [])
    platforms = []
    for x in results:
        net = urlparse(x.get("url", "")).netloc.lower()
        for p in platforms_known:
            if p in net and p not in platforms:
                platforms.append(p)

    if len(platforms) >= 2:
        quality = min(9.0, 3.0 + len(platforms) * 1.5)
    elif len(platforms) == 1:
        quality = min(7.5, 2.0 + len(platforms) * 1.0)
    else:
        quality = 0.0

    return {
        "found": bool(platforms),
        "platforms": platforms,
        "results_count": len(results),
        "sample_urls": [x.get("url", "") for x in results[:5]],
        "quality_score": quality,
    }


def check_media_exposure(brand):
    """检查海外媒体曝光（Tavily 搜索 + 权威媒体域名命中）"""
    print("\n🔍 检查项 4/4: 海外媒体曝光")

    data = tavily_search(f"{brand} official website international reviews news",
                         max_results=20, search_depth="advanced")
    if data is None:
        return {"found": False, "status": "unverified", "quality_score": 0.0,
                "reasons": ["Tavily API 不可用，无法验证媒体曝光"]}

    results = data.get("results", [])
    auth_domains = ["reuters.com", "bloomberg.com", "forbes.com", "nytimes.com",
                    "bbc.com", "bbc.co.uk", "theguardian.com", "cnn.com"]
    auth_found = sorted({a for a in auth_domains
                         for x in results if a in x.get("url", "")})

    n = len(results)
    score = min(8.5, 2.0 + n * 0.5) if n else 0.0
    if auth_found:
        score = min(9.5, score + 1.0)

    return {
        "found": n > 0,
        "articles_found": n,
        "authoritative_sources": auth_found,
        "sample_urls": [x.get("url", "") for x in results[:5]],
        "quality_score": score,
    }


def main():
    import argparse
    parser = argparse.ArgumentParser(description="假国际品牌检测脚本（修复版）")
    parser.add_argument("--brand", required=True, help="要检测的品牌名称")
    parser.add_argument("--mode", choices=["quick", "deep"], default="quick")
    parser.add_argument("--output", choices=["json", "markdown"], default="markdown")
    args = parser.parse_args()

    brand = args.brand
    mode = args.mode

    print("=" * 70)
    print("🔍 品牌国际性验证报告")
    print(f"📝 品牌名称：{brand}")
    print(f"⚙️ 模式：{mode}")
    print("=" * 70)

    results = {
        "brand": brand,
        "timestamp": datetime.now().isoformat(),
        "verifications": {},
    }

    checks = [
        ("official_website", check_website_exists),
        ("sales_channels", check_sales_channels),
        ("cross_border_sales", check_amazon_sales),
        ("media_exposure", check_media_exposure),
    ]
    for key, fn in checks:
        try:
            results["verifications"][key] = fn(brand)
        except Exception as e:
            results["verifications"][key] = {"found": False, "status": "unverified",
                                              "quality_score": 0.0, "reasons": [str(e)]}
        if mode == "quick":
            time.sleep(1)

    verifs = results["verifications"]
    names = {"official_website": "官网", "sales_channels": "销售渠道",
             "cross_border_sales": "销售记录", "media_exposure": "媒体曝光"}

    unverified = [k for k, v in verifs.items() if v.get("status") == "unverified"]
    active = [k for k in verifs if k not in unverified]
    scores = {k: verifs[k].get("quality_score", 0.0) for k in verifs}
    valid_items = sum(1 for k in active if scores[k] >= 2.5)

    if not active:
        verdict = "⚠️ 无法判断（外部数据源不可用）"
        confidence = 0.3
    elif valid_items >= 3:
        verdict = "✅ 真国际品牌"
        confidence = 0.85
    elif valid_items >= 2:
        verdict = "⚠️ 存疑品牌"
        confidence = 0.65
    else:
        verdict = "🚩 假国际品牌"
        confidence = 0.8

    recommendation_map = {
        "✅ 真国际品牌": "可以放心购买，是真正的国际知名产品",
        "⚠️ 存疑品牌": "建议进一步调查品牌背景和官方渠道信息",
        "🚩 假国际品牌": "⚠️ 高度可能是假冒或纯国内品牌，建议谨慎处理",
        "⚠️ 无法判断（外部数据源不可用）": "请配置 TAVILY_API_KEY 或稍后重试",
    }

    print("\n" + "=" * 70)
    for k, label in names.items():
        s = scores[k]
        if k in unverified:
            print(f"⚪ {label}: 未验证（数据源不可用）")
        else:
            print(f"{'✅' if s >= 2.5 else '❌'} {label}: {s:.1f}分")
    print(f"\n有效验证项数：{valid_items}/{len(active)}" +
          (f"（另有 {len(unverified)} 项未验证）" if unverified else ""))
    print(f"🎯 结论：{verdict}")
    print(f"💪 置信度：{confidence*100:.0f}%")
    print(f"✅ 建议：{recommendation_map.get(verdict, '未知')}")

    results["score_summary"] = {
        "total_items": len(scores),
        "verified_items": len(active),
        "valid_count": valid_items,
        "unverified_items": unverified,
    }
    results["verdict"] = verdict
    results["confidence"] = confidence

    if args.output == "json":
        print(json.dumps(results, indent=2, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
