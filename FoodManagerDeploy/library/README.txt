Third-party dependencies / 第三方套件
Python 3.12；requirements.txt 包含公開部署需要的套件名稱與版本。
在專案根目錄使用 python -m pip install -r requirements.txt 可安裝。
Render 以根目錄的 requirements.txt 及 Dockerfile 自動安裝。
NumPy、pandas、SciPy、scikit-learn：資料處理與非深度學習。
joblib：模型讀取；OpenCV、Pillow：圖片特徵和格式；Matplotlib：圖表；Gunicorn：WSGI。
pyzbar 和 ZBar 為舊後端相容性套件，公開介面已移除條碼操作。
此資料夾為安裝清單，未包含離線安裝包或虛擬環境。
