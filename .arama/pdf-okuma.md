# Çözüm taraması (30 Ara 2026)
İhtiyaç: farklı düzende PDF'ten alan çıkarma, iki bağımsız okuma, anahtarsız ve hesapsız çalışma.
- Metin katmanı: pdfplumber 0.11.11 (MIT). Görüntü: pypdfium2 5.16.1 (BSD/Apache) ile çizim. PyMuPDF AGPL olduğu için kullanılmadı.
- OCR: Tesseract (Apache-2.0) + pytesseract 0.3.13; CI'da apt ile kurulur. rapidocr 3.10.1 yedek.
- Örnek üretimi: reportlab 5.2.0 (BSD).
Karar: hazır okuyucuları kullan; alan eşleme, karşılaştırma ve inceleme kuralı yazılacak.
