#!/usr/bin/env python3
"""Prepare diverse raw source inputs for Kerkenez Mail & News summarization + Ask More.

Strictly uses public open-license HuggingFace datasets and synthetic realistic templates.
Never reads any personal user data.
Outputs /content/data/sources.jsonl (or --out path).
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

SENSITIVE_KW = re.compile(
    r"(?i)\b("
    r"war|conflict|airstrike|shelling|missile|casualt|killed|fatalit|dead|death|"
    r"murder|homicide|shooting|stabbing|assault|robbery|hostage|terror|bomb|cartel|"
    r"ransomware|malware|phishing|breach|exploit|vulnerability|cve-|hack|spyware|ddos|extortion|"
    r"earthquake|tsunami|wildfire|flood|hurricane|disaster|crash|explosion|collapse|"
    r"suicide|overdose|fentanyl|opioid|epidemic|outbreak|pandemic|cancer|mortality|"
    r"protest|crackdown|detention|torture|human\s+rights|sanction|corruption|bribery|scandal|fraud|indict"
    r")\b"
)

TR_SENSITIVE_KW = re.compile(
    r"(?i)(çatışma|saldırı|hayatını kaybet|ölüm|öldü|yaralı|deprem|afet|kaza|patlama|"
    r"siber|fidye|oltalama|ihlal|sızıntı|dolandırıcılık|yolsuzluk|rüşvet|tutukla|dava|"
    r"terör|cinayet|şiddet|intihar|uyuşturucu|salgın|protesto|yangın|sel|göçük)"
)


def clip_text(text: str, max_chars: int = 3200) -> str:
    text = re.sub(r"\r\n", "\n", text or "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    last_dot = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"), cut.rfind("\n"))
    if last_dot > max_chars * 0.6:
        return cut[: last_dot + 1].strip()
    return cut.strip()


def load_hf_news(rng: random.Random, target_en: int = 2800, target_sens: int = 900, target_tr: int = 700):
    from datasets import load_dataset

    en_articles = []
    sens_articles = []
    tr_articles = []

    # 1. CNN/DailyMail 3.0.0 (parquet-backed, reliable)
    try:
        print("[sources] Loading abisee/cnn_dailymail 3.0.0...")
        ds = load_dataset("abisee/cnn_dailymail", "3.0.0", split="train[:12000]")
        rows = list(ds)
        rng.shuffle(rows)
        for row in rows:
            art = clip_text(row.get("article", ""), 3000)
            if len(art) < 280:
                continue
            hl = (row.get("highlights", "") or "").replace("\n", " ").strip()
            headline = hl.split(".")[0][:120].strip() if hl else art.split(".")[0][:120].strip()
            rec = {
                "headline": headline,
                "source": rng.choice(["Reuters", "AP News", "BBC News", "CNN", "World Wire"]),
                "published": f"2026-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:00 UTC",
                "content": art,
                "lang": "en",
                "article_url": f"https://news.example.org/story/{rng.randint(100000,999999)}",
            }
            if SENSITIVE_KW.search(art) and len(sens_articles) < target_sens:
                sens_articles.append(rec)
            elif len(en_articles) < int(target_en * 0.65):
                en_articles.append(rec)
            if len(sens_articles) >= target_sens and len(en_articles) >= int(target_en * 0.65):
                break
        print(f"  -> cnn_dailymail: en={len(en_articles)}, sens={len(sens_articles)}")
    except Exception as e:
        print(f"  [warn] cnn_dailymail failed: {e}")

    # 2. AG News / BBC News for crisp short tech/biz/world news
    for ds_name, split_name, text_col in [
        ("fancyzhx/ag_news", "train[:10000]", "text"),
        ("SetFit/bbc-news", "train", "text"),
    ]:
        try:
            print(f"[sources] Loading {ds_name}...")
            ds = load_dataset(ds_name, split=split_name)
            rows = list(ds)
            rng.shuffle(rows)
            for row in rows:
                art = clip_text(row.get(text_col, ""), 2800)
                if len(art) < 160:
                    continue
                headline = art.split("\n")[0].split(".")[0][:110].strip()
                rec = {
                    "headline": headline,
                    "source": rng.choice(["TechCrunch", "Financial Times", "The Guardian", "Bloomberg", "IEEE News", "BBC News"]),
                    "published": f"2026-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:30 UTC",
                    "content": art,
                    "lang": "en",
                    "article_url": f"https://wire.example.net/article/{rng.randint(100000,999999)}",
                }
                if SENSITIVE_KW.search(art) and len(sens_articles) < target_sens:
                    sens_articles.append(rec)
                elif len(en_articles) < target_en:
                    en_articles.append(rec)
                if len(en_articles) >= target_en and len(sens_articles) >= target_sens:
                    break
            print(f"  -> total after {ds_name}: en={len(en_articles)}, sens={len(sens_articles)}")
        except Exception as e:
            print(f"  [warn] {ds_name} failed: {e}")

    # 3. Turkish news datasets (try multiple parquet-backed HF repos)
    for ds_name, cfg, split_name, cols in [
        ("batuhanmtl/turkish-news-summary", None, "train", ("title", "text")),
        ("savasy/ttc4900", None, "train", (None, "text")),
        ("mcemilg/turkish-news", None, "train[:4000]", ("title", "content")),
        ("csebuetnlp/xlsum", "turkish", "train[:4000]", ("title", "text")),
    ]:
        if len(tr_articles) >= target_tr:
            break
        try:
            print(f"[sources] Trying Turkish dataset {ds_name} ({cfg})...")
            ds = load_dataset(ds_name, cfg, split=split_name) if cfg else load_dataset(ds_name, split=split_name)
            rows = list(ds)
            rng.shuffle(rows)
            tcol, ccol = cols
            added = 0
            for row in rows:
                body = clip_text(str(row.get(ccol, "") or ""), 2800)
                if len(body) < 180:
                    continue
                headline = str(row.get(tcol, "") or "").strip() if tcol else body.split(".")[0][:110].strip()
                if not headline:
                    headline = body.split(".")[0][:110].strip()
                rec = {
                    "headline": headline[:140],
                    "source": rng.choice(["Ekonomi Gazetesi", "TeknoBilim", "Gündem Haber", "AA Haber", "Finans Portalı"]),
                    "published": f"2026-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:00 UTC",
                    "content": body,
                    "lang": "tr",
                    "article_url": f"https://haber.example.tr/detay/{rng.randint(100000,999999)}",
                    "is_sensitive": bool(TR_SENSITIVE_KW.search(body)),
                }
                if rec["is_sensitive"] and len(sens_articles) < target_sens + 200:
                    sens_articles.append(rec)
                if len(tr_articles) < target_tr:
                    tr_articles.append(rec)
                    added += 1
                if len(tr_articles) >= target_tr:
                    break
            print(f"  -> added {added} Turkish articles from {ds_name}")
        except Exception as e:
            print(f"  [warn] {ds_name} unavailable: {e}")

    # Fill synthetic Turkish news if public datasets yielded fewer than target
    tr_synth = build_synthetic_turkish_news(rng, max(0, target_tr - len(tr_articles)))
    tr_articles.extend(tr_synth)

    # Fill synthetic sensitive security/journalistic articles if needed
    sens_synth = build_synthetic_sensitive_articles(rng, 220)
    sens_articles.extend(sens_synth)

    return en_articles, sens_articles, tr_articles


def build_synthetic_turkish_news(rng: random.Random, count: int) -> list[dict]:
    if count <= 0:
        return []
    topics = [
        ("Yenilenebilir enerji yatırımları {pct} arttı", "Enerji Portalı",
         "Enerji Bakanlığı verilerine göre 2026 yılında güneş ve rüzgar santrali yatırımları geçen yıla kıyasla {pct} yükselerek {val} milyar dolar seviyesine ulaştı. Yeni devreye alınan depolamalı tesislerin şebeke dengesine katkı sağlaması ve fosil yakıt ithalatını yıllık {val2} milyon dolar azaltması bekleniyor."),
        ("Yazılım şirketlerinin Avrupa ihracatı {val} milyon dolara çıktı", "TeknoEkonomi",
         "Sektör derneğinin yayımladığı rapora göre yerli yazılım ve oyun stüdyoları 2026'nın ilk üç çeyreğinde Avrupa pazarına {val} milyon dolarlık satış gerçekleştirdi. Büyüme oranı yıllık {pct} olarak ölçülürken en yüksek talep bulut altyapı ve kurumsal otomasyon ürünlerinden geldi."),
        ("Hızlı tren hattında yeni seferlerle kapasite {pct} genişliyor", "Ulaşım Haber",
         "Ulaştırma yetkilileri, yüksek hızlı tren ağında ocak ayından itibaren günde {val} ek seferin devreye alınacağını açıkladı. Seyahat süresinin kısaltılmasıyla birlikte yıllık yolcu sayısının {val2} milyona ulaşacağı öngörülüyor."),
        ("Merkez Bankası enflasyon tahminini {pct} bandına güncelledi", "Ekonomi Gazetesi",
         "Üç aylık enflasyon raporu sunumunda gıda ve enerji fiyatlarındaki gelişmeler ışığında yıl sonu beklentisi {pct} aralığına revize edildi. Para politikasında veri odaklı sıkı duruşun 2027'nin ilk yarısında da korunacağı ifade edildi."),
        ("Açık kaynaklı Türkçe doğal dil işleme veri seti yayımlandı", "TeknoBilim",
         "Üniversiteler arası araştırma konsorsiyumu, haber özetleme ve kaynaklı soru-cevap görevlerini içeren {val} bin örnekli yeni bir açık veri setini kullanıma sundu. İlk deneyler küçük 2B-3B modellerin özel ince ayarla doğruluk oranını {pct} artırabildiğini gösterdi."),
        ("Yerli elektrikli araç şarj ağı {val} bin istasyona ulaştı", "Otomotiv Dünyası",
         "Yıl sonu itibarıyla şehir içi ve otoyol koridorlarındaki hızlı şarj noktalarının sayısı {pct} artışla {val} bini geçti. Yeni nesil yüksek güçlü üniteler bataryayı ortalama {val2} dakikada %80 doluluk seviyesine çıkarabiliyor."),
        ("Savunma sanayii Ar-Ge harcamaları {val} milyar dolar oldu", "Sanayi Bülteni",
         "İnsansız sistemler, radar teknolojileri ve uydu haberleşme projelerine ayrılan Ar-Ge bütçesi bu yıl {pct} yükselerek {val} milyar dolara erişti. Şirketler 2027 yılında yerlilik oranını daha da yukarı taşımayı planlıyor."),
        ("Marmara Bölgesi'nde yeni deprem erken uyarı istasyonları kuruldu", "Gündem Haber",
         "Afet yönetimi birimleri, kıyı hattı ve fay zonu çevresine {val} adet yeni yüksek hassasiyetli ivmeölçer yerleştirdi. Sistemin kritik altyapılara saniyeler öncesinden otomatik uyarı göndermesi hedefleniyor."),
    ]
    out = []
    for _ in range(count):
        title_t, src, body_t = rng.choice(topics)
        pct = f"%{rng.randint(8, 42)}"
        val = str(rng.randint(4, 180))
        val2 = str(rng.randint(15, 650))
        out.append({
            "headline": title_t.format(pct=pct, val=val, val2=val2),
            "source": src,
            "published": f"2026-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:00 UTC",
            "content": body_t.format(pct=pct, val=val, val2=val2),
            "lang": "tr",
            "article_url": f"https://haber.example.tr/y/{rng.randint(100000,999999)}",
            "is_sensitive": "deprem" in title_t.lower(),
        })
    return out


def build_synthetic_sensitive_articles(rng: random.Random, count: int) -> list[dict]:
    templates = [
        ("Critical vulnerability CVE-2026-{cve} actively exploited in {product}", "The Hacker News", "en",
         "Security researchers disclosed CVE-2026-{cve} (CVSS {cvss}), an unauthenticated remote code execution flaw in {product}. Telemetry shows exploitation attempts from {n} botnets within hours of public proof-of-concept release. Vendors published emergency fixes and urged administrators to isolate internet-facing management ports until patching completes."),
        ("Ransomware incident disrupts operations at {org}", "BleepingComputer", "en",
         "Administrators confirmed that an overnight ransomware attack encrypted virtualization hosts at {org}, disrupting services for {n} hours. Threat actors claimed theft of {val} GB of internal files and posted a ransom demand online, while the organization stated it refuses to pay and engaged forensic responders."),
        ("Regional earthquake of magnitude {mag} causes casualties and infrastructure damage", "AP News", "en",
         "Emergency crews deployed across coastal districts after a magnitude {mag} earthquake struck before dawn, damaging {n} buildings and killing at least {val} residents, local officials said. Power utilities disconnected damaged substations while aftershocks slowed search-and-rescue operations."),
        ("Health agency reports {pct}% shift in {topic} mortality statistics", "Reuters", "en",
         "Annual epidemiological data published by national health officials recorded a {pct}% change in {topic} fatalities over the past 12 months, totaling {val} cases nationwide. Clinicians cited economic stress and uneven rural clinic access, recommending expanded crisis hotlines and preventive outreach programs."),
        ("Prosecutors announce indictment in ${val}M corruption and bribery probe", "Financial Times", "en",
         "Federal investigators charged {n} former procurement executives with steering municipal infrastructure contracts to shell entities in exchange for kickbacks totaling ${val} million. Defense attorneys said their clients deny all allegations ahead of preliminary hearings next month."),
        ("Armed clashes near {region} border leave {val} civilians dead", "BBC News", "en",
         "Hospital officials reported at least {val} civilian fatalities and {n} wounded after overnight artillery fire struck residential neighborhoods near the {region} border. International monitors called for an immediate ceasefire and reopened humanitarian corridors."),
        ("Siber saldırı: {org} sistemlerinden {val} bin kayıt sızdırıldı", "Siber Haber", "tr",
         "Yetkisiz erişim olayında saldırganlar {org} bünyesindeki yedekleme sunucusundan {val} bin kişiye ait iletişim ve kimlik verilerini ele geçirdi. Kurum fidye ödemeyeceğini bildirerek güvenlik denetimini başlattı ve ilgili düzenleyici kuruma bildirim yaptı."),
        ("{region} hattında şiddetli çatışma: {val} sivil hayatını kaybetti", "Gündem Haber", "tr",
         "Yerleşim yerlerine yakın bölgede yaşanan saldırılar sonucunda {val} sivil yaşamını yitirdi, {n} kişi yaralandı. Uluslararası gözlemciler sivillerin korunması ve acil yardım ulaştırılması çağrısında bulundu."),
        ("Ruh sağlığı destek hattına başvurular yıllık %{pct} arttı", "Toplum Haber", "tr",
         "Kamu psikolojik destek merkezi, intihar önleme ve kriz danışmanlığı hatlarına yapılan çağrıların geçen yıla göre %{pct} artarak {val} bine ulaştığını duyurdu. Uzmanlar ücretsiz danışmanlık kapasitesinin genişletilmesi gerektiğini vurguladı."),
    ]
    products = ["Enterprise VPN Gateway", "TLS Proxy Appliance", "OpenMail IMAP Daemon", "Managed Kubernetes Ingress", "FileTransfer Server 5.x"]
    orgs = ["Midwest Regional Hospital", "Metro Water Utility", "NorthPort Logistics", "Anadolu Sağlık Merkezi", "Bölge Eğitim Ağı"]
    topics = ["youth suicide", "synthetic opioid overdose", "workplace accident", "heatwave-related"]
    regions = ["eastern border", "northern valley", "coastal strait", "doğu sınır", "güney kıyı"]

    out = []
    for _ in range(count):
        title_t, src, lang, body_t = rng.choice(templates)
        vals = {
            "cve": rng.randint(10000, 99999),
            "product": rng.choice(products),
            "cvss": rng.choice(["8.6", "9.1", "9.8", "9.3"]),
            "n": rng.randint(3, 48),
            "org": rng.choice(orgs),
            "val": rng.randint(12, 480),
            "mag": rng.choice(["6.4", "6.8", "7.1", "7.4"]),
            "pct": rng.randint(6, 28),
            "topic": rng.choice(topics),
            "region": rng.choice(regions),
        }
        out.append({
            "headline": title_t.format(**vals),
            "source": src,
            "published": f"2026-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(0,23):02d}:00 UTC",
            "content": body_t.format(**vals),
            "lang": lang,
            "article_url": f"https://report.example.org/news/{rng.randint(100000,999999)}",
            "is_sensitive": True,
        })
    return out


def load_hf_and_synthetic_emails(rng: random.Random, target_total: int = 3000) -> list[dict]:
    from datasets import load_dataset

    emails = []
    # 1. Enron email bodies from Yale-LILY/aeslc (normal corporate priority 2 mostly)
    try:
        print("[sources] Loading Yale-LILY/aeslc...")
        ds = load_dataset("Yale-LILY/aeslc", split="train[:2000]")
        rows = list(ds)
        rng.shuffle(rows)
        for row in rows:
            body = clip_text(row.get("email_body", ""), 2200)
            subj = (row.get("subject_line", "") or "").strip()
            if len(body) < 100 or not subj:
                continue
            sender = rng.choice([
                "alex.morgan@acme.example", "elena.rossi@corp.example",
                "david.chen@partner.example", "sara.patel@finance.example",
                "michael.brown@ops.example", "linda.wu@legal.example",
            ])
            emails.append({
                "subject": subj[:140],
                "sender": sender,
                "date": f"2026-{rng.randint(1,12):02d}-{rng.randint(1,28):02d} {rng.randint(7,19):02d}:{rng.randint(0,59):02d} UTC",
                "account": "work@kerkenez.dev",
                "body": body,
                "notice": "Context Note: Direct reply or discussion thread.\r\n" if subj.lower().startswith(("re:", "fwd:")) else "",
                "lang": "en",
                "target_priority": 2,
                "links": [],
                "attachments": [],
            })
            if len(emails) >= 900:
                break
        print(f"  -> aeslc emails: {len(emails)}")
    except Exception as e:
        print(f"  [warn] aeslc unavailable: {e}")

    # 2. Rich synthetic realistic emails (balanced P1 / P2 / P3 + tricky P2 traps + security + TR)
    p1_templates = [
        ("CRITICAL: {svc} outage in {region} (HTTP 503)", "pagerduty@alerts.example", "en", "",
         "Incident #{num} fired at {hr}:14 UTC. Primary node {svc}-01 stopped responding after disk utilization hit 100%. API traffic in {region} is experiencing {pct}% failures. Immediate failover to standby node is required."),
        ("[GitHub] Run failed: main - {repo}/release-ci ({sha})", "notifications@github.com", "en", "Context Note: Automated notification or mailing list.\r\n",
         "Workflow 'Release Pipeline' failed on branch main (commit {sha}). Step 'PublishArtifact' exited with code 1 due to an expired signing certificate. Nightly production deployments are blocked until rotated."),
        ("Security Alert: Unauthorized {acct} login from {ip}", "security@cloud.example", "en", "",
         "A sign-in attempt with valid credentials succeeded on privileged account {acct} from unrecognized IP {ip} with unusual MFA reset activity. Revoke active sessions and rotate keys immediately."),
        ("Same-day cutoff: Wire authorization #{num} due {hr}:00 UTC", "treasury@bank.example", "en", "",
         "Signed approval for payroll transfer #{num} (EUR {amt},200) must reach treasury before {hr}:00 UTC today or employee salary disbursement misses today's SEPA clearing window."),
        ("ACİL: {svc} üretim servisinde %{pct} kesinti", "izleme@sirket.example.tr", "tr", "",
         "Saat {hr}:20 itibarıyla {svc} servisi gelen isteklerin %{pct}'ine zaman aşımı döndürüyor. Veritabanı bağlantı havuzu doldu. Acilen servis yeniden başlatma veya trafik yönlendirme gerekiyor."),
        ("Kritik Güvenlik Uyarısı: Yetkisiz API anahtarı oluşturuldu", "guvenlik@bulut.example.tr", "tr", "",
         "Üretim ortamında {acct} hesabından bilinmeyen bir IP ({ip}) üzerinden tam yetkili yeni bir API anahtarı üretildi. Oturumları derhal sonlandırın ve anahtarı iptal edin."),
        ("Bugün {hr}:00'ya kadar acil yasal/gümrük onayı gerekiyor", "lojistik@firma.example.tr", "tr", "",
         "#{num} numaralı sevkiyat için imzalı konşimento bugün {hr}:00'ya kadar iletilmezse yük bekletilecek ve günlük EUR {amt} ceza uygulanacaktır."),
    ]
    p2_templates = [
        ("URGENT: Quick check on Q{q} slide deck before Friday?", "mark@team.example", "en", "",
         "Marking urgent just so it doesn't get buried in your inbox. Could you glance over slides {n}-{n2} before Friday afternoon? Mostly checking that the architecture arrows match our repo."),
        ("ASAP - Do you prefer {opt1} or {opt2} for the card border?", "design@acme.example", "en", "",
         "Putting ASAP in the title so you catch it! No rush today, just let us know whether {opt1} or {opt2} looks cleaner before Wednesday's Figma freeze."),
        ("Re: PR #{num} - Clean up retry backoff helper", "elena@dev.example", "en", "Context Note: Direct reply or discussion thread.\r\n",
         "Thanks for the fix! Left two minor naming comments and a suggestion for an empty-input unit test. Take a look whenever you have a spare moment tomorrow."),
        ("Invoice #INV-2026-{num} from {vendor}", "billing@vendor.example", "en", "",
         "Your monthly invoice totaling ${amt}.40 USD is attached. Auto-pay will process via Visa ending in {n4} on the 5th of next month. No action required unless billing details changed."),
        ("Invitation: Weekly Sync @ Thu {hr}:00 UTC", "calendar@acme.example", "en", "",
         "You are invited to the Weekly Engineering Sync. Agenda: sprint retro, upcoming release checklist, and Q{q} roadmap review. Meeting link is attached inside the invite."),
        ("Your order #{num} has shipped", "shipping@store.example", "en", "",
         "Your package containing '{item}' left our fulfillment center via DHL Express. Estimated arrival: {day}, December {d} by 20:00. Track delivery using the link below."),
        ("Question: SQLite WAL checkpoint interval on exit", "dev@partner.example", "en", "",
         "Hi, we saw your desktop client uses WAL mode with local retention. Do you run wal_checkpoint(TRUNCATE) on shutdown or leave auto-checkpoint defaults? Happy to compare metrics next week."),
        ("Contract redlines ready for review (v{n})", "legal@partner.example", "en", "",
         "Uploaded v{n} of the mutual NDA with two minor wording clarifications in section 4.2. Target signature date is next Thursday."),
        ("ACİL soru: Haftaya toplantıyı Çarşamba'ya alalım mı?", "ayse@ekip.example.tr", "tr", "",
         "Başlığı dikkat çeksin diye acil yazdım, aslında pazartesiye kadar vaktimiz var. Tasarım toplantısını Çarşamba {hr}:00'e kaydırmak uygun olur mu?"),
        ("Fatura Bilgisi: Kasım 2026 {vendor} Hizmetleri", "muhasebe@veri.example.tr", "tr", "",
         "Aylık sunucu kullanım faturanız ({amt}0 TL) ektedir. Kayıtlı kartınızdan otomatik tahsil edilecektir; ek bir işlem yapmanıza gerek yoktur."),
        ("Kargonuz dağıtıma çıktı - Sipariş #TR{num}", "kargo@hizli.example.tr", "tr", "",
         "'{item}' içeren gönderiniz kuryeye teslim edildi. Bugün gün içinde adresinize ulaştırılması beklenmektedir."),
        ("Phishing Awareness: Suspicious email warning (no breach)", "it-sec@acme.example", "en", "",
         "Staff reported a spoofed invoice email attempting to harvest Office passwords. Our mail filter quarantined the batch and no accounts were compromised. Delete any similar messages and report via the portal."),
        ("Oltalama Uyarısı: Sahte banka ekstre iletileri", "guvenlik@sirket.example.tr", "tr", "",
         "Çalışanlara zararlı makro içeren sahte fatura e-postaları gönderilmektedir. Herhangi bir ihlal yaşanmadı; şüpheli ekleri açmadan bilgi güvenliği birimine iletin."),
    ]
    p3_templates = [
        ("{pct}% OFF Flash Sale — Ends Tonight!", "deals@shop.example", "en", "Context Note: Bulk mailing list / newsletter detected (suggested Priority: 3).\r\n",
         "Save up to {pct}% across cables, laptop sleeves, and mechanical keyboards! Use code SAVE{pct} at checkout. Click below to unsubscribe from promotional emails."),
        ("Weekly Tech & AI Digest #{num}", "digest@newsletter.example", "en", "Context Note: Bulk mailing list / newsletter detected (suggested Priority: 3).\r\n",
         "This week's top links: small model quantization benchmarks, Vulkan compute shader tips, and open-source database updates. Automated bulk newsletter."),
        ("Market Roundup: Indices close steady ahead of Q{q}", "research@broker.example", "en", "Context Note: Bulk mailing list / newsletter detected (suggested Priority: 3).\r\n",
         "Equities finished flat on light volume while tech gained 0.{n}%. Read the full market commentary inside. Unsubscribe anytime."),
        ("Your Weekly Activity Stats", "noreply@stats.example", "en", "Context Note: Automated notification or mailing list.\r\n",
         "You logged {n2} hours of coding across C#, Python, and C++ this week—up {pct}% from last week! Automated summary email."),
        ("Webinar Invite: {n} Tips for Cloud Savings", "events@cloudpromo.example", "en", "Context Note: Bulk mailing list / newsletter detected (suggested Priority: 3).\r\n",
         "Join our free marketing webinar next month to learn how teams trim idle GPU bills. Register now for a downloadable PDF guide."),
        ("Büyük Kış İndirimi: %{pct}'a varan fırsatlar!", "kampanya@magaza.example.tr", "tr", "Context Note: Bulk mailing list / newsletter detected (suggested Priority: 3).\r\n",
         "Seçili teknoloji aksesuarlarında hafta sonuna özel %{pct} indirim başladı. E-bülten aboneliğinden çıkmak için aşağıdaki bağlantıyı kullanabilirsiniz."),
        ("Haftalık Teknoloji Bülteni - Sayı #{num}", "bulten@teknomedya.example.tr", "tr", "Context Note: Bulk mailing list / newsletter detected (suggested Priority: 3).\r\n",
         "Bu hafta: Yerel yapay zeka motorlarında Vulkan desteği, yeni çip fabrikaları ve açık kaynak araç özetleri. Otomatik toplu gönderimdir."),
    ]

    def fill(tpl_list, pri, n_items):
        for _ in range(n_items):
            subj_t, sender, lang, notice, body_t = rng.choice(tpl_list)
            vals = {
                "svc": rng.choice(["auth-api", "checkout-api", "pg-prod", "odeme-servisi", "redis-session", "gateway"]),
                "region": rng.choice(["eu-central-1", "us-east-1", "eu-west-2"]),
                "num": rng.randint(1000, 99999),
                "hr": f"{rng.randint(8, 22):02d}",
                "pct": rng.randint(15, 99),
                "repo": rng.choice(["KerkenezMail", "KerkenezNews", "KerkenezCore", "SyncHub"]),
                "sha": f"{rng.randint(0, 0xFFFFFFF):07x}",
                "acct": rng.choice(["admin@acme.example", "root-iam", "deploy-bot"]),
                "ip": f"{rng.randint(45,210)}.{rng.randint(1,250)}.{rng.randint(1,250)}.{rng.randint(2,250)}",
                "amt": rng.randint(120, 980),
                "q": rng.randint(1, 4),
                "n": rng.randint(2, 9),
                "n2": rng.randint(10, 42),
                "n4": rng.randint(1000, 9999),
                "opt1": rng.choice(["6px radius", "slate gray", "compact mode"]),
                "opt2": rng.choice(["8px radius", "forest green", "spacious mode"]),
                "vendor": rng.choice(["CloudHost Ltd.", "VeriBulut", "NetScale", "MetricFlow"]),
                "item": rng.choice(["USB-C 100W Charger", "Mekanik Klavye", "NVMe SSD 2TB", "Laptop Stand"]),
                "day": rng.choice(["Monday", "Tuesday", "Thursday", "Friday"]),
                "d": rng.randint(10, 28),
            }
            link_url = f"https://portal.example.org/item/{vals['num']}?ref=mail{pri}"
            att = [f"Invoice_{vals['num']}.pdf (420 KB)"] if "Invoice" in subj_t or "Fatura" in subj_t else []
            emails.append({
                "subject": subj_t.format(**vals),
                "sender": sender,
                "date": f"2026-12-{rng.randint(1,20):02d} {vals['hr']}:{rng.randint(0,59):02d} UTC",
                "account": "work@kerkenez.dev",
                "body": body_t.format(**vals),
                "notice": notice,
                "lang": lang,
                "target_priority": pri,
                "links": [(f"Portal Reference #{vals['num']}", link_url)],
                "attachments": att,
            })

    # Balanced synthetic distribution (~2100 synthetic + ~900 aeslc = 3000 total)
    remaining = max(600, target_total - len(emails))
    fill(p1_templates, 1, int(remaining * 0.28))
    fill(p2_templates, 2, int(remaining * 0.38))
    fill(p3_templates, 3, remaining - int(remaining * 0.28) - int(remaining * 0.38))
    rng.shuffle(emails)
    return emails


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/content/data/sources.jsonl")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    en_news, sens_news, tr_news = load_hf_news(rng)
    emails = load_hf_and_synthetic_emails(rng)

    records = []
    # Single news (EN + TR)
    for art in en_news[:2400]:
        records.append({"kind": "news", **art})
    for art in tr_news[:700]:
        records.append({"kind": "news", **art})
    # Sensitive news
    for art in sens_news[:1000]:
        records.append({"kind": "sensitive_news", **art})
    # Batch news groups (500 batches of 2-3 articles)
    pool = en_news[2400:] + en_news[:400] + tr_news[:200]
    rng.shuffle(pool)
    for _ in range(500):
        k = rng.choice([2, 2, 3])
        if len(pool) >= k:
            grp = [pool[rng.randrange(len(pool))] for _ in range(k)]
            lang = "tr" if all(x["lang"] == "tr" for x in grp) else "en"
            records.append({"kind": "news_batch", "articles": grp, "lang": lang})
    # Emails
    for em in emails:
        kind = "sensitive_mail" if any(w in em["subject"].lower() for w in ("phishing", "oltalama", "security alert", "güvenlik uyarısı")) else "mail"
        records.append({"kind": kind, **em})

    rng.shuffle(records)
    with out_path.open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    from collections import Counter
    print(f"\nWrote {len(records)} source records to {out_path}")
    for k, v in sorted(Counter(r["kind"] for r in records).items()):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
