# AI 光影研究室

以 Python 和 Streamlit 建置的互動式影像處理與壓縮實驗平台。可修補影像、分割主體、加上文字浮水印、比較重建畫質，並逐格檢視視訊編解碼結果。

## 正式版與操作資源

| 項目 | 連結 |
| --- | --- |
| 線上程式 | [開啟 Streamlit 正式版](https://ai-image-studio-c112152350.streamlit.app/) |
| 原始碼 | [GitHub Repository](https://github.com/ok31756445/ai-image-studio) |
| 操作手冊 | [五個工作區的操作手冊（PDF，7 頁）](docs/usage-guide.pdf) |
| 介紹影片 | [影像濾波、SPIHT 與影像串列示範（MP4，1 分 53 秒）](docs/intro.mp4?raw=true) |

首頁提供可操作的範例影像。按右上角 **開啟檔案**，可上傳 PNG、JPG／JPEG、BMP、影像序列或 MPEG／H.264 串流。單檔上限為 40 MB，單張影像上限為 3,200 萬像素，各工具另有尺寸限制。

## 五個工作區

| 工作區 | 主要功能 |
| --- | --- |
| 影像工作台 | RGB／YUV 增益、通道檢視與直方圖、自訂卷積、拖曳前後對照、PSNR／MSE、MediaPipe 人臉偵測、Inpainting 修補、GrabCut 去背及自訂文字浮水印 |
| 壓縮實驗室 | DCT 完整係數、DCT 有損量化、JPEG、DPCM、SS、PCM、VQ、FRAC、SBC、EZW、SPIHT 與 JPEG 2000 |
| 像素打散／還原 | 以矩陣參數和輪數打散或還原像素，比對畫質並匯出 PNG |
| 影像串列 | VPLY 逐格播放、ME 運動估測、MPEG 與 H.264 編碼及解碼 |
| 比較與紀錄 | 影像堆疊、差異圖、碼率與失真 R(D) 圖表、CSV 匯出 |

## 修補與去背

開啟 **影像工作台 → 修補與去背**，單張影像上限為 400 萬像素，寬和高至少各 8 像素。

1. **筆刷修補（Inpainting）**。選筆刷直徑，塗抹刮痕或小物件，再按「執行修補」。可下載修補結果與修補遮罩。
2. **框選去背（GrabCut）**。拖曳矩形框住主體，保留一部分背景在框外，再按「分割並去背」。可檢視前景遮罩並下載透明 PNG。

鍵盤可用方向鍵移動畫布游標，用空白鍵開始或結束選取。

## 自訂浮水印

1. 在 **影像工作台 → 自訂浮水印** 輸入文字，支援繁中，最多 80 字元。
2. 選擇四角或置中，調整文字大小、顏色與不透明度。畫布會即時更新。
3. 按 **下載浮水印 PNG**，以原圖尺寸匯出。

單張影像上限為 400 萬像素。

## 即時攝影機

1. 選擇 **開啟檔案 → 即時攝影機**，關閉選單後，在主畫面切換 **啟用攝影機**。
2. 允許瀏覽器使用鏡頭。可即時預覽，按拍照將單張影像載入工作台。
3. 關閉攝影機後，可繼續對已擷取的照片套用濾波、修補、去背或浮水印。

## 本機啟動

建議使用 Python 3.12，最低需求為 Python 3.11。在 Windows PowerShell 中執行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

開啟 [本機工作台](http://localhost:8501/)。在終端機按 `Ctrl+C` 可停止服務。

## 自動化測試

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```
