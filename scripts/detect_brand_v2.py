#!/usr/bin/env python3
"""
假国际品牌检测脚本 v2.0（7 项版，修复版）

修复：
  - 不再使用占位 / mock 数据，不再硬编码「CN」造假红旗
  - 可验证的 4 项（官网 / 销售渠道 / 跨境销售 / 媒体曝光）复用 detect_brand.py 的修复实现
  - WHOIS 注册地：改用 RDAP 查询（可取得注册商与域名年龄，registrant_country 多数被隐私保护则标记未验证）
  - 商标时间线 / 卖家国籍：本脚本未接入对应数据源，如实标记 unverified，不参与评分
"""

import os
import sys
import json
import time
from datetime import datetime

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from detect_brand import (
    check_website_exists,
    check_sales_channels,
    check_amazon_sales,
    check_media_exposure,
    _rdap_age_years,
    brand_slugs,
    UA,
)


def _unverified(reason):
    return {"status": "unverified", "quality_score": 0.0, "reasons": [reason]}


def check_whois_registration(brand):
    """WHOIS 注册地：RDAP 可查注册商与域名年龄；registrant_country 多数被隐私保护"""
    print("\n🔍 检查项 2/7: WHOIS 注册地核查")
    for slug in brand_slugs(brand):
        dom = f"{slug}.com"
        try:
            r = requests.get(
                f"https://rdap.verisign.com/com/v1/domain/{dom}",
                timeout=25,
                headers={"Accept": "application/rdap+json", "User-Agent": UA},
            )
            if r.status_code != 200:
                continue
            d = r.json()
            registrar, country = None, None
            for e in d.get("entities", []):
                roles = e.get("roles", [])
                vcard = e.get("vcardArray", [None, []])[1] if e.get("vcardArray") else []
                name = None
                for item in vcard:
                    if item[0] == "fn":
                        name = item[3]
                    if item[0] == "adr" and isinstance(item[3], dict):
                        country = item[3].get("cc") or country
                if "registrar" in roles and name:
                    registrar = name
            age = _rdap_age_years(dom)
            base = {
                "domain": dom,
                "registrar": registrar or "unknown",
                "registrant_country": country or "unknown",
                "age_years": age,
            }
            if country:
                base["quality_score"] = 6.0 if age >= 3 else 3.0
                return base
            # 国家信息被隐私保护 → 不评分、不当负面证据
            base.update(_unverified(
                "RDAP 未公开 registrant_country（隐私保护），已取得注册商与域名年龄"))
            return base
        except Exception:
            continue
    return _unverified("RDAP 查询失败")


def check_trademark_timeline(brand):
    print("\n🔍 检查项 6/7: 商标注册时间线分析")
    return _unverified("需接入 CNIPA/USPTO/EUIPO 商标库，本脚本未实现，标记未验证")


def check_amazon_seller_location(brand):
    print("\n🔍 检查项 7/7: Amazon 卖家国籍核查")
    return _unverified("Amazon 卖家国籍需卖家后台/官方 API，本脚本未实现，标记未验证")


class BrandVerifier:
    """7 项版验证器（修复版）"""

    def __init__(self, brand_name, mode="quick"):
        self.brand = brand_name
        self.mode = mode

    def run(self):
        print(f"\n{'=' * 70}")
        results = {
            "brand": self.brand,
            "timestamp": datetime.now().isoformat(),
            "verifications": {},
        }

        steps = [
            ("official_website", lambda: check_website_exists(self.brand)),
            ("whois_registration", lambda: check_whois_registration(self.brand)),
            ("sales_channels", lambda: check_sales_channels(self.brand)),
            ("cross_border_sales", lambda: check_amazon_sales(self.brand)),
            ("media_exposure", lambda: check_media_exposure(self.brand)),
            ("trademark_timeline", lambda: check_trademark_timeline(self.brand)),
            ("amazon_seller_location", lambda: check_amazon_seller_location(self.brand)),
        ]

        for key, fn in steps:
            try:
                results["verifications"][key] = fn()
            except Exception as e:
                results["verifications"][key] = _unverified(str(e))
            if self.mode == "quick":
                time.sleep(1)

        verifs = results["verifications"]
        labels = ["官网", "WHOIS 注册地", "销售渠道", "销售记录", "媒体曝光",
                  "商标时间线", "卖家国籍"]
        keys = ["official_website", "whois_registration", "sales_channels",
                "cross_border_sales", "media_exposure", "trademark_timeline",
                "amazon_seller_location"]
        weights = [3, 3, 2, 3, 2, 1, 2]

        scores = [verifs[k].get("quality_score", 0.0) for k in keys]
        unverified = {k for k in keys if verifs[k].get("status") == "unverified"}
        active_idx = [i for i, k in enumerate(keys) if k not in unverified]
        valid_items = sum(1 for i in active_idx if scores[i] >= 2.5)
        wsum = sum(weights[i] for i in active_idx) or 1
        weighted_total = sum(scores[i] * weights[i] for i in active_idx) / wsum

        if not active_idx:
            verdict, confidence = "⚠️ 无法判断（外部数据源不可用）", 0.3
        elif valid_items >= 3:
            verdict, confidence = "✅ 真国际品牌", 0.85
        elif valid_items >= 2:
            verdict, confidence = "⚠️ 存疑品牌", 0.65
        else:
            verdict, confidence = "🚩 假国际品牌", 0.8

        print(f"\n{'=' * 70}")
        for i, (label, key) in enumerate(zip(labels, keys)):
            if key in unverified:
                reason = verifs[key].get("reasons", ["数据源不可用"])[0]
                print(f"⚪ {label}: 未验证（{reason}）")
            else:
                print(f"{'✅' if scores[i] >= 2.5 else '❌'} {label}: {scores[i]:.1f}分")

        print(f"\n有效验证项数：{valid_items}/{len(active_idx)}（另有 {len(unverified)} 项未验证）")
        print(f"加权总分：{weighted_total:.2f}")
        print(f"🎯 结论：{verdict}")
        print(f"💪 置信度：{confidence * 100:.0f}%")

        results["score_summary"] = {
            "total_items": len(keys),
            "verified_items": len(active_idx),
            "valid_count": valid_items,
            "unverified_items": sorted(unverified),
            "weighted_total_score": round(weighted_total, 2),
        }
        results["verdict"] = verdict
        results["confidence"] = confidence
        return results


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="假国际品牌检测脚本 v2.0（修复版）")
    parser.add_argument("--brand", required=True, help="要检测的品牌名称")
    parser.add_argument("--mode", choices=["quick", "deep"], default="quick")
    args = parser.parse_args()

    verifier = BrandVerifier(args.brand, mode=args.mode)
    result = verifier.run()
    if isinstance(result, dict):
        print(json.dumps(result, indent=2, ensure_ascii=False, default=str))
