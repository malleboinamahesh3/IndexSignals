exec(open('tests/dash_test.py').read().split("with sync_playwright() as p:")[0].replace("datetime(2026, 10, 23, 11, 12","datetime(2026, 10, 23, 12, 30"))
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={'width': 1400, 'height': 1100})
    pg.goto('http://127.0.0.1:8765'); time.sleep(2)
    pg.click('text=⚡ Scalping'); time.sleep(2.5); pg.screenshot(path=f'{OUT}/dash_scalp.png', full_page=True)
    pg.click('text=🔷 Index'); time.sleep(2); pg.screenshot(path=f'{OUT}/dash_today2.png', full_page=True)
    b.close()
