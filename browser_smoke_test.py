"""真實 Chromium 網頁整合驗證。另須 playwright；可指定 CHROMIUM_PATH。
以一次性 Gunicorn 服務及個別 browser context 測 7 個頁面，保存展示截圖。
"""
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parent.parent


def available_port():
    """取得本機可用測試埠；服務僅監聽 loopback。"""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_server(origin):
    """等待 Gunicorn 健康檢查成功，逾時直接讓測試失敗。"""
    for _ in range(80):
        try:
            with urlopen(origin+"/healthz",timeout=1) as response:
                if response.status==200:
                    return
        except OSError:
            time.sleep(.15)
    raise RuntimeError("測試服務未成功啟動")


def screenshot(page, path):
    """在通知消失並回到頁面頂部後保存完整頁面，避免提示遮擋成果。"""
    expect(page.locator("#toast")).to_be_hidden(timeout=6500)
    page.evaluate("window.scrollTo(0,0)")
    page.screenshot(path=str(path),full_page=True)


def main():
    """透過瀏覽器進行真實操作、驗證後端回應與 DOM，最後清理暫時測試服務。"""
    port=available_port()
    origin=f"http://127.0.0.1:{port}"
    out=ROOT/"output/verification"
    out.mkdir(parents=True,exist_ok=True)
    with (out/"browser_server.txt").open("w",encoding="utf-8") as log:
        server=subprocess.Popen([sys.executable,"-m","gunicorn","--chdir","code","--bind",
                                 f"127.0.0.1:{port}","--workers","1","--threads","2","public_app:application"],
                                cwd=ROOT,env={**os.environ,"PUBLIC_ORIGIN":origin,"OMP_NUM_THREADS":"1","OPENBLAS_NUM_THREADS":"1"},
                                stdout=log,stderr=log)
        try:
            wait_server(origin)
            with sync_playwright() as pw:
                options={"headless":True,"args":["--no-sandbox","--disable-dev-shm-usage"]}
                if os.environ.get("CHROMIUM_PATH"):
                    options["executable_path"]=os.environ["CHROMIUM_PATH"]
                browser=pw.chromium.launch(**options)
                desktop=browser.new_context(viewport={"width":1440,"height":1000})
                page=desktop.new_page()
                errors=[]
                page.on("pageerror",lambda error:errors.append(str(error)))
                page.on("dialog",lambda dialog:dialog.accept())
                page.goto(origin)
                expect(page.locator("#metrics")).to_contain_text("10")
                expect(page.locator("#fatal")).to_be_hidden()
                screenshot(page,out/"dashboard.png")
                print("PASS dashboard and demo inventory")
                page.locator('button[data-target="add"]').click()
                photo=next((ROOT/"input/raw_images/apple").glob("*.jpg"))
                page.locator("#photo").set_input_files(str(photo))
                page.locator("#scan-food").click()
                expect(page.locator("#scan-result")).to_contain_text("SVM 預測",timeout=15000)
                page.locator("#photo").set_input_files(str(ROOT/"input/test_images/barcode_ean13.png"))
                page.locator("#scan-barcode").click()
                expect(page.locator("#scan-result")).to_contain_text("2001234567893",timeout=15000)
                print("PASS real SVM photo and EAN-13 scan")
                # 即使 MIME 不正確、檔名使用 .JPG，PNG 的真實標頭仍可修正預覽及辨識。
                barcode_bytes=(ROOT/"input/test_images/barcode_ean13.png").read_bytes()
                page.locator("#photo").set_input_files({"name":"I.JPG","mimeType":"application/octet-stream","buffer":barcode_bytes})
                expect(page.locator("#photo-status")).to_contain_text("照片已就緒")
                expect(page.locator("#photo-preview")).to_be_visible()
                page.locator("#scan-barcode").click()
                expect(page.locator("#scan-result")).to_contain_text("2001234567893")
                page.locator("#photo").set_input_files({"name":"invalid.JPG","mimeType":"image/jpeg","buffer":b"not an image"})
                expect(page.locator("#photo-status")).to_contain_text("檔案內容不是")
                expect(page.locator("#photo-preview")).to_be_hidden()
                print("PASS actual format preview and invalid photo feedback")
                page.locator("#food").fill("蘋果")
                page.locator("#food").dispatch_event("change")
                page.locator("#quantity").fill("2")
                page.locator('input[name="food-state"][value="fresh_whole"]').check()
                page.locator("#compartment").select_option("冷藏")
                page.locator("#temperature").fill("4")
                page.locator("#proper").select_option("yes")
                page.locator("#save-item").click()
                expect(page.locator("#inventory-count")).to_contain_text("11")
                page.locator('button[data-target="rules"]').click()
                expect(page.locator("#fire-log")).to_contain_text("R8")
                print("PASS add inventory and Fire Log")
                # 使用新加工狀態，確認日期需重新填寫、保存確認不沿用，以及 R17 真的 Fire。
                page.locator('button[data-target="add"]').click()
                page.locator("#food").fill("蘋果")
                page.locator("#food").dispatch_event("change")
                expect(page.locator("#food-state-options")).not_to_contain_text("雞蛋")
                page.locator('input[name="food-state"][value="fresh_cut"]').check()
                expect(page.locator("#stored-on-label")).to_have_text("切開／削皮日期")
                expect(page.locator("#stored-on")).to_have_value("")
                expect(page.locator("#processing-hint")).to_contain_text("及時冷藏")
                expect(page.locator("#proper")).to_have_value("unknown")
                # 使用 API 提供的服務日期，避免瀏覽器時區差異。
                today=page.evaluate("fetch('/api/meta').then(r=>r.json()).then(x=>x.date)")
                page.locator("#stored-on").fill(today)
                page.locator("#compartment").select_option("冷藏")
                page.locator("#temperature").fill("4")
                page.locator("#proper").select_option("yes")
                expect(page.locator('input[name="food-state"][value="fresh_cut"]')).to_be_checked()
                expect(page.locator("#stored-on-label")).to_have_text("切開／削皮日期")
                screenshot(page,out/"produce_processing.png")
                page.locator("#save-item").click()
                expect(page.locator("#inventory-count")).to_contain_text("12")
                page.locator('button[data-target="rules"]').click()
                expect(page.locator("#fire-log")).to_contain_text("Fire R17")
                screenshot(page,out/"produce_fire_log.png")
                print("PASS cut produce form and new Fire Log")
                page.locator('button[data-target="menu"]').click()
                page.locator("#run-search").click()
                expect(page.locator("#search-results")).to_contain_text("最佳成本基準一致",timeout=15000)
                screenshot(page,out/"search.png")
                page.locator("#clear-demo").click()
                expect(page.locator("#metrics")).to_contain_text("0")
                page.locator('button[data-target="menu"]').click()
                page.locator("#allow-purchase").select_option("no")
                page.locator("#run-search").click()
                expect(page.locator("#search-results")).to_contain_text("所有演算法皆無解")
                expect(page.locator("#search-results")).not_to_contain_text("最佳成本基準一致")
                print("PASS search optimum and no-solution display")
                page.locator('button[data-target="preferences"]').click()
                page.locator("#run-tree").click()
                expect(page.locator("#taste-results")).to_contain_text("決策樹模型評估",timeout=15000)
                screenshot(page,out/"decision_tree_web.png")
                print("PASS decision tree web")
                page.locator('button[data-target="analytics"]').click()
                page.locator("#run-clusters").click()
                expect(page.locator("#cluster-result")).to_contain_text("選擇 k = 2",timeout=15000)
                page.locator("#run-regression").click()
                expect(page.locator("#regression-result")).to_contain_text("留出測試評估",timeout=15000)
                screenshot(page,out/"waste_models_web.png")
                print("PASS K-means and Linear Regression web")
                mobile=browser.new_context(viewport={"width":390,"height":844},is_mobile=True,has_touch=True,device_scale_factor=1)
                phone=mobile.new_page()
                phone.goto(origin)
                expect(phone.locator("#metrics")).to_contain_text("10")
                phone.locator('button[data-target="analytics"]').click()
                phone.locator("#run-clusters").click()
                expect(phone.locator("#cluster-result")).to_contain_text("選擇 k = 2")
                phone.locator("#run-regression").click()
                expect(phone.locator("#regression-result")).to_contain_text("留出測試評估")
                screenshot(phone,out/"mobile_waste_models.png")
                print("PASS mobile viewport and independent session")
                if errors:
                    raise AssertionError(errors)
                browser.close()
                print("PASS no uncaught JavaScript errors")
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__=="__main__":
    main()
