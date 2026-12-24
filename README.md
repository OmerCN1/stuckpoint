# Stuckpoint

Stuckpoint, yapay kişilere siteni gerçek bir tarayıcıda denetir ve nerede takıldıklarını gösterir. Siteyi yayınlamadan önce kendi bilgisayarında çalıştırırsın. Ücretsizdir; varsayılan modelde ekran görüntüleri bilgisayarından çıkmaz.

- **Nermin**, 68 yaşında ve az görüyor. Ekranı bulanık görür, 20 adım hakkı var.
- **Mert**, aceleci bir öğrenci. 10 adım hakkı var.

Görevin bitip bitmediğine model değil araç karar verir: yazdığın başarı işaretini sayfada arar. Bu kişiler gerçek insanların yerini tutmaz.

## Kurulum

[uv](https://docs.astral.sh/uv/) ve [Ollama](https://ollama.com) gerekir.

```bash
uv run playwright install chromium
```

```bash
ollama pull qwen3-vl:8b-instruct
```

## Başlatma

```bash
uv run stuckpoint
```

Ekran `http://127.0.0.1:8765` adresinde açılır. Denemeler `runs/` klasöründe durur.

Siteyi laptop, tablet ya da telefon boyutunda denetebilirsin. Başarı işareti sayfadaki bir yazı, sitedeki bir adres ya da kişinin varacağı dış sitenin adresi olabilir. Araç dış siteye geçmez, yalnızca kişinin o bağlantıya bastığını not eder.

Araç yalnızca kendi siten ya da denemeye iznin olan siteler içindir. Kişiler girdiğin sitenin adresinde kalır ve kişisel alanlara yalnızca sahte bilgi yazar.

## Başka bir model

`stuckpoint.example.toml` dosyasını `stuckpoint.local.toml` adıyla kopyala ve düzenle. Git bu dosyayı eklemez. Gemini ve OpenAI bağlantısı yazıldı ama henüz gerçek anahtarla test edilmedi. Dış bir model seçersen ekran görüntüleri o şirkete gider.

## Ne kadar isabetli?

> **Bu sayılar aracın eski sürümüne ait** (commit `24cdde9`). O sürüm siteleri 1000×700 boyutunda açıyordu, dış siteye giden bağlantıları ve aynı yerde dönmeyi ayrı bulgu olarak göstermiyordu. Yeni sürüm henüz yeniden ölçülmedi.

Aracı, bilerek kusur koyduğumuz üç küçük sitede denedik. Her sitenin bir de düzgün hali var. İki kişi her hali üçer kez denedi: toplam 36 deneme, 63 dakika, `qwen3-vl:8b-instruct` (24 Aralık 2026). [Puanlama kuralları](benchmark/RULES.md) denemelerden önce yazıldı. Bütün metinler ve puanlar [results.json](benchmark/results.json) içinde.

**Kusurlu siteler.** Her hücre 3 denemede kaç kez olduğunu gösterir.

| Site ve kusur | Kişi | Görevi bitirdi | Ölçülen bulgu kusuru gösterdi | Model yorumu kusuru gösterdi |
| --- | --- | --- | --- | --- |
| Mağaza: düğme uyarı vermeden çalışmıyor | Nermin | 2 | 3 | 2 (1 belirsiz) |
| | Mert | 3 | 0 | 0 |
| Etkinlik: gerekli kod küçük ve soluk | Nermin | 0 | 0 (3 dolaylı) | 2 (1 belirsiz) |
| | Mert | 3 | 0 | 0 |
| Randevu: gereksiz uzun yol | Nermin | 1 | 0 (1 dolaylı, 1 belirsiz) | 0 (1 dolaylı) |
| | Mert | 0 | 3 (kurulum gereği) | 0 |
| **Toplam (18)** | | **9** | **6** | **4** |

**Düzgün siteler.**

| Site | Kişi | Görevi bitirdi | Ölçülen yanlış alarm | Yorumda yanlış alarm |
| --- | --- | --- | --- | --- |
| Mağaza | Nermin | 3 | 0 | 3 |
| | Mert | 2 | 0 | 0 (1 belirsiz) |
| Etkinlik | Nermin | 3 | 0 | 1 |
| | Mert | 3 | 0 | 0 |
| Randevu | Nermin | 1 | 0 | 2 |
| | Mert | 3 | 0 | 0 |
| **Toplam (18)** | | **15** | **0** | **6** |

"Dolaylı", takılmayı gösterip kusurun kendisini söylemeyen bulgudur ve isabet sayılmaz.

Sonuçlardan çıkanlar:

- **Ölçülen bulgular** düzgün sitelerde hiç yanlış alarm vermedi, ama kusurlu denemelerin üçte birinde kusuru gösterdi. Bu 6 isabetin 3'ü kurulumun sonucudur: Mert'in 10 adımı 13 adımlık yola zaten yetmez.
- **Model yorumları** daha az güvenilir. Nermin'in 9 düzgün denemesinin 6'sında olmayan bir sorundan söz ettiler. Yorum yazılırken model, aracın ölçtüklerini de görür; yani yorumdaki isabet bağımsız bir kanıt değildir.
- **Soluk yazı** Nermin'i zorladı: kusurlu sitede 3 denemenin hiçbirinde kaydolamadı, düzgün sitede 3'ünde de kaydoldu. Mert ikisinde de 3'te 3 yaptı.
- **Uzun yolun** özellikle Mert'i zorladığı gösterilemedi. Mert adım hakkı yüzünden bitiremedi. Nermin de çoğunlukla bitiremedi, ama başka nedenlerle. Düzgün sitede bile iki kez, listede duran saati "yok" sayıp vazgeçti.
- **Mert mağazadaki kusura hiç rastlamadı**, çünkü onay kutusunu düğmeye basmadan işaretledi. Kişinin yoluna çıkmayan kusuru araç göremez.

Bu ölçümün sınırları:

- Üç küçük site ve hücre başına üç deneme azdır. Sayılar genel bir isabet oranı değildir.
- Siteleri, aracı ve puanları aynı proje hazırladı. Bağımsız bir değerlendirme yapılmadı, gerçek kullanıcılarla karşılaştırma da yok.
- Bazı adımlar sitenin değil modelin hatasıyla harcandı. Örneğin model, düz düğmeleri birkaç kez açılır liste sandı.

## Benzer projeler

Fikir yeni değil. [UXAgent](https://arxiv.org/abs/2504.09407) ve ux-validate de siteleri yapay kullanıcılarla deniyor. Stuckpoint, aracın ölçtüğü sorunu modelin yorumundan ayırmaya ve kendi isabetini yayınlamaya odaklanır.

## Testler

```bash
uv run pytest
```

Testler kaydedilmiş model cevaplarıyla çalışır, model gerekmez.

İsabet ölçümünü yeniden çalıştırmak için (yaklaşık bir saat sürer, yarıda kalırsa kaldığı yerden devam eder):

```bash
uv run python -m benchmark.run
```
