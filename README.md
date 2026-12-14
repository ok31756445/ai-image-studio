# AI 光影研究室

以 Python 和 Streamlit 建置的互動式影像處理與壓縮實驗平台。可分析影像色彩、比較濾波與壓縮前後的畫質，並逐格檢視視訊編解碼結果。

## 正式版與繳交資料

| 項目 | 連結 |
| --- | --- |
| 程式 URL | [開啟 Streamlit 正式版](https://ai-image-studio-c112152350.streamlit.app/) |
| 原始碼 | [GitHub Repository](https://github.com/ok31756445/ai-image-studio) |
| 說明與操作文件 | [正式版操作手冊（PDF，7 頁）](docs/usage-guide.pdf) |
| 介紹影片 | [下載 MP4（1 分 53 秒，繁中旁白與字幕）](docs/intro.mp4?raw=true) |

首頁會載入可操作的範例影像。按右上角「開啟檔案」可換成自己的圖片、影像序列、MPEG 或 H.264 串流，再從頂部選擇工作區。

## 五個工作區

| 工作區 | 主要功能 |
| --- | --- |
| 影像工作台 | RGB／YUV 增益、通道檢視與直方圖、自訂卷積、拖曳前後對照、PSNR／MSE、MediaPipe 人臉偵測與 PNG 匯出 |
| 壓縮實驗室 | DCT 完整係數、DCT 有損量化、JPEG、DPCM、SS、PCM、VQ、FRAC、SBC、EZW、SPIHT 與 JPEG 2000 |
| 像素打散／還原 | 設定矩陣參數與輪數，打散、還原、比較畫質並匯出 PNG |
| 影像串列 | VPLY 逐格播放、ME 運動估測、MEnc／MDec MPEG 編解碼、HEnc／HDec H.264 編解碼 |
| 比較與紀錄 | 影像堆疊、差異圖、碼率與失真 R(D) 圖表、CSV 匯出 |

## Python 版本機啟動

建議使用 Python 3.12。Streamlit 1.66 需要 Python 3.11 以上版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run streamlit_app.py
```

安裝完成後亦可雙擊 `start-python.cmd`。瀏覽器會開啟 `http://localhost:8501`；在命令視窗按 `Ctrl+C` 可停止服務。

Python 版包含 PNG/JPG/BMP 解析、Original/R/G/B/Y/U/V 與 0–255 直方圖、1–31 奇數列／欄可編輯卷積核、三種正規化、PSNR/MSE、可拖曳前後比較，以及本機 BlazeFace 多人臉偵測。模型以位元組載入，因此可在 Windows 中文路徑下正常使用。

桌機版為左側編輯、中央畫布及右側分析。匯出按鈕位於畫布下方，窄螢幕優先顯示畫布。

Streamlit Cloud 會依根目錄的 `packages.txt` 安裝 MediaPipe／OpenCV 所需的 GL、EGL、GLES 與 GLib 執行期；人臉偵測器則明確使用 CPU delegate，避免無 GPU 的雲端容器出現共享函式庫或加速器錯誤。

## Python 主版本功能

- PNG、JPG/JPEG、BMP 拖放與檔案選擇
- 即時顯示解析度、百萬像素、格式、檔案大小與色彩維度
- Original、RGB 分離通道與 YUV（Y/U/V）分量檢視
- RGB 可分別調整 R/G/B 0–200% 增益；YUV 可調整 Y 亮度與 U/V 色度 0–200%，即時同步預覽與直方圖
- 通道切換時同步更新 0–255 像素強度與像素數量直方圖
- 1×1 至 31×31 的奇數尺寸自訂卷積核，亦支援 3×7 等矩形核、正規化除數、偏移量與常用濾波預設
- 卷積前後滑桿對照與 PSNR／MSE 即時計算
- 原圖／處理結果滑桿對照
- 即時亮度直方圖與影像資訊
- MediaPipe AI 人臉偵測、信心分數與 6 組臉部關鍵點
- 每張臉的邊界框、信心度明細與多人臉總數
- PNG 處理結果下載
- 鍵盤操作、清楚焦點、reduced-motion 與響應式版面

JavaScript／Canvas 版提供裁切、尺寸拖曳、幾何變換、濾鏡、復原／重做與匿名化功能。[開啟 GitHub Pages 展示](https://ok31756445.github.io/ai-image-studio/)

## Python 工作區的轉換工具

- 在「壓縮實驗室」選擇「DCT 完整係數」或「DCT 有損量化」，按「執行重建」。有損模式用量化步長 Q（1–255）計算 `round(係數 / Q) × Q`，可查看 PSNR、MSE 和零係數比例。DCT 使用 8 × 8 區塊，邊界補齊後在重建時裁回原尺寸。
- 在「像素打散／還原」設定矩陣參數 k 與輪數 r。下載打散 PNG 後，可重新上傳並以相同 k、r 還原。方形影像使用 `[[1, 1], [k, k+1]]` 並以邊長取模。長方形影像分別沿兩軸取模。

DCT 和像素打散各有 800 萬像素的處理上限。DCT 以補齊區塊後的大小計算。

## JavaScript 版離線啟動

在 Windows 上雙擊 `start-offline.cmd`。它會啟動只綁定於 `127.0.0.1:4173` 的本機伺服器，並自動開啟瀏覽器。使用完畢回到命令視窗按 `Ctrl+C` 即可停止。

> 不要直接雙擊 `index.html`。瀏覽器會基於安全政策阻擋 `file://` 載入本機 WASM 模型。

所有影像處理均使用 Canvas API 在本機完成，檔案不會上傳到伺服器。MediaPipe 1.2.0、WASM 與 BlazeFace 模型已放在 `vendor/mediapipe/`，執行期間不從 CDN 下載。人臉分析只定位臉部與關鍵點，不進行身分辨識，也不推測年齡、性別、族群或情緒。

## 演算法定義

YUV 採 BT.601：

- `Y = 0.299R + 0.587G + 0.114B`
- `U = -0.168736R - 0.331264G + 0.5B + 128`
- `V = 0.5R - 0.418688G - 0.081312B + 128`

參數調整時，Y 直接縮放亮度，U/V 以中性色度為中心縮放，再以 BT.601 反轉換回 RGB。卷積和人臉偵測使用調整後的影像，PNG 匯出依目前畫布檢視。按「重設色彩」可回到 100%。

卷積核的列數與欄數可分別設定為 1–31 的奇數，因此支援方形與矩形核；奇數限制確保中心錨點唯一。邊界像素採 clamp-to-edge 延伸。正規化可選權重總和、不正規化或自訂非零除數；零和矩陣會阻止除以零。大型卷積核會依權重數量自動降低影像像素上限，避免雲端工作階段長時間無回應。

RGB 影像的 PSNR 以三通道平均平方誤差計算。灰階實驗使用單通道。

`MSE = (1 / 3WH) Σ[(R-R')² + (G-G')² + (B-B')²]`

`PSNR = 10 log10(255² / MSE) dB`

若 `MSE = 0`，介面顯示 `∞ dB`。

## Python 線上部署

1. 登入 [Streamlit Community Cloud](https://share.streamlit.io/) 並連接 GitHub。
2. 按 **Create app**，選擇 `ok31756445/ai-image-studio` 與 `main` 分支。
3. Main file path 填入 `streamlit_app.py`，按 **Deploy**。
4. 目前公開網址為 https://ai-image-studio-c112152350.streamlit.app/；重新部署後請以無痕視窗確認可免登入開啟。

## 舊版 JavaScript 部署

- 本機：`npm start`
- Docker / Hugging Face Spaces：以專案內的 `Dockerfile` 建置；容器使用 `7860` 連接埠。
- 純靜態代管：亦可部署至 GitHub Pages，但需確保 `vendor/mediapipe/` 完整上傳。

專案已包含 `.github/workflows/pages.yml`。推送至 GitHub 後，在儲存庫 **Settings → Pages → Source** 選擇 **GitHub Actions**，後續每次推送 `main` 都會先執行語法與演算法測試，再自動部署。

JavaScript 版不需要 npm 執行期套件；Python 版套件與產生報告所需套件均列在 `requirements.txt`。

## 驗證

```powershell
npm run check
npm test
python -m py_compile streamlit_app.py python_image_studio\core.py python_image_studio\face.py
python -m unittest discover -s tests -p "test_*.py" -v
```

JavaScript 與 Python 自動化測試涵蓋色彩通道與調整、完整像素直方圖、MSE／PSNR、卷積核防呆、8 × 8 DCT 重建與像素打散還原。完整 AI 協作紀錄見 `docs/AI_AUDIT_TRAIL.md`。

## 測試邊界

- 影像上限：3,200 萬像素；3×3 卷積基準上限為 1,200 萬像素，更大的卷積核會按權重數量降低上限。
- 卷積核所有欄位必須是有限數值；正規化除數不可為 0。
- 上傳檔案以內容雜湊識別；換圖或清除結果會同步清除 PSNR、MSE、卷積與人臉結果。
- 人臉偵測對無人臉與多人臉情境提供明確結果，逐臉顯示信心度與邊界框。
